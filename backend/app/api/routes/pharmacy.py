"""
Pharmacy Inventory API — serves live, aggregated medicine data from the pharmacy table.

Endpoints:
  GET /api/pharmacy/inventory — Aggregated medicine list with search & category filter

Architecture:
  - Fetches all rows from the `pharmacy` table
  - Aggregates by `drug_name` (SUM stock, COUNT entries, MIN expiry, AVG price)
  - Applies optional search (drug_name / generic_name) and category filters
  - Returns aggregated medicines + summary stats
"""

from fastapi import APIRouter, Query
from typing import Optional
from collections import defaultdict
from datetime import datetime, timezone
import logging

from app.services.supabase_client import get_supabase

router = APIRouter()
logger = logging.getLogger(__name__)


def _fetch_all_pharmacy() -> list[dict]:
    """Fetch all rows from the pharmacy table."""
    try:
        sb = get_supabase()
        rows = sb.table("pharmacy").select("*").execute().data or []
        return rows
    except Exception as e:
        logger.error(f"Failed to fetch pharmacy data: {e}")
        return []


def _aggregate_medicines(data: list[dict]) -> list[dict]:
    """
    Aggregate pharmacy rows by drug_name.
    Each unique drug_name becomes one entry with summed stock, entry count, etc.
    """
    grouped: dict[str, list[dict]] = defaultdict(list)
    for row in data:
        name = row.get("drug_name", "Unknown")
        grouped[name].append(row)

    aggregated = []
    for drug_name, entries in grouped.items():
        # Pick representative values from the first entry
        first = entries[0]

        # Sum stock and reorder levels across all entries
        total_stock = sum(_safe_int(e.get("quantity_in_stock", 0)) for e in entries)
        total_reorder = sum(_safe_int(e.get("reorder_level", 0)) for e in entries)

        # Find nearest expiry
        expiry_dates = []
        for e in entries:
            exp = e.get("expiry_date")
            if exp:
                try:
                    if isinstance(exp, str):
                        # Handle "2026-07-21 00:00:00+00" format
                        exp_dt = datetime.fromisoformat(exp.replace("+00", "+00:00"))
                    else:
                        exp_dt = exp
                    expiry_dates.append(exp_dt)
                except (ValueError, TypeError):
                    pass
        nearest_expiry = min(expiry_dates).isoformat() if expiry_dates else None

        # Average price
        prices = [_safe_float(e.get("price_per_unit", 0)) for e in entries]
        avg_price = round(sum(prices) / len(prices), 2) if prices else 0

        # Determine stock status
        if total_reorder > 0:
            ratio = total_stock / total_reorder
            if ratio <= 0.5:
                stock_status = "critical"
            elif ratio <= 1.0:
                stock_status = "low"
            else:
                stock_status = "ok"
        else:
            stock_status = "ok"

        # Controlled substance — True if ANY entry is controlled
        controlled = any(
            str(e.get("controlled_substance", "")).lower() in ("true", "yes", "1")
            or e.get("controlled_substance") is True
            for e in entries
        )

        # Requires prescription — True if ANY entry requires it
        requires_rx = any(
            str(e.get("requires_prescription", "")).lower() in ("true", "yes", "1")
            or e.get("requires_prescription") is True
            for e in entries
        )

        # Is available — True if ANY entry is available
        is_available = any(
            str(e.get("is_available", "")).lower() in ("true", "yes", "1")
            or e.get("is_available") is True
            for e in entries
        )

        # Collect unique suppliers
        suppliers = list(set(e.get("supplier", "") for e in entries if e.get("supplier")))

        aggregated.append({
            "drug_name": drug_name,
            "generic_name": first.get("generic_name", ""),
            "category": first.get("category", ""),
            "unit": first.get("unit", ""),
            "total_stock": total_stock,
            "total_reorder_level": total_reorder,
            "entry_count": len(entries),
            "stock_status": stock_status,
            "nearest_expiry": nearest_expiry,
            "avg_price_per_unit": avg_price,
            "controlled_substance": controlled,
            "requires_prescription": requires_rx,
            "is_available": is_available,
            "suppliers": suppliers,
        })

    # Sort by drug name
    aggregated.sort(key=lambda m: m["drug_name"].lower())
    return aggregated


def _safe_int(val) -> int:
    try:
        return int(val)
    except (ValueError, TypeError):
        return 0


def _safe_float(val) -> float:
    try:
        return float(val)
    except (ValueError, TypeError):
        return 0.0


@router.get("/inventory", tags=["Pharmacy"])
def get_pharmacy_inventory(
    search: Optional[str] = Query(None, description="Search by drug name or generic name"),
    category: Optional[str] = Query(None, description="Filter by drug category"),
):
    """
    Returns aggregated pharmacy inventory.
    Duplicate drug entries are merged: stock is summed, entry count is shown.
    """
    raw_data = _fetch_all_pharmacy()

    # Apply category filter BEFORE aggregation (more efficient)
    if category:
        raw_data = [d for d in raw_data if (d.get("category", "").lower() == category.lower())]

    # Apply search filter BEFORE aggregation
    if search:
        s = search.lower()
        raw_data = [d for d in raw_data if (
            s in (d.get("drug_name", "")).lower() or
            s in (d.get("generic_name", "")).lower()
        )]

    # Aggregate by drug_name
    medicines = _aggregate_medicines(raw_data)

    # Compute summary stats from the aggregated result
    total_unique = len(medicines)
    total_stock = sum(m["total_stock"] for m in medicines)
    low_stock_count = sum(1 for m in medicines if m["stock_status"] in ("low", "critical"))
    critical_stock_count = sum(1 for m in medicines if m["stock_status"] == "critical")
    controlled_count = sum(1 for m in medicines if m["controlled_substance"])

    # Get all unique categories from the FULL dataset (not filtered) for the filter dropdown
    all_data = _fetch_all_pharmacy() if category or search else raw_data
    all_categories = sorted(list(set(d.get("category", "") for d in all_data if d.get("category"))))

    # Build chart data — drug categories by count (from aggregated medicines)
    category_counts: dict[str, int] = defaultdict(int)
    for m in medicines:
        if m["category"]:
            category_counts[m["category"]] += 1
    chart_drug_categories = [
        {"category": k, "count": v}
        for k, v in sorted(category_counts.items(), key=lambda x: -x[1])
    ]

    # Build low-stock alerts
    alerts = []
    for m in sorted(medicines, key=lambda x: x["total_stock"]):
        if m["stock_status"] in ("low", "critical"):
            alerts.append({
                "severity": "high" if m["stock_status"] == "critical" else "medium",
                "title": f"Low Stock: {m['drug_name']}",
                "description": (
                    f"Only {m['total_stock']} {m['unit']}(s) remaining across "
                    f"{m['entry_count']} entries (reorder at {m['total_reorder_level']})"
                ),
            })

    return {
        "medicines": medicines,
        "stats": {
            "total_unique": total_unique,
            "total_stock": total_stock,
            "low_stock_count": low_stock_count,
            "critical_stock_count": critical_stock_count,
            "controlled_count": controlled_count,
            "categories": all_categories,
        },
        "charts": {
            "drug_categories": chart_drug_categories,
        },
        "alerts": alerts,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
