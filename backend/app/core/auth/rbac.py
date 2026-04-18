"""
RBAC (Role-Based Access Control) definitions for the hospital hierarchy.
Models the governance DAG from the system design:

    Board/CMO → Department Heads → Doctors → Nurses → Admin

Vertical visibility: higher roles see all data in their subtree.
Horizontal isolation: Dept A cannot read Dept B patient data.
"""

from enum import Enum


class HospitalRole(str, Enum):
    """
    Hospital staff roles ordered from highest to lowest privilege.
    These map directly to the governance DAG in the system design.
    """
    BOARD       = "board"         # Board of Directors — aggregate-only view
    CMO         = "cmo"           # Chief Medical Officer — full system view
    DEPT_HEAD   = "dept_head"     # Department Head — department-scoped
    DOCTOR      = "doctor"        # Doctor — own patients' full records
    NURSE       = "nurse"         # Nurse — assigned patients (vitals, orders)
    ADMIN       = "admin"         # Admin Staff — scheduling, billing only


class Department(str, Enum):
    """Hospital departments that map to agent modules."""
    ICU         = "icu"
    ER          = "er"
    SURGERY     = "surgery"
    PHARMACY    = "pharmacy"
    RADIOLOGY   = "radiology"
    LAB         = "lab"
    HR          = "hr"
    FINANCE     = "finance"
    COMPLIANCE  = "compliance"
    ADMIN       = "admin"
    GENERAL     = "general"      # Cross-department (CMO, Board)


# Role hierarchy levels — higher number = more privilege
ROLE_LEVELS: dict[HospitalRole, int] = {
    HospitalRole.BOARD:     100,
    HospitalRole.CMO:       90,
    HospitalRole.DEPT_HEAD: 70,
    HospitalRole.DOCTOR:    50,
    HospitalRole.NURSE:     30,
    HospitalRole.ADMIN:     20,
}

# What each role is allowed to do (permission scopes)
ROLE_PERMISSIONS: dict[HospitalRole, set] = {
    HospitalRole.BOARD: {
        "read:aggregate_metrics",
        "read:kpi_dashboard",
    },
    HospitalRole.CMO: {
        "read:aggregate_metrics",
        "read:kpi_dashboard",
        "read:all_departments",
        "read:patient_summary",
        "write:escalation_override",
        "read:audit_logs",
        "trigger:resource_allocation",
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
        "read:own_patients",
        "write:clinical_notes",
        "write:medication_order",
        "write:discharge_plan",
        "read:lab_results",
        "read:radiology_reports",
    },
    HospitalRole.NURSE: {
        "read:assigned_patients",
        "read:vitals",
        "write:vitals",
        "read:medication_orders",
        "write:care_notes",
    },
    HospitalRole.ADMIN: {
        "read:schedules",
        "write:schedules",
        "read:billing",
        "write:billing",
        "read:staff_roster",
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
