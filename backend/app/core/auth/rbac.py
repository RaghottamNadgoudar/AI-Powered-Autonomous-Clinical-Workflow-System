"""
RBAC (Role-Based Access Control) definitions for the hospital hierarchy.
Models the governance DAG from the system design:

    Board/CMO → Department Heads → Doctors → Nurses → Admin

Vertical visibility: higher roles see all data in their subtree.
Horizontal isolation: Dept A cannot read Dept B patient data.
"""

from enum import Enum
import logging

logger = logging.getLogger(__name__)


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


class Department(str, Enum):
    """Hospital departments that map to agent modules.
    
    These are the STANDARD known departments. Custom hospital departments
    are stored in the `departments` table and loaded dynamically via
    get_active_departments(). This enum serves as the fallback set.
    
    NOTE: Compliance is NOT a department - it's a function/access type.
    Compliance staff work across all departments for auditing and oversight.
    """
    ICU         = "icu"
    ER          = "er"
    SURGERY     = "surgery"
    PHARMACY    = "pharmacy"
    RADIOLOGY   = "radiology"
    LAB         = "lab"
    HR          = "hr"
    FINANCE     = "finance"
    ADMIN       = "admin"
    GENERAL     = "general"      # Cross-department (CMO, Board)
    CONFIG      = "config"       # Configuration agent (setup phase only)
    BILLING     = "billing"      # Billing & Revenue Cycle department


def get_active_departments() -> list[dict]:
    """
    Return all active departments from the database.
    Includes both builtin and custom (dynamic) departments.
    Falls back to the hardcoded Department enum if DB is unreachable.
    
    Returns list of dicts: [{"slug": "icu", "display_name": "ICU"}, ...]
    """
    try:
        from app.services.supabase_client import get_supabase
        sb = get_supabase()
        res = sb.table("departments").select("slug, display_name, agent_type").eq("is_active", True).execute()
        if res.data:
            return res.data
    except Exception as e:
        logger.debug(f"Dynamic dept load failed, using enum fallback: {e}")
    
    # Fallback to hardcoded enum
    return [
        {"slug": d.value, "display_name": d.value.upper(), "agent_type": "builtin"}
        for d in Department
    ]


def is_valid_department(slug: str) -> bool:
    """
    Check if a department slug is valid — either in the enum or
    registered in the departments table.
    """
    # Check enum first (fast)
    enum_vals = {d.value for d in Department}
    if slug in enum_vals:
        return True
    # Check DB
    try:
        from app.services.supabase_client import get_supabase
        sb = get_supabase()
        res = sb.table("departments").select("slug").eq("slug", slug).eq("is_active", True).execute()
        return bool(res.data)
    except Exception:
        return False


# Role hierarchy levels — higher number = more privilege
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

# What each role is allowed to do (permission scopes)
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


def has_permission(role: HospitalRole, permission: str) -> bool:
    """Check if a role has a specific permission."""
    return permission in ROLE_PERMISSIONS.get(role, set())


def can_access_department(
    role: HospitalRole,
    user_department: str,
    target_department: str,
) -> bool:
    """
    Enforce horizontal isolation — a dept head can only see their dept.
    CMO and Board can see all departments (vertical visibility).
    Doctors and Nurses are locked to their assigned department.
    """
    if role in (HospitalRole.BOARD, HospitalRole.CMO):
        return True
    return user_department == target_department


def get_role_level(role: HospitalRole) -> int:
    """Return the numeric privilege level for a role."""
    return ROLE_LEVELS.get(role, 0)
