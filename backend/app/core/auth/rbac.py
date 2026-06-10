"""
RBAC (Role-Based Access Control) definitions for the hospital hierarchy.
Models the governance DAG from the system design:

    Board/CMO → Department Heads → Doctors → Nurses → Admin

Vertical visibility: higher roles see all data in their subtree.
Horizontal isolation: Dept A cannot read Dept B patient data.

DESIGN PRINCIPLE — NO HARDCODED DEPARTMENT SLUGS:
  The system must adapt to any custom departments a hospital creates
  (Gynaecology, Cardiology, Oncology, Neonatal, etc.).

  Access decisions are based on DEPARTMENT TYPE, not slug names:
    "clinical"  — patient-care departments (ICU, ER, Gynaecology, Cardiology ...)
    "admin"     — operational departments (HR, Admin, Finance)
    "billing"   — revenue cycle (Billing)
    "system"    — internal routing (General, Config)

  The `Department` enum below is a FALLBACK ONLY — used when Supabase is
  unreachable. It carries only the system/virtual departments needed for
  routing (GENERAL, CONFIG). All real clinical departments come from the DB.

CHANGES FROM V2:
  - Added DepartmentType enum
  - Added get_department_type() — queries DB, classifies by type not slug
  - Department enum stripped to system-only slugs (GENERAL, CONFIG, BILLING)
    to stop encoding business knowledge in code
  - Added SYSTEM_DEPT_SLUGS: virtual routing agents that aren't real DB depts
  - All original role/permission dicts retained (no breaking changes)
"""

from enum import Enum
import logging
from typing import Optional

logger = logging.getLogger(__name__)


# ── Role definitions ──────────────────────────────────────────────────────────

class HospitalRole(str, Enum):
    """
    Hospital staff roles ordered from highest to lowest privilege.
    These map directly to the governance DAG in the system design.
    """
    BOARD            = "board"             # Board of Directors — aggregate-only view
    CMO              = "cmo"               # Chief Medical Officer — full system view
    DEPT_HEAD        = "dept_head"         # Department Head — department-scoped
    DOCTOR           = "doctor"            # Doctor — own patients' full records
    NURSE            = "nurse"             # Nurse — assigned patients (vitals, orders)
    ADMIN            = "admin"             # Admin Staff — scheduling, billing only
    RECEPTIONIST     = "receptionist"      # Front-desk — encounters, admissions, billing charges
    BILLING_STAFF    = "billing_staff"     # Billing Coordinator — charges, claims, PA
    BILLING_ADMIN    = "billing_admin"     # Billing Manager — payments, denials, write-offs
    BILLING_READONLY = "billing_readonly"  # Billing Auditor — read-only financial view


# ── Department type taxonomy ──────────────────────────────────────────────────

class DepartmentType(str, Enum):
    """
    The type of a department — drives all role-based access logic.

    This is the ONLY mechanism used to decide who can access what.
    Never use department slug names in access control logic.

    CLINICAL : Patient-care departments (ICU, ER, Gynaecology, Cardiology,
               Oncology, Neonatal, Neurology, Orthopaedics, etc.)
               Doctors and Nurses can access.

    ADMIN    : Operational departments (HR, Admin, Finance).
               Admin role can access. Doctors/Nurses cannot.

    BILLING  : Revenue cycle (Billing, Revenue Management).
               Billing roles can access. Doctors/Nurses cannot.

    SYSTEM   : Virtual routing agents (General, Config) — not real DB depts.
               Used internally by the orchestrator for routing.
    """
    CLINICAL = "clinical"
    ADMIN    = "admin"
    BILLING  = "billing"
    SYSTEM   = "system"


# ── System virtual slugs (not real DB departments) ────────────────────────────
# These are orchestrator routing labels, not actual hospital departments.
# They exist so the router can say "route to query agent" or "route to config"
# without needing a row in the departments table.

SYSTEM_DEPT_SLUGS: frozenset[str] = frozenset({
    "general",    # CMO/Board cross-department scope
    "config",     # System configuration agent (setup phase only)
    "query",      # Virtual: QueryAgent receives queries from all roles
    "admission",  # Virtual: AdmissionAgent
    "encounter",  # Virtual: EncounterAgent
    "prescription",  # Virtual: PrescriptionAgent
})

# Slugs that are always classified as BILLING type
BILLING_DEPT_SLUGS: frozenset[str] = frozenset({
    "billing", "finance", "revenue", "revenue_cycle",
})

# Slugs that are always classified as ADMIN type
ADMIN_DEPT_SLUGS: frozenset[str] = frozenset({
    "hr", "admin", "administration", "compliance",
})


# ── Department enum (FALLBACK ONLY) ───────────────────────────────────────────

class Department(str, Enum):
    """
    BACKWARDS-COMPATIBLE string constants for department slugs.

    These exist so existing code (jwt_handler, tests, models) that references
    Department.ICU, Department.ER etc. continues to work without modification.

    ── IMPORTANT ──────────────────────────────────────────────────────────────
    Do NOT use this enum for access control decisions. Never check:
        if slug in {Department.ICU, Department.ER, ...}   ← WRONG

    Always use get_department_type(slug) instead:
        if get_department_type(slug) == DepartmentType.CLINICAL   ← CORRECT

    The authoritative classification source is the `department_type` column
    in the `departments` DB table. Any custom department a hospital creates
    (Gynaecology, Cardiology, Oncology, etc.) won't appear here — it will
    still be correctly classified as 'clinical' via the DB column.
    ──────────────────────────────────────────────────────────────────────────

    System/virtual routing slugs:
    """
    # ── System / virtual routing ──────────────────────────────────────────────
    GENERAL = "general"      # Cross-department scope (CMO, Board)
    CONFIG  = "config"       # Configuration agent (setup phase only)
    BILLING = "billing"      # Billing & Revenue Cycle

    # ── Admin departments ─────────────────────────────────────────────────────
    HR      = "hr"           # Human Resources
    FINANCE = "finance"      # Finance
    ADMIN   = "admin"        # Administration

    # ── Legacy clinical aliases (backwards compat only — NOT authoritative) ───
    # These values exist solely to avoid breaking existing callers.
    # New code must NOT add new clinical depts here — put them in the DB.
    ICU       = "icu"
    ER        = "er"
    SURGERY   = "surgery"
    PHARMACY  = "pharmacy"
    RADIOLOGY = "radiology"
    LAB       = "lab"


# ── Department type resolution ────────────────────────────────────────────────

# In-memory type cache: slug → DepartmentType
# Populated from the `departments` table. Never hardcoded.
_DEPT_TYPE_CACHE: dict[str, str] = {}
_DEPT_TYPE_CACHE_EXPIRES: float = 0.0
_DEPT_TYPE_CACHE_TTL: float = 120.0

# Seed the cache with known system slugs so it works before DB is ready
_DEPT_TYPE_SEED: dict[str, str] = {
    "general":      DepartmentType.SYSTEM.value,
    "config":       DepartmentType.SYSTEM.value,
    "query":        DepartmentType.SYSTEM.value,
    "admission":    DepartmentType.SYSTEM.value,
    "encounter":    DepartmentType.SYSTEM.value,
    "prescription": DepartmentType.SYSTEM.value,
    "billing":      DepartmentType.BILLING.value,
    "finance":      DepartmentType.BILLING.value,
    "revenue":      DepartmentType.BILLING.value,
    "hr":           DepartmentType.ADMIN.value,
    "admin":        DepartmentType.ADMIN.value,
    "compliance":   DepartmentType.ADMIN.value,
}


def _refresh_dept_type_cache() -> None:
    """
    Load department types from the `departments` table into the type cache.

    Two-tier strategy (mirrors QueryAgent's dept cache):
      Tier 1 — SELECT slug, department_type  (post-migration, authoritative)
      Tier 2 — SELECT slug only  +  keyword classification  (pre-migration)

    Either way the cache is fully populated. Callers never see empty results.
    """
    import time
    global _DEPT_TYPE_CACHE_EXPIRES

    if time.time() < _DEPT_TYPE_CACHE_EXPIRES:
        return

    try:
        from app.services.supabase_client import get_supabase
        sb = get_supabase()

        # ── Tier 1: query with department_type column (post-migration) ────────
        rows = []
        try:
            rows = (
                sb.table("departments")
                .select("slug, department_type")
                .eq("is_active", True)
                .execute()
                .data or []
            )
        except Exception as col_err:
            # Column doesn't exist yet — pre-migration state, fall to Tier 2
            logger.info(
                "[RBAC] department_type column not found (%s) — "
                "using slug-only query with keyword classification (pre-migration)",
                col_err,
            )
            try:
                slug_rows = (
                    sb.table("departments")
                    .select("slug")
                    .eq("is_active", True)
                    .execute()
                    .data or []
                )
                rows = [
                    {"slug": r["slug"], "department_type": None}
                    for r in slug_rows if r.get("slug")
                ]
            except Exception as slug_err:
                logger.warning("[RBAC] Slug-only dept query also failed: %s", slug_err)
                _DEPT_TYPE_CACHE_EXPIRES = float("inf") if _DEPT_TYPE_CACHE else 0.0
                return

        # ── Build cache: seed first, then overlay DB rows ─────────────────────
        new_cache = dict(_DEPT_TYPE_SEED)
        for row in rows:
            slug = (row.get("slug") or "").lower().strip()
            if not slug:
                continue
            dept_type = (row.get("department_type") or "").lower().strip()
            if dept_type:
                new_cache[slug] = dept_type
            elif slug not in new_cache:
                # No column value — classify by keyword
                new_cache[slug] = _classify_dept_by_slug(slug)

        _DEPT_TYPE_CACHE.clear()
        _DEPT_TYPE_CACHE.update(new_cache)
        _DEPT_TYPE_CACHE_EXPIRES = time.time() + _DEPT_TYPE_CACHE_TTL
        logger.debug("[RBAC] Dept type cache refreshed: %d entries", len(_DEPT_TYPE_CACHE))
    except Exception as e:
        logger.warning("[RBAC] Could not refresh dept type cache: %s", e)
        # Keep using whatever is in the cache (stale or seed)
        _DEPT_TYPE_CACHE_EXPIRES = float("inf") if _DEPT_TYPE_CACHE else 0.0


def _classify_dept_by_slug(slug: str) -> str:
    """
    Transition fallback: classify a slug that has no `department_type` in the DB.

    This is ONLY used when the `department_type` column hasn't been populated yet.
    Once all rows have `department_type` set, this function is never called.

    Logic: admin/billing slugs are explicitly matched; everything else is clinical.
    This is correct because clinical departments have diverse, unpredictable names
    (Gynaecology, Cardiology, Oncology, Neonatal, Dermatology...) while admin and
    billing slugs are small, well-known sets.
    """
    s = slug.lower()
    if any(kw in s for kw in ("billing", "revenue", "finance")):
        return DepartmentType.BILLING.value
    if any(kw in s for kw in ("admin", "hr", "compliance", "legal")):
        return DepartmentType.ADMIN.value
    if s in ("general", "config", "query", "admission", "encounter", "prescription"):
        return DepartmentType.SYSTEM.value
    # Default: clinical. This makes new departments safe — they're treated as
    # patient-care departments which is the most common case for new hospital wings.
    return DepartmentType.CLINICAL.value


def get_department_type(slug: str) -> DepartmentType:
    """
    Return the DepartmentType for a department slug.

    Priority:
      1. In-memory cache (populated from `departments.department_type` DB column)
      2. Seed defaults (system/billing/admin slugs that are always known)
      3. Keyword-based fallback (transition measure before DB column is populated)

    This is the SINGLE function all RBAC access decisions must call.
    No other code should classify departments by checking slug names.
    """
    _refresh_dept_type_cache()
    slug_lower = slug.lower().strip()

    raw = _DEPT_TYPE_CACHE.get(slug_lower) or _DEPT_TYPE_SEED.get(slug_lower)
    if raw:
        try:
            return DepartmentType(raw)
        except ValueError:
            pass

    # Not in cache — classify and add to cache
    classified = _classify_dept_by_slug(slug_lower)
    _DEPT_TYPE_CACHE[slug_lower] = classified
    return DepartmentType(classified)


def get_active_departments() -> list[dict]:
    """
    Return all active departments from the database.
    Includes both builtin and custom (dynamic) departments.
    Falls back to the hardcoded Department enum if DB is unreachable.

    Returns list of dicts: [{"slug": "icu", "display_name": "ICU",
                              "department_type": "clinical"}, ...]
    """
    try:
        from app.services.supabase_client import get_supabase
        sb = get_supabase()
        try:
            res = (
                sb.table("departments")
                .select("slug, display_name, agent_type, department_type")
                .eq("is_active", True)
                .execute()
            )
        except Exception as col_err:
            logger.info(
                "[RBAC] department_type column not available while loading active "
                "departments (%s); using slug-only department metadata",
                col_err,
            )
            res = (
                sb.table("departments")
                .select("slug, display_name, agent_type")
                .eq("is_active", True)
                .execute()
            )
        if res.data:
            # Ensure every row has a department_type (backfill on the fly)
            for row in res.data:
                if not row.get("department_type"):
                    row["department_type"] = _classify_dept_by_slug(row.get("slug", ""))
            return res.data
    except Exception as e:
        logger.debug(f"Dynamic dept load failed, using enum fallback: {e}")

    # Fallback to hardcoded enum (system slugs only)
    return [
        {
            "slug": d.value,
            "display_name": d.value.upper(),
            "agent_type": "builtin",
            "department_type": get_department_type(d.value).value,
        }
        for d in Department
    ]


def is_valid_department(slug: str) -> bool:
    """
    Check if a department slug is valid — either a system slug or
    registered in the departments table.
    """
    # System slugs are always valid
    if slug in SYSTEM_DEPT_SLUGS:
        return True
    # Check enum
    if slug in {d.value for d in Department}:
        return True
    # Check DB
    try:
        from app.services.supabase_client import get_supabase
        sb = get_supabase()
        res = (
            sb.table("departments")
            .select("slug")
            .eq("slug", slug)
            .eq("is_active", True)
            .execute()
        )
        return bool(res.data)
    except Exception:
        return False


# ── Role hierarchy levels ─────────────────────────────────────────────────────

ROLE_LEVELS: dict[HospitalRole, int] = {
    HospitalRole.BOARD:            100,
    HospitalRole.CMO:              90,
    HospitalRole.DEPT_HEAD:        70,
    HospitalRole.DOCTOR:           50,
    HospitalRole.BILLING_ADMIN:    35,
    HospitalRole.NURSE:            30,
    HospitalRole.BILLING_STAFF:    25,
    HospitalRole.ADMIN:            20,
    HospitalRole.RECEPTIONIST:     15,
    HospitalRole.BILLING_READONLY: 10,
}


# ── Role permission scopes ────────────────────────────────────────────────────

ROLE_PERMISSIONS: dict[HospitalRole, set] = {
    HospitalRole.BOARD: {
        "read:aggregate_metrics",
        "read:kpi_dashboard",
        "read:all_departments",
        "write:staff_management",
        "write:onboarding",
    },
    HospitalRole.CMO: {
        "read:aggregate_metrics",
        "read:kpi_dashboard",
        "read:all_departments",
        "read:patient_summary",
        "write:escalation_override",
        "read:audit_logs",
        "trigger:resource_allocation",
        "write:staff_management",
    },
    HospitalRole.DEPT_HEAD: {
        "read:department_data",
        "read:department_kpi",
        "read:patient_summary",
        "write:department_schedule",
        "write:escalation",
        "read:staff_roster",
    },
    HospitalRole.DOCTOR: {
        "read:department_data",
        "read:own_patients",
        "write:clinical_notes",
        "write:medication_order",
        "write:discharge_plan",
        "read:lab_results",
        "read:radiology_reports",
    },
    HospitalRole.NURSE: {
        "read:department_data",
        "read:assigned_patients",
        "read:vitals",
        "write:vitals",
        "read:medication_orders",
        "write:care_notes",
    },
    HospitalRole.ADMIN: {
        "read:department_data",
        "read:schedules",
        "write:schedules",
        "read:billing",
        "write:billing",
        "read:staff_roster",
    },
    HospitalRole.RECEPTIONIST: {
        "read:department_data",
        "write:encounter_create",
        "read:encounters",
        "write:admission_create",
        "read:patient_directory",
        "read:billing",
        "write:billing_charges",
        "read:assigned_patients",
        "read:vitals",
    },
    HospitalRole.BILLING_STAFF: {
        "read:department_data",
        "read:billing",
        "write:billing",
        "write:billing_charges",
        "read:encounters",
        "read:patient_directory",
        "write:claim_submit",
        "write:prior_auth",
        "write:payment_post",
        "read:billing_reports",
    },
    HospitalRole.BILLING_ADMIN: {
        "read:department_data",
        "read:billing",
        "write:billing",
        "write:billing_charges",
        "read:encounters",
        "read:patient_directory",
        "write:claim_submit",
        "write:prior_auth",
        "write:payment_post",
        "write:denial_management",
        "read:billing_reports",
        "write:write_off",
    },
    HospitalRole.BILLING_READONLY: {
        "read:department_data",
        "read:billing",
        "read:encounters",
        "read:patient_directory",
        "read:billing_reports",
    },
}


# ── Role permission helpers ───────────────────────────────────────────────────

def has_permission(roles: "list[HospitalRole] | HospitalRole", permission: str) -> bool:
    """
    Check if any of the user's roles grants the requested permission.
    Accepts both a single role (backwards compat) and a list.
    """
    if isinstance(roles, HospitalRole):
        roles = [roles]
    return permission in get_effective_permissions(roles)


def get_effective_permissions(roles: "list[HospitalRole]") -> set[str]:
    """Union of all permission sets across all active roles."""
    result: set[str] = set()
    for role in roles:
        result |= ROLE_PERMISSIONS.get(role, set())
    return result


def get_max_role_level(roles: "list[HospitalRole] | HospitalRole") -> int:
    """Highest privilege level across all roles."""
    if isinstance(roles, HospitalRole):
        roles = [roles]
    return max((ROLE_LEVELS.get(r, 0) for r in roles), default=0)


def can_access_department(
    roles: "list[HospitalRole] | HospitalRole",
    user_department: str,
    target_department: str,
) -> bool:
    """
    Enforce horizontal isolation using role level — NOT slug names.

    Board and CMO can access everything (vertical visibility).
    Everyone else must match their own department.
    Fine-grained cross-department logic is in AccessControlEngine.evaluate_department_access()
    which uses department TYPES from the DB.
    """
    if isinstance(roles, HospitalRole):
        roles = [roles]
    high_privilege = {HospitalRole.BOARD, HospitalRole.CMO}
    if any(r in high_privilege for r in roles):
        return True
    return user_department == target_department


def get_role_level(role: HospitalRole) -> int:
    """Return the numeric privilege level for a role."""
    return ROLE_LEVELS.get(role, 0)
