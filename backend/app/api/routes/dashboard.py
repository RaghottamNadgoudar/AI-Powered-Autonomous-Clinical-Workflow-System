"""
Dashboard API — serves role-specific, live KPIs and chart data.

ADAPTIVE ARCHITECTURE:
- Reads `department_tables` registry to auto-discover ALL departments
- Computes stats from any table dynamically (column introspection)
- Falls back to generic stats for unknown/custom departments
- Known departments (er, icubeds, pharmacy) get enriched, clinical-specific stats
- Re-queries on every request — always reflects latest DB state

This means: when a user creates a custom department (e.g. "cardiology")
via the config agent and populates it with data, the dashboard will
automatically show that department's stats without any code changes.
"""

from fastapi import APIRouter, Depends
from typing import Optional
from datetime import datetime, timezone
from collections import defaultdict
import logging

from app.api.routes.auth import get_current_user
from app.models.user import TokenPayload
from app.services.supabase_client import get_supabase

router = APIRouter()
logger = logging.getLogger(__name__)


# ── Helpers ───────────────────────────────────────────────────────────────────

def _safe_query(table: str, select: str = "*", filters: dict = None, limit: int = None) -> list[dict]:
    """Execute a Supabase query, returning [] on error."""
    try:
        sb = get_supabase()
        q = sb.table(table).select(select)
        if filters:
            for col, val in filters.items():
                q = q.eq(col, val)
        if limit:
            q = q.limit(limit)
        return q.execute().data or []
    except Exception as e:
        logger.warning(f"Dashboard query failed for '{table}': {e}")
        return []


def _discover_departments() -> list[dict]:
    """Read the department_tables registry to find all active departments."""
    return _safe_query("department_tables", "*")


def _count_distribution(data: list[dict], column: str) -> dict:
    """Count unique values in a column across rows."""
    counts = {}
    for row in data:
        val = str(row.get(column, "Unknown") or "Unknown")
        counts[val] = counts.get(val, 0) + 1
    return counts


def _avg_numeric(data: list[dict], column: str) -> float:
    """Average a numeric column, ignoring non-numeric values."""
    values = []
    for row in data:
        try:
            values.append(float(row[column]))
        except (KeyError, ValueError, TypeError):
            pass
    return round(sum(values) / len(values), 1) if values else 0


def _is_low_stock(drug: dict) -> bool:
    try:
        return float(drug.get("quantity_in_stock", 0)) <= float(drug.get("reorder_level", 0))
    except (ValueError, TypeError):
        return False


def _is_critical_stock(drug: dict) -> bool:
    try:
        return float(drug.get("quantity_in_stock", 0)) <= float(drug.get("reorder_level", 0)) * 0.5
    except (ValueError, TypeError):
        return False


# ── Specialized stat builders for known departments ──────────────────────────

def _build_er_stats(data: list[dict]) -> tuple[list, dict, list]:
    """Build ER-specific KPIs, charts, and alerts."""
    kpis = []
    charts = {}
    alerts = []

    triage = _count_distribution(data, "triage_level")
    disposition = _count_distribution(data, "disposition")
    avg_wait = _avg_numeric(data, "wait_time_minutes")

    kpis.append({"label": "Total ER Visits", "value": len(data), "icon": "activity"})
    kpis.append({"label": "Avg Wait Time", "value": f"{avg_wait} min", "icon": "clock"})

    level1 = triage.get("1", 0)
    kpis.append({"label": "Level 1 (Critical)", "value": level1, "icon": "alert",
                 "status": "critical" if level1 > 5 else "warning" if level1 > 0 else "normal"})
    kpis.append({"label": "Level 2 (Emergency)", "value": triage.get("2", 0), "icon": "alert"})

    charts["triage_distribution"] = [
        {"level": f"Level {k}", "count": v}
        for k, v in sorted(triage.items())
    ]
    charts["disposition_breakdown"] = [
        {"disposition": k, "count": v}
        for k, v in sorted(disposition.items(), key=lambda x: -x[1])
    ]

    if level1 > 5:
        alerts.append({
            "severity": "critical",
            "title": f"{level1} Level-1 Patients in ER",
            "description": "High volume of resuscitation-level patients requires immediate attention.",
        })

    return kpis, charts, alerts


def _build_icu_stats(data: list[dict]) -> tuple[list, dict, list]:
    """Build ICU-specific KPIs, charts, and alerts."""
    kpis = []
    charts = {}
    alerts = []

    total = len(data)
    occupied = sum(1 for b in data if (b.get("icubeds_status") or "").lower() == "occupied")
    available = sum(1 for b in data if (b.get("icubeds_status") or "").lower() == "available")
    occupancy_pct = round((occupied / total * 100) if total else 0)

    vent_required = sum(1 for b in data if str(b.get("ventilator_required", "")).lower() in ("true", "yes", "1"))
    vent_equipped = sum(1 for b in data if str(b.get("ventilator_equipped", "")).lower() in ("true", "yes", "1"))

    acuity = _count_distribution(data, "acuity_score")

    kpis.append({"label": "ICU Occupancy", "value": f"{occupancy_pct}%", "icon": "bed",
                 "status": "warning" if occupancy_pct > 85 else "normal"})
    kpis.append({"label": "ICU Beds Available", "value": available, "icon": "bed_available"})
    kpis.append({"label": "Ventilators Required", "value": vent_required, "icon": "ventilator"})
    kpis.append({"label": "Ventilators Equipped", "value": vent_equipped, "icon": "ventilator"})
    kpis.append({"label": "Total ICU Beds", "value": total, "icon": "bed"})

    charts["icu_bed_status"] = [
        {"status": "Occupied", "count": occupied},
        {"status": "Available", "count": available},
        {"status": "Cleaning/Other", "count": total - occupied - available},
    ]
    charts["acuity_distribution"] = [
        {"score": f"Score {k}", "count": v}
        for k, v in sorted(acuity.items())
    ]
    charts["ventilator_usage"] = [
        {"label": "Required", "count": vent_required},
        {"label": "Equipped", "count": vent_equipped},
    ]

    if occupancy_pct > 85:
        alerts.append({
            "severity": "critical",
            "title": f"ICU Capacity {occupancy_pct}%",
            "description": f"Only {available} ICU beds available. Consider expediting discharges.",
        })

    high_acuity = sum(v for k, v in acuity.items() if k in ("4", "5"))
    if high_acuity > 10:
        alerts.append({
            "severity": "critical",
            "title": f"{high_acuity} High-Acuity Patients",
            "description": "Patients with acuity score 4-5 need immediate attention.",
        })

    return kpis, charts, alerts


def _build_pharmacy_stats(data: list[dict]) -> tuple[list, dict, list]:
    """Build pharmacy-specific KPIs, charts, and alerts."""
    kpis = []
    charts = {}
    alerts = []

    total = len(data)
    low_stock = [d for d in data if _is_low_stock(d)]
    controlled = sum(1 for d in data if str(d.get("controlled_substance", "")).lower() in ("true", "yes", "1"))
    categories = _count_distribution(data, "category")

    kpis.append({"label": "Pharmacy Items", "value": total, "icon": "pill"})
    kpis.append({"label": "Low Stock Alerts", "value": len(low_stock), "icon": "alert",
                 "status": "critical" if len(low_stock) > 10 else "warning" if len(low_stock) > 0 else "normal"})
    kpis.append({"label": "Controlled Substances", "value": controlled, "icon": "pill"})

    charts["drug_categories"] = [
        {"category": k, "count": v}
        for k, v in sorted(categories.items(), key=lambda x: -x[1])[:10]
    ]

    for drug in low_stock[:5]:
        alerts.append({
            "severity": "high" if _is_critical_stock(drug) else "medium",
            "title": f"Low Stock: {drug.get('drug_name', 'Unknown')}",
            "description": f"Only {drug.get('quantity_in_stock', '?')} {drug.get('unit', 'units')} "
                           f"remaining (reorder at {drug.get('reorder_level', '?')})",
        })

    return kpis, charts, alerts


def _build_billing_stats(data: list[dict]) -> tuple[list, dict, list]:
    """
    Build billing-specific KPIs, charts, and alerts from the `billing` table.
    Also queries claims, claim_transactions, and insurance_policies for richer stats.
    """
    kpis   = []
    charts = {}
    alerts = []

    # ── Primary billing invoice stats ──────────────────────────────────────
    total_invoices = len(data)
    status_dist    = _count_distribution(data, "status")
    pending_count  = status_dist.get("pending", 0)
    paid_count     = status_dist.get("paid", 0)
    overdue_count  = status_dist.get("overdue", 0)

    total_billed = sum(
        float(r.get("total_amount", 0) or 0) for r in data
    )

    kpis.append({"label": "Total Invoices",    "value": total_invoices,          "icon": "file-text"})
    kpis.append({"label": "Total Billed",      "value": f"₹{total_billed:,.2f}", "icon": "dollar-sign"})
    kpis.append({"label": "Pending Invoices",  "value": pending_count,           "icon": "clock",
                 "status": "warning" if pending_count > 0 else "normal"})
    kpis.append({"label": "Paid Invoices",     "value": paid_count,              "icon": "check-circle"})

    charts["invoice_status"] = [
        {"status": k.title(), "count": v}
        for k, v in sorted(status_dist.items(), key=lambda x: -x[1])
    ]

    # ── Pull claims data for additional KPIs ───────────────────────────────
    claims_data = _safe_query("claims", "status,total_charge,total_paid,balance", limit=500)
    if claims_data:
        total_claims    = len(claims_data)
        claims_status   = _count_distribution(claims_data, "status")
        total_charged   = sum(float(r.get("total_charge", 0) or 0) for r in claims_data)
        total_collected = sum(float(r.get("total_paid",   0) or 0) for r in claims_data)
        total_balance   = sum(float(r.get("balance",      0) or 0) for r in claims_data)

        kpis.append({"label": "Total Claims",       "value": total_claims,                  "icon": "file-check"})
        kpis.append({"label": "Total Collected",    "value": f"₹{total_collected:,.2f}",    "icon": "trending-up"})
        kpis.append({"label": "Outstanding Balance","value": f"₹{total_balance:,.2f}",      "icon": "alert-circle",
                     "status": "warning" if total_balance > 0 else "normal"})

        charts["claims_status"] = [
            {"status": k.title(), "count": v}
            for k, v in sorted(claims_status.items(), key=lambda x: -x[1])
        ]
        charts["revenue_summary"] = [
            {"label": "Charged",   "amount": round(total_charged, 2)},
            {"label": "Collected", "amount": round(total_collected, 2)},
            {"label": "Balance",   "amount": round(total_balance, 2)},
        ]

        if total_balance > 10000:
            alerts.append({
                "severity": "high",
                "title":    f"₹{total_balance:,.0f} Outstanding Balance",
                "description": f"{total_claims} claims have pending balances. Review and follow up.",
            })

    # ── Insurance policies summary ─────────────────────────────────────────
    ins_data = _safe_query("insurance_policies", "status,type,insurer_name,is_active", limit=500)
    if ins_data:
        active_policies  = sum(1 for r in ins_data if r.get("is_active"))
        insurer_dist     = _count_distribution(ins_data, "insurer_name")

        kpis.append({"label": "Active Policies", "value": active_policies, "icon": "shield"})
        charts["top_insurers"] = [
            {"insurer": k[:20], "count": v}
            for k, v in sorted(insurer_dist.items(), key=lambda x: -x[1])[:8]
        ]

    if overdue_count > 0:
        alerts.append({
            "severity": "critical",
            "title":    f"{overdue_count} Overdue Invoice(s)",
            "description": "Follow up on overdue invoices immediately to maintain cash flow.",
        })

    return kpis, charts, alerts


    kpis = []
    charts = {}
    alerts = []
    department_summaries = []  # For the department overview grid

    # Build specialized stats for known departments
    KNOWN_BUILDERS = {
        "er":       _build_er_stats,
        "icu":      _build_icu_stats,
        "pharmacy": _build_pharmacy_stats,
        "billing":  _build_billing_stats,
    }

    is_admin_view = role in ("board", "cmo", "admin", "receptionist")

def _build_generic_stats(dept_slug: str, table_name: str, data: list[dict]) -> tuple[list, dict, list]:
    """
    Build generic stats for ANY table — used for custom/dynamic departments.
    Introspects columns to auto-generate useful visualizations.
    """
    kpis = []
    charts = {}
    alerts = []

    kpis.append({"label": f"{dept_slug.upper()} Records", "value": len(data), "icon": "activity"})

    if not data:
        return kpis, charts, alerts

    # Introspect columns from first row
    sample = data[0]
    columns = list(sample.keys())

    # Find status-like columns and create distributions
    status_columns = [c for c in columns if any(
        keyword in c.lower() for keyword in ["status", "type", "category", "level", "priority", "department", "ward"]
    )]

    for col in status_columns[:3]:  # Max 3 distribution charts
        dist = _count_distribution(data, col)
        if 1 < len(dist) <= 15:  # Only useful distributions
            chart_name = f"{col}_distribution"
            charts[chart_name] = [
                {"label": k[:30], "count": v}
                for k, v in sorted(dist.items(), key=lambda x: -x[1])
            ]

    # Find numeric columns and show averages
    numeric_cols = []
    for col in columns:
        if col.startswith("_") or col.endswith("_id") or col.endswith("_at"):
            continue
        try:
            vals = [float(row[col]) for row in data[:20] if row.get(col) is not None]
            if vals:
                numeric_cols.append(col)
        except (ValueError, TypeError):
            pass

    for col in numeric_cols[:3]:
        avg = _avg_numeric(data, col)
        if avg > 0:
            kpis.append({"label": f"Avg {col.replace('_', ' ').title()}", "value": avg, "icon": "activity"})

    # Count columns with boolean-like values
    bool_cols = [c for c in columns if any(
        str(data[0].get(c, "")).lower() in ("true", "false", "yes", "no")
        for _ in [1]
    )]
    for col in bool_cols[:2]:
        true_count = sum(1 for r in data if str(r.get(col, "")).lower() in ("true", "yes", "1"))
        kpis.append({"label": f"{col.replace('_', ' ').title()}", "value": f"{true_count}/{len(data)}", "icon": "activity"})

    return kpis, charts, alerts


# ── Main endpoint ─────────────────────────────────────────────────────────────

@router.get("/dashboard/stats")
async def get_dashboard_stats(current_user: TokenPayload = Depends(get_current_user)):
    """
    Return role-specific dashboard data using live Supabase tables.

    Architecture:
    - Auto-discovers all departments from the department_tables registry
    - Known departments (er, icubeds, pharmacy) get rich, clinical-specific stats
    - Custom/dynamic departments get auto-introspected generic stats
    - Board/admin/CMO see hospital-wide aggregate; others see dept-focused view
    """
    role = current_user.role.value
    dept = current_user.department.value

    # ── Step 1: Discover all registered departments ──────────────────────
    dept_registry = _discover_departments()
    # dept_map: slug → primary clinical table
    # Each slug may have multiple tables (e.g. icu → icubeds, admissions, patients).
    # We must keep the PRIMARY clinical data table, not override it with secondary ones.
    # Priority list: earlier = higher priority. First match per slug wins.
    PRIMARY_TABLE_PRIORITY = ["icubeds", "er", "pharmacy", "billing", "er_beds"]
    dept_map: dict[str, str] = {}
    for d in dept_registry:
        slug = d["department_slug"]
        tbl  = d["table_name"]
        if slug not in dept_map:
            dept_map[slug] = tbl          # first entry wins as default
        else:
            # Override only if the new table has a higher priority than the current one
            current_priority = PRIMARY_TABLE_PRIORITY.index(dept_map[slug]) \
                if dept_map[slug] in PRIMARY_TABLE_PRIORITY else 999
            new_priority = PRIMARY_TABLE_PRIORITY.index(tbl) \
                if tbl in PRIMARY_TABLE_PRIORITY else 999
            if new_priority < current_priority:
                dept_map[slug] = tbl

    # ── Step 2: Load data from all known tables ──────────────────────────
    all_dept_data = {}
    for slug, table in dept_map.items():
        all_dept_data[slug] = _safe_query(table)

    # ── Step 3: Build stats based on role ────────────────────────────────
    kpis = []
    charts = {}
    alerts = []
    department_summaries = []  # For the department overview grid

    # Build specialized stats for known departments
    KNOWN_BUILDERS = {
        "er":       _build_er_stats,
        "icu":      _build_icu_stats,
        "pharmacy": _build_pharmacy_stats,
        "billing":  _build_billing_stats,
    }

    is_admin_view = role in ("board", "cmo", "admin", "receptionist")

    if is_admin_view:
        # ── Hospital-wide view for admin roles ───────────────────────────
        for slug, data in all_dept_data.items():
            builder = KNOWN_BUILDERS.get(slug)
            table_name = dept_map.get(slug, slug)

            if builder:
                d_kpis, d_charts, d_alerts = builder(data)
            else:
                d_kpis, d_charts, d_alerts = _build_generic_stats(slug, table_name, data)

            # Aggregate: add top 2 KPIs from each department
            kpis.extend(d_kpis[:2])
            charts.update(d_charts)
            alerts.extend(d_alerts)

            # Department summary card
            department_summaries.append({
                "slug": slug,
                "table": table_name,
                "records": len(data),
                "status": "warning" if d_alerts else "normal",
                "alert_count": len(d_alerts),
            })

    else:
        # ── Department-focused view ──────────────────────────────────────
        # Show ONLY user's own department data (not all departments)
        user_dept_slug = dept.lower()
        primary_slug = user_dept_slug if user_dept_slug in dept_map else None

        # If user's department matches a registered table, show it primarily
        if primary_slug:
            data = all_dept_data.get(primary_slug, [])
            builder = KNOWN_BUILDERS.get(primary_slug)
            table_name = dept_map.get(primary_slug, primary_slug)

            if builder:
                d_kpis, d_charts, d_alerts = builder(data)
            else:
                d_kpis, d_charts, d_alerts = _build_generic_stats(primary_slug, table_name, data)

            kpis.extend(d_kpis)
            charts.update(d_charts)
            alerts.extend(d_alerts)
            
            # Add only this department to summaries
            department_summaries.append({
                "slug": primary_slug,
                "table": table_name,
                "records": len(data),
                "status": "warning" if d_alerts else "normal",
                "alert_count": len(d_alerts),
            })
        else:
            # User's department doesn't have data tables - show generic message
            kpis.append({
                "label": f"{dept.upper()} Department",
                "value": "No data tables configured",
                "icon": "info",
                "status": "normal"
            })
            alerts.append({
                "severity": "info",
                "title": "No Data Available",
                "description": f"No data tables have been configured for the {dept} department yet. "
                               "Contact your administrator to upload department data.",
            })

    return {
        "role": role,
        "department": dept,
        "kpis": kpis,
        "charts": charts,
        "alerts": alerts,
        "departments": department_summaries,
        "registered_departments": list(dept_map.keys()),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
