"""
Access Control Engine

This module implements the core access control logic for the RBAC system.
It evaluates access permissions based on user roles, departments, and resource types.
"""

from dataclasses import dataclass
from typing import Optional, Dict, Any, List
from enum import Enum
import time
import logging
from datetime import datetime

from app.models.user import TokenPayload
from app.core.auth.rbac import HospitalRole as Role, Department
from app.services.supabase_client import get_supabase

logger = logging.getLogger(__name__)


class AccessLevel(Enum):
    """Access levels for resources"""
    NONE = "none"
    READ = "read"
    WRITE = "write"
    ADMIN = "admin"


@dataclass
class AccessDecision:
    """Result of an access control check"""
    granted: bool
    reason: Optional[str] = None
    access_level: AccessLevel = AccessLevel.NONE
    emergency_override: bool = False


@dataclass
class AccessRules:
    """Complete access rule definition for a role"""
    role_name: str
    role_type: str  # 'standard' or 'custom'
    departments: Dict[str, Any]
    clinical_data: Dict[str, Any]
    hr_access: Dict[str, Any]
    finance_access: Dict[str, Any]
    pharmacy_access: Dict[str, Any]
    lab_radiology_access: Dict[str, Any]
    compliance_access: Dict[str, Any]
    admin_access: Dict[str, Any]
    special_permissions: Dict[str, Any]
    data_sensitivity_max: int
    audit_requirements: Dict[str, Any]


class AccessControlEngine:
    """
    Main access control engine for evaluating permissions.
    
    This engine:
    - Loads and caches access rules for standard and custom roles
    - Evaluates access permissions based on role, department, and resource
    - Handles emergency override checks
    - Returns structured access decisions with denial reasons
    """
    
    def __init__(self):
        self._cache: Dict[str, tuple[AccessRules, float]] = {}
        self._cache_ttl = 300  # 5 minutes
        self._sb = get_supabase()
        
    def check_access(
        self,
        user: TokenPayload,
        target_department: str,
        action: str = "view",
        resource_type: str = "department_data",
        resource_id: Optional[str] = None
    ) -> AccessDecision:
        """
        Check if user has access to perform action on resource.
        
        Args:
            user: JWT token payload with role and department
            target_department: Department being accessed
            action: Action being performed (view, modify, prescribe, etc.)
            resource_type: Type of resource (patient_record, staff_data, etc.)
            resource_id: Specific resource ID (optional)
            
        Returns:
            AccessDecision with granted status and reason
        """
        # Check for emergency override first
        if self.check_emergency_override(user.id, target_department):
            return AccessDecision(
                granted=True,
                access_level=AccessLevel.ADMIN,
                emergency_override=True,
                reason="Emergency override active"
            )
        
        # Load access rules for user's role
        rules = self.load_role_rules(user.role.value, user.custom_role_id)
        
        # Evaluate department access
        dept_access = self.evaluate_department_access(
            user.role.value,
            user.department.value,
            target_department,
            rules
        )
        
        if not dept_access:
            return AccessDecision(
                granted=False,
                access_level=AccessLevel.NONE,
                reason=f"Access denied: {user.role.value} role cannot access {target_department} department"
            )
        
        # Evaluate resource-specific permissions
        resource_access = self.evaluate_resource_access(
            user.role.value,
            target_department,
            action,
            resource_type,
            rules
        )
        
        if not resource_access["granted"]:
            return AccessDecision(
                granted=False,
                access_level=AccessLevel.NONE,
                reason=resource_access["reason"]
            )
        
        return AccessDecision(
            granted=True,
            access_level=resource_access["access_level"],
            reason="Access granted"
        )
    
    def load_role_rules(self, role: str, custom_role_id: Optional[str] = None) -> AccessRules:
        """
        Load access rules for a role from cache or database.
        
        Args:
            role: Role name (e.g., 'doctor', 'nurse')
            custom_role_id: UUID of custom role if applicable
            
        Returns:
            AccessRules object with complete access permissions
        """
        cache_key = f"{role}:{custom_role_id or 'standard'}"
        
        # Check cache
        if cache_key in self._cache:
            cached_rules, cached_at = self._cache[cache_key]
            if time.time() - cached_at < self._cache_ttl:
                return cached_rules
        
        # Load from database or use standard rules
        if custom_role_id:
            rules = self._load_custom_role_from_db(custom_role_id)
        else:
            rules = self._get_standard_role_rules(role)
        
        # Cache the rules
        self._cache[cache_key] = (rules, time.time())
        return rules
    
    def check_emergency_override(self, user_id: str, department: str) -> bool:
        """
        Check if user has active emergency override for department.
        
        Args:
            user_id: User UUID
            department: Department name
            
        Returns:
            True if active override exists, False otherwise
        """
        try:
            from app.core.access_control.emergency import get_emergency_manager
            manager = get_emergency_manager()
            return manager.check_active_override(user_id, department)
        except Exception as e:
            logger.error(f"Error checking emergency override: {e}")
            return False
    
    def evaluate_department_access(
        self,
        user_role: str,
        user_dept: str,
        target_dept: str,
        access_rules: AccessRules
    ) -> bool:
        """
        Evaluate if user can access target department.
        
        Args:
            user_role: User's role
            user_dept: User's primary department
            target_dept: Target department being accessed
            access_rules: User's access rules
            
        Returns:
            True if access granted, False otherwise
        """
        # Board and CMO have cross-department access
        if user_role in ["board", "cmo"]:
            return True
        
        # Check if user's primary department matches
        if user_dept == target_dept:
            return True
        
        # Check custom role multi-department access
        if access_rules.role_type == "custom":
            if access_rules.departments.get("multi_department"):
                accessible = access_rules.departments.get("accessible", [])
                return target_dept in accessible
        
        # Check standard role cross-department permissions using DEPARTMENT TYPE
        # — not slug names. This makes the system fully adaptive to any custom
        # department (Gynaecology, Cardiology, Oncology, Neonatal, etc.).
        # The department_type column in the `departments` DB table is the
        # authoritative source. Adding a new dept with type='clinical' immediately
        # makes it accessible to Doctors/Nurses with zero code changes.
        from app.core.auth.rbac import get_department_type, DepartmentType

        target_type = get_department_type(target_dept)

        if user_role == "dept_head":
            # Dept heads access all clinical departments (any type='clinical' in DB)
            # plus system virtual routing agents — but NOT billing or admin depts
            return target_type in (DepartmentType.CLINICAL, DepartmentType.SYSTEM)

        if user_role == "doctor":
            # Doctors: clinical departments ONLY — NO billing, admin, or HR.
            # System slugs (query, admission, encounter, prescription) are virtual
            # routing agents, not data stores, so Doctors pass through them.
            return target_type in (DepartmentType.CLINICAL, DepartmentType.SYSTEM)

        if user_role == "nurse":
            # Nurses: same routing scope as doctors — clinical + system virtual agents.
            # NO billing access; financial data is off-limits for clinical staff.
            return target_type in (DepartmentType.CLINICAL, DepartmentType.SYSTEM)

        if user_role == "admin":
            # Admins have read access across all department types
            return True

        if user_role == "receptionist":
            # Receptionist: clinical access PLUS billing (to register charges)
            return target_type in (DepartmentType.CLINICAL, DepartmentType.BILLING,
                                   DepartmentType.SYSTEM)

        # Billing roles: billing + system virtual agents for claims context
        # but NOT clinical depts (ICU, ER, Gynaecology, Cardiology...)
        if user_role in ("billing_admin", "billing_staff"):
            return target_type in (DepartmentType.BILLING, DepartmentType.SYSTEM)

        if user_role == "billing_readonly":
            return target_type in (DepartmentType.BILLING, DepartmentType.SYSTEM)

        return False
    
    def evaluate_resource_access(
        self,
        user_role: str,
        target_dept: str,
        action: str,
        resource_type: str,
        access_rules: AccessRules
    ) -> Dict[str, Any]:
        """
        Evaluate resource-specific access permissions.
        
        Args:
            user_role: User's role
            target_dept: Target department
            action: Action being performed
            resource_type: Type of resource
            access_rules: User's access rules
            
        Returns:
            Dict with 'granted', 'access_level', and 'reason'
        """
        # HR Department access
        if target_dept == "hr":
            return self._evaluate_hr_access(user_role, action, access_rules)
        
        # Finance Department access
        if target_dept == "finance":
            return self._evaluate_finance_access(user_role, action, access_rules)
        
        # Pharmacy Department access
        if target_dept == "pharmacy":
            return self._evaluate_pharmacy_access(user_role, action, access_rules)

        # Board/CMO already passed department access. For dynamic departments
        # without explicit resource rules, preserve their oversight visibility.
        if user_role == "board" and action in ["view", "read", "query", "status", "metrics"]:
            return {
                "granted": True,
                "access_level": AccessLevel.READ,
                "reason": "Board can view department metrics and status",
            }
        if user_role == "cmo":
            return {
                "granted": True,
                "access_level": AccessLevel.ADMIN,
                "reason": "CMO has full clinical oversight access",
            }
        
        # Clinical departments (ICU, ER, Surgery) + virtual routing depts
        # encounter and billing are routing slugs — real RBAC lives inside each agent
        if target_dept in ["icu", "er", "surgery", "admission", "encounter", "billing"]:
            return self._evaluate_clinical_access(user_role, action, access_rules, target_dept)
        
        # Check for custom/dynamic departments
        custom_dept_access = self._evaluate_custom_department_access(
            user_role, target_dept, action, access_rules
        )
        if custom_dept_access:
            return custom_dept_access
        
        # Default: grant read access
        return {
            "granted": True,
            "access_level": AccessLevel.READ,
            "reason": "Default read access granted"
        }
    
    def _evaluate_hr_access(self, user_role: str, action: str, rules: AccessRules) -> Dict[str, Any]:
        """Evaluate HR department access"""
        if user_role == "board":
            return {"granted": True, "access_level": AccessLevel.ADMIN, "reason": "Board has full HR access"}
        
        if user_role == "cmo":
            if action in ["view", "read"]:
                return {"granted": True, "access_level": AccessLevel.READ, "reason": "CMO has read access to HR"}
            return {"granted": False, "access_level": AccessLevel.NONE, "reason": "CMO cannot modify HR data"}
        
        if user_role in ["dept_head", "doctor", "nurse"]:
            if action in ["view", "read"]:
                return {"granted": True, "access_level": AccessLevel.READ, "reason": f"{user_role} can view staff schedules"}
            return {"granted": False, "access_level": AccessLevel.NONE, "reason": f"{user_role} cannot modify HR data"}
        
        if user_role == "admin":
            if action in ["view", "read"]:
                return {"granted": True, "access_level": AccessLevel.READ, "reason": "Admin has read access to HR"}
            if action in ["update_schedule"]:
                return {"granted": True, "access_level": AccessLevel.WRITE, "reason": "Admin can update schedules"}
            return {"granted": False, "access_level": AccessLevel.NONE, "reason": "Admin cannot hire/fire staff"}
        
        return {"granted": False, "access_level": AccessLevel.NONE, "reason": "No HR access for this role"}
    
    def _evaluate_finance_access(self, user_role: str, action: str, rules: AccessRules) -> Dict[str, Any]:
        """Evaluate Finance department access"""
        if user_role == "board":
            return {"granted": True, "access_level": AccessLevel.ADMIN, "reason": "Board has full Finance access"}
        
        if user_role == "cmo":
            if action in ["view", "read"]:
                return {"granted": True, "access_level": AccessLevel.READ, "reason": "CMO can view budgets"}
            return {"granted": False, "access_level": AccessLevel.NONE, "reason": "CMO cannot approve payments"}
        
        if user_role == "dept_head":
            if action in ["view", "read"]:
                return {"granted": True, "access_level": AccessLevel.READ, "reason": "Dept Head can view own department budget"}
            return {"granted": False, "access_level": AccessLevel.NONE, "reason": "Dept Head cannot approve budgets"}
        
        if user_role == "admin":
            if action in ["view", "read"]:
                return {"granted": True, "access_level": AccessLevel.READ, "reason": "Admin can view reports"}
            if action in ["data_entry"]:
                return {"granted": True, "access_level": AccessLevel.WRITE, "reason": "Admin can enter data"}
            return {"granted": False, "access_level": AccessLevel.NONE, "reason": "Admin cannot approve payments"}
        
        return {"granted": False, "access_level": AccessLevel.NONE, "reason": "No Finance access for this role"}
    
    def _evaluate_pharmacy_access(self, user_role: str, action: str, rules: AccessRules) -> Dict[str, Any]:
        """Evaluate Pharmacy department access"""
        if user_role == "board":
            if action in ["view", "read"]:
                return {"granted": True, "access_level": AccessLevel.READ, "reason": "Board can view pharmacy inventory"}
            return {"granted": False, "access_level": AccessLevel.NONE, "reason": "Board cannot prescribe medications"}
        
        if user_role == "cmo":
            return {"granted": True, "access_level": AccessLevel.ADMIN, "reason": "CMO has full Pharmacy access"}
        
        if user_role == "doctor":
            if action in ["prescribe", "write"]:
                return {"granted": True, "access_level": AccessLevel.WRITE, "reason": "Doctor can prescribe medications"}
            if action in ["view", "read"]:
                return {"granted": True, "access_level": AccessLevel.READ, "reason": "Doctor can view drug interactions"}
            return {"granted": False, "access_level": AccessLevel.NONE, "reason": "Doctor cannot manage inventory"}
        
        if user_role == "nurse":
            if action in ["view", "read"]:
                return {"granted": True, "access_level": AccessLevel.READ, "reason": "Nurse can view medication orders"}
            if action in ["mark_administered"]:
                return {"granted": True, "access_level": AccessLevel.WRITE, "reason": "Nurse can mark medications administered"}
            return {"granted": False, "access_level": AccessLevel.NONE, "reason": "Nurse cannot prescribe medications"}
        
        if user_role == "admin":
            if action in ["view", "read"]:
                return {"granted": True, "access_level": AccessLevel.READ, "reason": "Admin can view inventory reports"}
            return {"granted": False, "access_level": AccessLevel.NONE, "reason": "Admin cannot prescribe or dispense"}
        
        return {"granted": False, "access_level": AccessLevel.NONE, "reason": "No Pharmacy access for this role"}
    
    def _evaluate_clinical_access(self, user_role: str, action: str, rules: AccessRules, target_dept: str = "") -> Dict[str, Any]:
        """Evaluate clinical department access (ICU, ER, Surgery, encounter, admission, billing)"""
        if user_role == "board":
            # Board has full admin access to billing (invoices, claims, payments) and admin operations
            if target_dept in ["billing", "encounter", "admission"]:
                return {"granted": True, "access_level": AccessLevel.ADMIN, "reason": "Board has full access to billing operations"}
            # Board can view all clinical data including bed availability, metrics, and high-level patient info
            # Board cannot perform clinical actions like prescribing or modifying patient records
            if action in ["view", "read", "query", "status", "metrics", "availability"]:
                return {"granted": True, "access_level": AccessLevel.READ, "reason": "Board can view clinical metrics and status"}
            return {"granted": False, "access_level": AccessLevel.NONE, "reason": "Board cannot perform clinical actions"}
        
        if user_role == "cmo":
            return {"granted": True, "access_level": AccessLevel.ADMIN, "reason": "CMO has full clinical access"}
        
        if user_role in ["dept_head", "doctor", "nurse"]:
            return {"granted": True, "access_level": AccessLevel.WRITE, "reason": f"{user_role} has clinical access"}
        
        if user_role == "admin":
            # Admin has full write access to billing, encounter, and admission (administrative tasks)
            if target_dept in ["billing", "encounter", "admission"]:
                return {"granted": True, "access_level": AccessLevel.WRITE, "reason": "Admin has full access to billing, encounter, and admission operations"}
            # Admin has read-only access to clinical departments (ICU, ER, Surgery)
            if action in ["view", "read"]:
                return {"granted": True, "access_level": AccessLevel.READ, "reason": "Admin can view schedules and capacity"}
            return {"granted": False, "access_level": AccessLevel.NONE, "reason": "Admin cannot access patient records"}
        
        if user_role == "receptionist":
            # Receptionist gets nurse-equivalent clinical access + billing write
            if target_dept in ["encounter", "admission", "billing"]:
                return {"granted": True, "access_level": AccessLevel.WRITE,
                        "reason": "Receptionist has encounter/admission/billing access"}
            # For other clinical depts (ICU, ER, etc.), read-only like nurse
            if action in ["view", "read", "query", "status"]:
                return {"granted": True, "access_level": AccessLevel.READ,
                        "reason": "Receptionist can view clinical department data"}
            return {"granted": False, "access_level": AccessLevel.NONE,
                    "reason": "Receptionist cannot perform clinical actions"}
        
        # ── Billing-specific roles ───────────────────────────────────────────
        if user_role in ["billing_admin", "billing_staff", "billing_readonly"]:
            if target_dept == "billing":
                if user_role == "billing_readonly":
                    return {"granted": True, "access_level": AccessLevel.READ,
                            "reason": "Billing readonly has view access to billing data"}
                return {"granted": True, "access_level": AccessLevel.WRITE,
                        "reason": f"{user_role} has full billing access"}
            # Billing roles can view encounter/admission data (needed for claims)
            if target_dept in ["encounter", "admission"]:
                if action in ["view", "read", "query", "status"]:
                    return {"granted": True, "access_level": AccessLevel.READ,
                            "reason": f"{user_role} can view encounter/admission data for billing"}
                return {"granted": False, "access_level": AccessLevel.NONE,
                        "reason": "Billing roles cannot modify clinical records"}
            # Read-only access to other departments for reference
            if action in ["view", "read", "query", "status"]:
                return {"granted": True, "access_level": AccessLevel.READ,
                        "reason": f"{user_role} can view department data for billing reference"}
            return {"granted": False, "access_level": AccessLevel.NONE,
                    "reason": "Billing roles cannot perform clinical actions"}
        
        return {"granted": False, "access_level": AccessLevel.NONE, "reason": "No clinical access for this role"}
    
    def _load_custom_role_from_db(self, custom_role_id: str) -> AccessRules:
        """Load custom role from database"""
        try:
            result = self._sb.table("custom_roles").select("*").eq("id", custom_role_id).single().execute()
            role_data = result.data
            access_rules = role_data["access_rules"]
            
            return AccessRules(
                role_name=role_data["role_name"],
                role_type="custom",
                departments=access_rules.get("departments", {}),
                clinical_data=access_rules.get("clinical_data", {}),
                hr_access=access_rules.get("hr_access", {}),
                finance_access=access_rules.get("finance_access", {}),
                pharmacy_access=access_rules.get("pharmacy_access", {}),
                lab_radiology_access=access_rules.get("lab_radiology_access", {}),
                compliance_access=access_rules.get("compliance_access", {}),
                admin_access=access_rules.get("admin_access", {}),
                special_permissions=access_rules.get("special_permissions", {}),
                data_sensitivity_max=access_rules.get("data_sensitivity_max", 3),
                audit_requirements=access_rules.get("audit_requirements", {})
            )
        except Exception as e:
            # Fallback to standard role if custom role not found
            return self._get_standard_role_rules("doctor")
    
    def _get_standard_role_rules(self, role: str) -> AccessRules:
        """Get standard role access rules"""
        # Default empty rules
        default_rules = {
            "departments": {"primary": "general", "multi_department": False, "accessible": []},
            "clinical_data": {},
            "hr_access": {},
            "finance_access": {},
            "pharmacy_access": {},
            "lab_radiology_access": {},
            "compliance_access": {},
            "admin_access": {},
            "special_permissions": {},
            "data_sensitivity_max": 2,
            "audit_requirements": {}
        }
        
        return AccessRules(
            role_name=role,
            role_type="standard",
            departments=default_rules["departments"],
            clinical_data=default_rules["clinical_data"],
            hr_access=default_rules["hr_access"],
            finance_access=default_rules["finance_access"],
            pharmacy_access=default_rules["pharmacy_access"],
            lab_radiology_access=default_rules["lab_radiology_access"],
            compliance_access=default_rules["compliance_access"],
            admin_access=default_rules["admin_access"],
            special_permissions=default_rules["special_permissions"],
            data_sensitivity_max=default_rules["data_sensitivity_max"],
            audit_requirements=default_rules["audit_requirements"]
        )
    
    def _evaluate_custom_department_access(
        self,
        user_role: str,
        target_dept: str,
        action: str,
        access_rules: AccessRules
    ) -> Optional[Dict[str, Any]]:
        """
        Evaluate access for custom/dynamic departments.
        
        This method loads department-specific RBAC rules from the database
        and evaluates access based on those rules.
        
        Args:
            user_role: User's role
            target_dept: Target department (custom/dynamic)
            action: Action being performed
            access_rules: User's access rules
            
        Returns:
            Dict with access decision, or None if department not found
        """
        try:
            # Check if this is a registered custom department
            dept_info = self._sb.table("departments").select(
                "slug, rbac_rules"
            ).eq("slug", target_dept).eq("is_active", True).single().execute()
            
            if not dept_info.data:
                return None
            
            rbac_rules = dept_info.data.get("rbac_rules", {})
            
            # If no RBAC rules defined, use default clinical access pattern
            if not rbac_rules or not isinstance(rbac_rules, dict):
                return self._evaluate_clinical_access(user_role, action, access_rules)
            
            # Check if user's role is in the allowed roles for this department
            allowed_roles = rbac_rules.get("allowed_roles", [])
            if user_role in allowed_roles:
                access_level_str = rbac_rules.get("access_level", {}).get(user_role, "read")
                access_level = AccessLevel.READ
                if access_level_str == "write":
                    access_level = AccessLevel.WRITE
                elif access_level_str == "admin":
                    access_level = AccessLevel.ADMIN
                
                return {
                    "granted": True,
                    "access_level": access_level,
                    "reason": f"{user_role} has {access_level_str} access to {target_dept} department"
                }
            
            # Check if role has conditional access
            conditional_access = rbac_rules.get("conditional_access", {})
            if user_role in conditional_access:
                conditions = conditional_access[user_role]
                # For now, grant read access if any conditions exist
                # Future: implement condition evaluation (time-based, location-based, etc.)
                return {
                    "granted": True,
                    "access_level": AccessLevel.READ,
                    "reason": f"{user_role} has conditional access to {target_dept} department"
                }
            
            # No access defined for this role
            return {
                "granted": False,
                "access_level": AccessLevel.NONE,
                "reason": f"{user_role} role does not have access to {target_dept} department"
            }
            
        except Exception as e:
            logger.debug(f"Custom department access check failed for {target_dept}: {e}")
            return None


# Global instance
_access_engine: Optional[AccessControlEngine] = None


def get_access_engine() -> AccessControlEngine:
    """Get or create the global access control engine instance"""
    global _access_engine
    if _access_engine is None:
        _access_engine = AccessControlEngine()
    return _access_engine
