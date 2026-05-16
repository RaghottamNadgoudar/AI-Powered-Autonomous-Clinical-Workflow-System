"""
HR Agent — Institutional Governance & Staff Onboarding.

Only the HospitalBoard can create staff. This agent drives a
multi-turn conversation with the Board to collect:
  - Full name, role, department
  - Allowed and restricted departments/actions
  - Custom persona instructions

Once all info is confirmed, it:
  1. Generates a secure random password
  2. Hashes the password
  3. Writes the user to Supabase users table
  4. Writes persona_constraints to Supabase
  5. Sends credentials via email (does NOT show password in response)
  6. Returns the new user profile (without password)

Conversation state is tracked per session_id in memory
(replace with Redis for production multi-instance deployments).
"""

import uuid
import logging
import secrets
import string
from datetime import datetime, timezone
from typing import Optional

from app.agents.base_agent import BaseAgent
from app.core.auth.rbac import HospitalRole, Department

logger = logging.getLogger(__name__)


from app.services.wizard_session_store import WizardSessionStore
# File-backed session store — survives uvicorn --reload hot restarts
_HR_SESSIONS = WizardSessionStore("hr")


# Conversation stages
STAGE_COLLECT_NAME          = "collect_name"
STAGE_COLLECT_CONTACT_EMAIL = "collect_contact_email"   # personal email → for credential delivery
STAGE_COLLECT_ROLE          = "collect_role"
STAGE_COLLECT_DEPT          = "collect_dept"
STAGE_COLLECT_ALLOW         = "collect_allowed"
STAGE_COLLECT_RESTRICT      = "collect_restricted"
STAGE_COLLECT_CUSTOM        = "collect_custom"
STAGE_CONFIRM               = "confirm"
STAGE_DONE                  = "done"

VALID_ROLES = [r.value for r in HospitalRole]
VALID_DEPTS = [d.value for d in Department]

# Human-readable role labels
ROLE_LABELS = {
    "board": "Board of Directors",
    "cmo": "Chief Medical Officer (CMO)",
    "dept_head": "Department Head",
    "doctor": "Doctor",
    "nurse": "Nurse",
    "admin": "Admin Staff",
    "receptionist": "Receptionist",
    "billing_staff": "Billing Coordinator",
    "billing_admin": "Billing Manager",
    "billing_readonly": "Billing Auditor",
}

# Clinical departments — shown for doctor/nurse/dept_head
_CLINICAL_DEPTS = {"icu", "er", "surgery", "pharmacy", "radiology", "lab", "gynecology"}
# Admin departments
_ADMIN_DEPTS = {"hr", "admin"}
# Finance/billing departments
_BILLING_DEPTS = {"billing", "finance"}


def _get_depts_for_role(role: str) -> list[str]:
    """
    Return the departments appropriate for this role.
    Queries DB for custom departments and merges with static defaults.
    """
    # Try to load from DB
    try:
        from app.services.supabase_client import get_supabase
        from app.core.auth.rbac import get_department_type, DepartmentType
        sb = get_supabase()
        rows = sb.table("departments").select("slug, department_type").eq("is_active", True).execute()
        all_db_depts = rows.data or []
    except Exception:
        all_db_depts = []

    # Build slug → type map from DB
    db_map: dict[str, str] = {}
    for row in all_db_depts:
        slug = (row.get("slug") or "").lower().strip()
        dtype = (row.get("department_type") or "clinical").lower().strip()
        if slug:
            db_map[slug] = dtype

    role_lower = role.lower()

    if role_lower in ("board", "cmo"):
        # Show everything except system-only slugs
        return sorted({s for s, t in db_map.items() if t != "system"} |
                      _CLINICAL_DEPTS | _ADMIN_DEPTS | _BILLING_DEPTS)

    if role_lower in ("billing_staff", "billing_admin", "billing_readonly"):
        return sorted({s for s, t in db_map.items() if t == "billing"} | _BILLING_DEPTS)

    if role_lower == "admin":
        return sorted({s for s, t in db_map.items() if t in ("admin", "clinical")} |
                      _ADMIN_DEPTS | _CLINICAL_DEPTS)

    if role_lower == "receptionist":
        return sorted({s for s, t in db_map.items() if t == "clinical"} | _CLINICAL_DEPTS)

    # doctor / nurse / dept_head → clinical only
    return sorted({s for s, t in db_map.items() if t == "clinical"} | _CLINICAL_DEPTS)


def _fmt_depts(depts: list[str]) -> str:
    """Format department list into a readable bullet list."""
    return "\n".join(f"  • {d}" for d in sorted(depts))


def _fmt_roles() -> str:
    """Format all roles into a readable list."""
    lines = []
    for r, label in ROLE_LABELS.items():
        lines.append(f"  • **{r}** — {label}")
    return "\n".join(lines)


def _get_hospital_domain() -> str:
    """Fetch hospital_domain from system_config. Falls back to 'hospital.com'."""
    try:
        from app.services.supabase_client import get_supabase
        sb = get_supabase()
        row = sb.table("system_config").select("hospital_domain").execute()
        if row.data:
            return row.data[0].get("hospital_domain", "") or "hospital.com"
    except Exception as e:
        logger.warning(f"Could not fetch hospital_domain: {e}")
    return "hospital.com"


def _generate_login_email(full_name: str, domain: str) -> str:
    """
    Derive a hospital-branded login email from the staff member's full name.
    Strategy: firstnamelastname@domain  (all lowercase, spaces removed)
    e.g. 'Rajath Kumar' + 'aiims.com' → 'rajathkumar@aiims.com'
    """
    import re
    # Normalise: lowercase, remove non-alpha characters, concatenate words
    clean = re.sub(r"[^a-z]", "", full_name.lower().replace(" ", ""))
    if not clean:
        clean = "staff"
    return f"{clean}@{domain}"


def generate_secure_password(length: int = 12) -> str:
    """
    Generate a secure random password.
    
    Password requirements:
    - At least 12 characters
    - Contains uppercase letters
    - Contains lowercase letters
    - Contains digits
    - Contains special characters
    
    Args:
        length: Password length (minimum 12)
        
    Returns:
        Secure random password
    """
    if length < 12:
        length = 12
    
    # Define character sets
    uppercase = string.ascii_uppercase
    lowercase = string.ascii_lowercase
    digits = string.digits
    special = "!@#$%^&*"
    
    # Ensure at least one character from each set
    password = [
        secrets.choice(uppercase),
        secrets.choice(lowercase),
        secrets.choice(digits),
        secrets.choice(special),
    ]
    
    # Fill the rest with random characters from all sets
    all_chars = uppercase + lowercase + digits + special
    password += [secrets.choice(all_chars) for _ in range(length - 4)]
    
    # Shuffle to avoid predictable patterns
    secrets.SystemRandom().shuffle(password)
    
    return ''.join(password)


class HRAgent(BaseAgent):
    """
    HR Departmental Agent — conversational staff creation.

    The Board initiates a conversation. The agent asks questions
    one at a time, validates answers, and only creates the user
    once the Board explicitly confirms.
    """

    def __init__(self):
        super().__init__(department="hr", name="HR Governance Agent")

    def handle(self, task: dict) -> dict:
        action = task.get("action", "").lower()
        context = task.get("context", {})
        user_role = task.get("user_role", "")
        user_dept = task.get("user_department", "")
        user_id = task.get("user_id", "unknown")

        # Only Board or CMO can create staff
        # Check if action contains staff creation keywords
        staff_creation_keywords = ["add_staff", "create_staff", "onboard", "hire", "create agent",
                                   "create doctor", "create nurse", "add doctor", "add nurse",
                                   "hire doctor", "hire nurse", "new staff", "new doctor", "new nurse"]
        if any(kw in action for kw in staff_creation_keywords):
            if user_role not in (HospitalRole.BOARD.value, HospitalRole.CMO.value):
                return self._error(
                    "Access denied: Only the Hospital Board or CMO can create staff accounts.",
                    {"required_role": "board/cmo", "your_role": user_role},
                )
            return self._start_or_continue_conversation(context, user_id)

        elif any(kw in action for kw in ["list_staff", "view_staff", "show staff", "count", "how many", "available", "number of"]):
            return self._list_staff(action, user_role, user_dept)

        elif any(kw in action for kw in ["deactivate_staff", "remove_staff", "delete staff"]):
            if user_role != HospitalRole.BOARD.value:
                return self._error("Only the Board can deactivate staff.")
            return self._deactivate_staff(context)

        elif any(kw in action for kw in ["hr_status", "status"]):
            return self._get_icu_status_stub()

        else:
            return self._success(
                {"hint": "Available actions: add_staff, list_staff, deactivate_staff"},
                "HR Agent ready. Board-only: add_staff to onboard new personnel.",
            )

    # ── Conversational Staff Creation ─────────────────────────────────────────

    def _start_or_continue_conversation(self, context: dict, user_id: str) -> dict:
        """
        Drive the multi-turn conversation to collect staff details.
        context must contain: session_id, message (user's reply)
        """
        session_id = context.get("session_id") or str(uuid.uuid4())
        message = context.get("message", "").strip()

        # New session
        if session_id not in _HR_SESSIONS:
            _HR_SESSIONS[session_id] = {
                "stage": STAGE_COLLECT_NAME,
                "data": {},
                "created_by": user_id,
            }
            return self._ask(
                session_id,
                STAGE_COLLECT_NAME,
                "👋 Welcome to the Staff Onboarding portal!\n\n"
                "I'm happy to help you get someone new set up. To begin, could you please provide the **full name** of the staff member?",
            )

        session = _HR_SESSIONS[session_id]
        stage = session["stage"]

        # Route to the right stage handler
        handlers = {
            STAGE_COLLECT_NAME:          self._handle_name,
            STAGE_COLLECT_CONTACT_EMAIL: self._handle_contact_email,
            STAGE_COLLECT_ROLE:          self._handle_role,
            STAGE_COLLECT_DEPT:          self._handle_dept,
            STAGE_COLLECT_ALLOW:         self._handle_allowed,
            STAGE_COLLECT_RESTRICT:      self._handle_restricted,
            STAGE_COLLECT_CUSTOM:        self._handle_custom,
            STAGE_CONFIRM:               self._handle_confirm,
        }
        if stage == STAGE_DONE:
            return self._success({"session_id": session_id}, "This onboarding session is already complete.")
        fn = handlers.get(stage)
        if not fn:
            return self._error("Unknown conversation stage.")
        result = fn(session_id, session, message)
        # Write session back — WizardSessionStore returns copies, mutations
        # must be persisted explicitly after each handler runs.
        if session_id in _HR_SESSIONS:
            _HR_SESSIONS[session_id] = session
        return result

    def _handle_name(self, sid: str, session: dict, message: str) -> dict:
        if len(message) < 2:
            return self._ask(sid, STAGE_COLLECT_NAME,
                             "Please provide a valid full name (at least 2 characters).")
        full_name = message.strip()
        session["data"]["full_name"] = full_name

        # Pre-compute the hospital-branded login email and show it to HR
        domain = _get_hospital_domain()
        login_email = _generate_login_email(full_name, domain)
        session["data"]["login_email"] = login_email  # stored for later creation

        session["stage"] = STAGE_COLLECT_CONTACT_EMAIL
        return self._ask(
            sid, STAGE_COLLECT_CONTACT_EMAIL,
            f"✅ Great! Onboarding **{full_name}**.\n"
            f"🏥 Their hospital login email will be: `{login_email}`\n\n"
            f"📧 What is their **personal contact email address**?\n"
            f"_(Credentials and temporary password will be sent here — this is NOT their login email)_",
        )

    def _handle_contact_email(self, sid: str, session: dict, message: str) -> dict:
        contact_email = message.strip().lower()

        # Basic email validation
        if "@" not in contact_email or "." not in contact_email.split("@")[1]:
            return self._ask(sid, STAGE_COLLECT_CONTACT_EMAIL,
                             "Please provide a valid personal email address (e.g., rajath@gmail.com)")

        session["data"]["contact_email"] = contact_email
        session["stage"] = STAGE_COLLECT_ROLE
        login_email = session["data"]["login_email"]
        return self._ask(
            sid, STAGE_COLLECT_ROLE,
            f"📬 Perfect! Credentials will be sent to **{contact_email}**.\n"
            f"_(Login email: `{login_email}`)_\n\n"
            f"👔 What **role** should they have?\n\n"
            f"{_fmt_roles()}",
        )

    def _handle_role(self, sid: str, session: dict, message: str) -> dict:
        role = message.lower().strip()
        
        # Check if it's a standard role
        if role in VALID_ROLES:
            session["data"]["role"] = role
            session["data"]["role_type"] = "standard"
            session["data"]["custom_role_id"] = None
            # Get appropriate departments for this role
            role_depts = _get_depts_for_role(role)
            session["data"]["_role_depts"] = role_depts  # cache for later steps
            session["stage"] = STAGE_COLLECT_DEPT
            return self._ask(
                sid, STAGE_COLLECT_DEPT,
                f"✅ Role set to **{ROLE_LABELS.get(role, role)}**.\n\n"
                f"🏥 Which **department** will they be working in?\n\n"
                f"{_fmt_depts(role_depts)}",
            )
        
        # Check if it's a custom role slug
        try:
            from app.services.supabase_client import get_supabase
            sb = get_supabase()
            
            # Try to find custom role by slug
            custom_role_result = sb.table("custom_roles").select("*").eq(
                "role_slug", role
            ).eq(
                "is_active", True
            ).execute()
            
            if custom_role_result.data and len(custom_role_result.data) > 0:
                custom_role = custom_role_result.data[0]
                session["data"]["role"] = custom_role["role_slug"]
                session["data"]["role_type"] = "custom"
                session["data"]["custom_role_id"] = custom_role["id"]
                session["data"]["custom_role_name"] = custom_role["role_name"]
                session["data"]["custom_role_category"] = custom_role["role_category"]
                
                # Extract primary department from access rules
                primary_dept = custom_role["access_rules"].get("departments", {}).get("primary", "general")
                session["data"]["department"] = primary_dept
                
                # Skip department collection, go straight to allowed departments
                session["stage"] = STAGE_COLLECT_ALLOW
                role_depts = _get_depts_for_role(role)
                session["data"]["_role_depts"] = role_depts
                return self._ask(
                    sid, STAGE_COLLECT_ALLOW,
                    f"✅ Custom role **'{custom_role['role_name']}'** selected.\n"
                    f"  🏥 Primary department: **{primary_dept}**\n"
                    f"  🏷️  Category: {custom_role['role_category']}\n\n"
                    f"🔓 Which departments should they have **read/write access** to?\n\n"
                    f"  • Type `same` to restrict to their own department only\n"
                    f"  • Type `all` to grant access to all departments\n"
                    f"  • Or enter a comma-separated list, e.g. `icu, er, pharmacy`",
                )
            
        except Exception as e:
            logger.warning(f"Error checking custom roles: {e}")
        
        # Invalid role - show available options
        try:
            from app.services.supabase_client import get_supabase
            sb = get_supabase()
            custom_roles = sb.table("custom_roles").select("role_slug, role_name, role_category").eq(
                "is_active", True
            ).execute()
            
            custom_role_list = [f"{r['role_slug']} ({r['role_name']} - {r['role_category']})" for r in custom_roles.data] if custom_roles.data else []
            
            options_msg = f"Standard roles: {', '.join(VALID_ROLES)}"
            if custom_role_list:
                options_msg += f"\n\nCustom roles: {', '.join(custom_role_list)}"
            
            return self._ask(sid, STAGE_COLLECT_ROLE,
                             f"⚠️ That role isn't recognised. Please choose from:\n\n{_fmt_roles()}")
        except Exception:
            return self._ask(sid, STAGE_COLLECT_ROLE,
                             f"⚠️ That role isn't recognised. Please choose from:\n\n{_fmt_roles()}")

    def _handle_dept(self, sid: str, session: dict, message: str) -> dict:
        dept = message.lower().strip()
        role_depts: list[str] = session["data"].get("_role_depts") or VALID_DEPTS
        if dept not in role_depts:
            return self._ask(sid, STAGE_COLLECT_DEPT,
                             f"⚠️ Please choose a valid department from the list below:\n\n"
                             f"{_fmt_depts(role_depts)}")
        session["data"]["department"] = dept
        session["stage"] = STAGE_COLLECT_ALLOW
        return self._ask(
            sid, STAGE_COLLECT_ALLOW,
            f"✅ Department set to **{dept.upper()}**.\n\n"
            f"🔓 Which departments should they have **read/write access** to?\n\n"
            f"  • Type `same` to restrict to their own department only\n"
            f"  • Type `all` to grant access to all departments\n"
            f"  • Or enter a comma-separated list, e.g. `icu, er, pharmacy`",
        )

    def _handle_allowed(self, sid: str, session: dict, message: str) -> dict:
        msg = message.lower().strip()
        if msg == "all":
            allowed = VALID_DEPTS[:]
        elif msg == "same":
            allowed = [session["data"]["department"]]
        else:
            allowed = [d.strip() for d in msg.split(",") if d.strip() in VALID_DEPTS]
        session["data"]["allowed_departments"] = allowed
        session["stage"] = STAGE_COLLECT_RESTRICT
        return self._ask(
            sid, STAGE_COLLECT_RESTRICT,
            f"✅ Access granted to: **{', '.join(allowed) if allowed else 'none'}**.\n\n"
            f"🚫 Are there any departments they should be **blocked from**?\n\n"
            f"  • Type `none` if there are no restrictions\n"
            f"  • Or enter a comma-separated list, e.g. `finance, hr`",
        )

    def _handle_restricted(self, sid: str, session: dict, message: str) -> dict:
        msg = message.lower().strip()
        if msg == "none":
            restricted = []
        else:
            restricted = [d.strip() for d in msg.split(",") if d.strip() in VALID_DEPTS]
        session["data"]["restricted_departments"] = restricted
        session["stage"] = STAGE_COLLECT_CUSTOM
        return self._ask(
            sid, STAGE_COLLECT_CUSTOM,
            f"✅ Restrictions noted.\n\n"
            f"📝 Any **custom AI instructions** for this person's assistant persona?\n"
            f"_(e.g. 'Do not discuss financial data', 'Always escalate critical cases to CMO')_\n\n"
            f"Type `none` to skip.",
        )

    def _handle_custom(self, sid: str, session: dict, message: str) -> dict:
        session["data"]["custom_instructions"] = "" if message.lower() == "none" else message
        session["stage"] = STAGE_CONFIRM
        d = session["data"]

        # Build summary with custom role info if applicable
        role_display = d.get("custom_role_name", d["role"])
        role_label   = ROLE_LABELS.get(role_display, role_display)
        role_type_display = " *(Custom Role)*" if d.get("role_type") == "custom" else ""
        allowed_str   = ', '.join(d['allowed_departments']) if d['allowed_departments'] else 'same as department'
        restricted_str = ', '.join(d['restricted_departments']) if d['restricted_departments'] else 'none'
        custom_str    = d['custom_instructions'] if d['custom_instructions'] else 'none'

        summary = (
            f"📋 **Almost done! Please review the details below:**\n\n"
            f"┌─────────────────────────────────────────┐\n"
            f"  👤  **Name**          {d['full_name']}\n"
            f"  🔑  **Login Email**   `{d['login_email']}`\n"
            f"  📧  **Contact Email** {d['contact_email']}\n"
            f"  👔  **Role**          {role_label}{role_type_display}\n"
            f"  🏥  **Department**    {d['department'].upper()}\n"
            f"  🔓  **Access**        {allowed_str}\n"
            f"  🚫  **Restricted**    {restricted_str}\n"
            f"  📝  **AI Note**       {custom_str}\n"
            f"└─────────────────────────────────────────┘\n\n"
            f"🔐 A **secure temporary password** will be auto-generated.\n"
            f"📬 Credentials will be emailed to **{d['contact_email']}**.\n"
            f"⚠️  The user **must change their password** on first login.\n\n"
            f"Type **`yes`** to create this account, or **`no`** to cancel."
        )
        
        # Add custom role access summary if applicable
        if d.get("role_type") == "custom" and d.get("custom_role_id"):
            try:
                from app.services.supabase_client import get_supabase
                sb = get_supabase()
                custom_role = sb.table("custom_roles").select("access_rules").eq(
                    "id", d["custom_role_id"]
                ).single().execute()
                
                if custom_role.data:
                    rules = custom_role.data["access_rules"]
                    summary += (
                        f"📋 Custom Role Access Summary:\n"
                        f"  • Patient Records: {rules.get('clinical_data', {}).get('view_patient_records', 'none')}\n"
                        f"  • Staff Info: {rules.get('hr_access', {}).get('view_staff', 'none')}\n"
                        f"  • Financial Data: {rules.get('finance_access', {}).get('view_financial', 'none')}\n"
                        f"  • Prescribing: {'Yes' if rules.get('pharmacy_access', {}).get('prescribe', False) else 'No'}\n"
                        f"  • Multi-Department: {'Yes' if rules.get('departments', {}).get('multi_department', False) else 'No'}\n\n"
                    )
            except Exception as e:
                logger.warning(f"Could not load custom role access summary: {e}")
        
        summary += (
            f"🏥 Login email:  {d['login_email']}\n"
            f"📧 Credentials sent to: {d['contact_email']}\n"
            f"🔐 A secure random password will be generated.\n"
            f"⚠️  The user must change their password on first login.\n\n"
            f"Type 'yes' to create, or 'no' to cancel."
        )
        return self._ask(sid, STAGE_CONFIRM, summary)

    def _handle_confirm(self, sid: str, session: dict, message: str) -> dict:
        if message.lower().strip() not in ("yes", "y", "confirm"):
            _HR_SESSIONS.pop(sid, None)
            return self._success(
                {"session_id": sid, "cancelled": True},
                "❌ **Staff creation cancelled.** No account was created. You can start over any time by saying 'Create Doctor' (or whichever role you need).",
            )

        data = session["data"]
        created_by = session["created_by"]

        try:
            result = self._create_staff_in_db(data, created_by)
            session["stage"] = STAGE_DONE
            
            # Format role display
            role_display = data.get("custom_role_name", data["role"])
            role_type_display = " (Custom Role)" if data.get("role_type") == "custom" else ""
            
            # Check if email was sent successfully
            email_status = "✅ Credentials sent via email" if result.get("email_sent") else "⚠️ Email failed - contact IT to manually send credentials"
            
            # Format a clear success message WITHOUT showing the password
            success_message = (
                f"✅ Staff member created successfully!\n\n"
                f"📋 Account Details:\n"
                f"  • Name:         {result['full_name']}\n"
                f"  • Login Email:  {result['login_email']} (used to log in)\n"
                f"  • Contact:      {result['contact_email']} (credentials sent here)\n"
                f"  • Role:         {role_display}{role_type_display}\n"
                f"  • Department:   {result['department']}\n"
                f"  • Employee ID:  {result['employee_id']}\n\n"
                f"📧 {email_status}\n\n"
                f"🔐 Security:\n"
                f"  • A secure random password has been generated\n"
                f"  • Credentials have been emailed to {result['contact_email']}\n"
                f"  • User must change password on first login\n\n"
                f"🤖 Their personalized AI agent is now active with the configured constraints."
            )
            
            return self._success(
                {
                    "session_id": sid,
                    "user_created": {
                        "id": result["id"],
                        "login_email": result["login_email"],
                        "contact_email": result["contact_email"],
                        "full_name": result["full_name"],
                        "role": result["role"],
                        "department": result["department"],
                        "employee_id": result["employee_id"],
                        "email_sent": result.get("email_sent", False),
                    },
                },
                success_message,
            )
        except Exception as e:
            logger.error(f"HR Agent failed to create user: {e}")
            return self._error(f"Failed to create staff member: {str(e)}")

    def _create_staff_in_db(self, data: dict, created_by: str) -> dict:
        """Write user + persona constraints to Supabase and send credentials via email."""
        from app.core.auth.jwt_handler import (
            hash_password, create_user_in_db, set_persona_constraints
        )
        from app.services.email_service import send_new_user_credentials

        # Login email: hospital-branded (e.g. rajathkumar@aiims.com)
        login_email = data["login_email"]
        # Contact email: personal address where credentials are delivered
        contact_email = data["contact_email"]
        emp_id = f"EMP-{uuid.uuid4().hex[:6].upper()}"

        # Generate secure random password
        temp_password = generate_secure_password(12)
        logger.info(f"Generated secure password for login email {login_email}")

        user_payload = {
            "email": login_email,          # This is the login email stored in users table
            "full_name": data["full_name"],
            "role": data["role"],
            "department": data["department"],
            "hashed_password": hash_password(temp_password),
            "employee_id": emp_id,
            "created_by": created_by,
            "is_active": True,
            "must_change_password": True,  # Force password change on first login
        }

        # Add custom role fields if applicable
        if data.get("role_type") == "custom" and data.get("custom_role_id"):
            user_payload["custom_role_id"] = data["custom_role_id"]
            user_payload["role_type"] = "custom"
        else:
            user_payload["role_type"] = "standard"

        new_user = create_user_in_db(user_payload)

        constraints = {
            "allowed_departments": data.get("allowed_departments", []),
            "restricted_departments": data.get("restricted_departments", []),
            "allowed_actions": [],
            "restricted_actions": [],
            "custom_instructions": data.get("custom_instructions", ""),
        }
        set_persona_constraints(new_user.id, constraints, created_by)

        # Send credentials to the personal contact email (NOT the hospital login email)
        email_sent = False
        try:
            email_sent = send_new_user_credentials(
                to_email=contact_email,          # personal inbox
                full_name=new_user.full_name,
                role=new_user.role.value,
                department=new_user.department.value,
                employee_id=new_user.employee_id,
                temporary_password=temp_password,
                login_email=login_email,         # pass the hospital login email to include in the email body
            )
            if email_sent:
                logger.info(f"Credentials emailed to {contact_email} (login: {login_email})")
            else:
                logger.warning(f"Failed to email credentials to {contact_email}")
        except Exception as e:
            logger.error(f"Error sending credentials email: {e}")

        return {
            "id": new_user.id,
            "login_email": login_email,
            "contact_email": contact_email,
            "full_name": new_user.full_name,
            "role": new_user.role.value,
            "department": new_user.department.value,
            "employee_id": new_user.employee_id,
            "custom_role_id": data.get("custom_role_id"),
            "role_type": data.get("role_type", "standard"),
            "email_sent": email_sent,
            # DO NOT include password in response for security
        }

    # ── Staff Management ──────────────────────────────────────────────────────

    def _list_staff(self, action: str = "", user_role: str = "", user_dept: str = "") -> dict:
        """
        List all active staff from Supabase with role-based filtering.
        
        Access rules:
        - Board: Full access (all fields including salaries)
        - CMO: All staff, no salaries
        - Dept Head: Own department only
        - Doctor: Names, schedules, qualifications in own department only
        - Nurse: Shift schedules in own department only
        - Admin: Schedules, no salaries
        """
        try:
            from app.services.supabase_client import get_supabase
            from app.core.auth.rbac import HospitalRole
            sb = get_supabase()
            
            # Determine which fields to select based on role
            if user_role == HospitalRole.BOARD.value:
                # Board: Full access including all fields
                select_fields = "id, email, full_name, role, department, employee_id, is_active, created_at"
            elif user_role == HospitalRole.CMO.value:
                # CMO: All staff but no salary info
                select_fields = "id, email, full_name, role, department, employee_id, is_active, created_at"
            elif user_role == HospitalRole.DEPT_HEAD.value:
                # Dept Head: Own department only
                select_fields = "id, email, full_name, role, department, employee_id, is_active, created_at"
            elif user_role == HospitalRole.DOCTOR.value:
                # Doctor: Names, schedules, qualifications only (no email, no employee_id)
                select_fields = "id, full_name, role, department, created_at"
            elif user_role == HospitalRole.NURSE.value:
                # Nurse: Shift schedules in own department
                select_fields = "id, full_name, role, department"
            elif user_role == HospitalRole.ADMIN.value:
                # Admin: Schedules, no salaries
                select_fields = "id, full_name, role, department, employee_id, created_at"
            else:
                # Default: minimal info
                select_fields = "id, full_name, role, department"
            
            # Base query with role-based field selection
            query = sb.table("users").select(select_fields)
            
            # Apply department filtering based on role
            if user_role in [HospitalRole.DEPT_HEAD.value, HospitalRole.DOCTOR.value, HospitalRole.NURSE.value]:
                # Restrict to own department only
                if user_dept:
                    query = query.eq("department", user_dept)
            
            # Check for role-specific filtering in the action
            action_lower = action.lower()
            found_role = None
            
            # Check for each role in the action string
            for role in HospitalRole:
                role_val = role.value.lower()
                # Match "dept_head" or "dept head" or "doctor" etc.
                if role_val in action_lower or role_val.replace("_", " ") in action_lower:
                    found_role = role.value
                    break
            
            # Fallback for "head" -> "dept_head"
            if not found_role and "head" in action_lower:
                found_role = "dept_head"

            if found_role:
                query = query.eq("role", found_role)
                
            res = query.execute()
            count = len(res.data)
            
            # Generate a dynamic message
            if found_role:
                # Basic pluralization
                role_name = found_role.replace("_", " ")
                msg = f"Found {count} {role_name}{'s' if count != 1 else ''} on staff."
            elif any(kw in action_lower for kw in ["count", "how many"]):
                msg = f"Found {count} staff members matching your query."
            else:
                msg = "Staff roster retrieved."
            
            # Add access level info for transparency
            access_note = ""
            if user_role == HospitalRole.DOCTOR.value:
                access_note = " (Showing names, roles, and departments only - contact HR for detailed information)"
            elif user_role == HospitalRole.NURSE.value:
                access_note = " (Showing basic staff information for your department)"
                
            return self._success(
                {
                    "staff": res.data,
                    "count": count,
                    "filtered_by_role": found_role,
                    "filtered_by_department": user_dept if user_role in [HospitalRole.DEPT_HEAD.value, HospitalRole.DOCTOR.value, HospitalRole.NURSE.value] else None,
                    "access_level": user_role
                },
                msg + access_note,
            )
        except Exception as e:
            return self._error(f"Failed to list staff: {e}")

    def _deactivate_staff(self, context: dict) -> dict:
        """Deactivate a staff member by email or ID."""
        target = context.get("email") or context.get("user_id")
        if not target:
            return self._error("Provide 'email' or 'user_id' in context to deactivate.")
        try:
            from app.services.supabase_client import get_supabase
            sb = get_supabase()
            field = "email" if "@" in str(target) else "id"
            sb.table("users").update({"is_active": False}).eq(field, target).execute()
            return self._success({"deactivated": target}, f"Staff member {target} deactivated.")
        except Exception as e:
            return self._error(f"Failed to deactivate: {e}")

    def _get_icu_status_stub(self) -> dict:
        return self._success(
            {"sessions_active": len(_HR_SESSIONS)},
            "HR Agent operational",
        )

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _ask(self, session_id: str, stage: str, question: str) -> dict:
        """Return a question prompt to continue the conversation."""
        self._tasks_handled += 1
        return {
            "status": "conversation",
            "department": self.department,
            "session_id": session_id,
            "stage": stage,
            "message": question,
            "result": {},
            "alerts": [],
        }


# Singleton
hr_agent = HRAgent()
