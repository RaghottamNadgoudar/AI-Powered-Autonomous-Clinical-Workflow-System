"""
HR Agent — Institutional Governance & Staff Onboarding.

Only the HospitalBoard or CMO can create staff. This agent drives a
multi-turn conversation to collect:
  - Full name, personal email (Gmail), role, department
  - Allowed and restricted departments/actions
  - Custom persona instructions

Security model:
  - A cryptographically random password is generated (never shown in chat)
  - Credentials are emailed to the staff member's personal Gmail
  - The chat only confirms "Credentials sent to <email>" — never the password
  - If email service is not configured, a warning is shown and the admin
    must manually communicate credentials out-of-band

Conversation state is tracked per session_id in memory.
"""

import uuid
import re
import logging
from typing import Optional

from app.agents.base_agent import BaseAgent
from app.core.auth.rbac import HospitalRole, Department

logger = logging.getLogger(__name__)

# In-memory conversation sessions: session_id → ConversationState
_HR_SESSIONS: dict[str, dict] = {}

# Conversation stages
STAGE_COLLECT_NAME       = "collect_name"
STAGE_COLLECT_EMAIL      = "collect_email"       # NEW — personal Gmail for credential delivery
STAGE_COLLECT_ROLE       = "collect_role"
STAGE_COLLECT_DEPT       = "collect_dept"
STAGE_COLLECT_ALLOW      = "collect_allowed"
STAGE_COLLECT_RESTRICT   = "collect_restricted"
STAGE_COLLECT_CUSTOM     = "collect_custom"
STAGE_CONFIRM            = "confirm"
STAGE_DONE               = "done"

VALID_ROLES = [r.value for r in HospitalRole]
VALID_DEPTS = [d.value for d in Department]

# Basic email validation pattern
_EMAIL_RE = re.compile(r"^[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}$")


class HRAgent(BaseAgent):
    """
    HR Departmental Agent — conversational staff creation.

    The Board or CMO initiates a conversation. The agent asks questions
    one at a time, validates answers, and only creates the user once
    the Board explicitly confirms. Passwords are never shown in chat.
    """

    def __init__(self):
        super().__init__(department="hr", name="HR Governance Agent")

    def handle(self, task: dict) -> dict:
        action = task.get("action", "").lower()
        context = task.get("context", {})
        user_role = task.get("user_role", "")
        user_dept = task.get("user_department", "")
        user_id = task.get("user_id", "unknown")

        staff_creation_keywords = [
            "add_staff", "create_staff", "onboard", "hire", "create agent",
            "create doctor", "create nurse", "add doctor", "add nurse",
            "hire doctor", "hire nurse", "new staff", "new doctor", "new nurse",
        ]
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
            return self._get_hr_status()

        else:
            return self._success(
                {"hint": "Available actions: add_staff, list_staff, deactivate_staff"},
                "HR Agent ready. Board/CMO only: add_staff to onboard new personnel.",
            )

    # ── Conversational Staff Creation ─────────────────────────────────────────

    def _start_or_continue_conversation(self, context: dict, user_id: str) -> dict:
        session_id = context.get("session_id") or str(uuid.uuid4())
        message = context.get("message", "").strip()

        if session_id not in _HR_SESSIONS:
            _HR_SESSIONS[session_id] = {
                "stage": STAGE_COLLECT_NAME,
                "data": {},
                "created_by": user_id,
            }
            return self._ask(
                session_id, STAGE_COLLECT_NAME,
                "What is the full name of the new staff member?",
            )

        session = _HR_SESSIONS[session_id]
        stage = session["stage"]

        handlers = {
            STAGE_COLLECT_NAME:     self._handle_name,
            STAGE_COLLECT_EMAIL:    self._handle_email,
            STAGE_COLLECT_ROLE:     self._handle_role,
            STAGE_COLLECT_DEPT:     self._handle_dept,
            STAGE_COLLECT_ALLOW:    self._handle_allowed,
            STAGE_COLLECT_RESTRICT: self._handle_restricted,
            STAGE_COLLECT_CUSTOM:   self._handle_custom,
            STAGE_CONFIRM:          self._handle_confirm,
        }

        if stage == STAGE_DONE:
            return self._success({"session_id": session_id}, "This onboarding session is already complete.")

        handler = handlers.get(stage)
        if handler:
            return handler(session_id, session, message)
        return self._error("Unknown conversation stage.")

    def _handle_name(self, sid: str, session: dict, message: str) -> dict:
        if len(message) < 2:
            return self._ask(sid, STAGE_COLLECT_NAME,
                             "Please provide a valid full name (at least 2 characters).")
        session["data"]["full_name"] = message
        session["stage"] = STAGE_COLLECT_EMAIL
        return self._ask(
            sid, STAGE_COLLECT_EMAIL,
            f"Got it — {message}.\n\n"
            f"What is their personal email address? (Gmail or any email)\n"
            f"Their login credentials will be sent there securely.",
        )

    def _handle_email(self, sid: str, session: dict, message: str) -> dict:
        email = message.strip().lower()
        if not _EMAIL_RE.match(email):
            return self._ask(sid, STAGE_COLLECT_EMAIL,
                             "That doesn't look like a valid email address. Please try again.\n"
                             "Example: john.smith@gmail.com")
        session["data"]["personal_email"] = email
        session["stage"] = STAGE_COLLECT_ROLE
        return self._ask(
            sid, STAGE_COLLECT_ROLE,
            f"Email noted. What role should they have?\n"
            f"Standard roles: {', '.join(VALID_ROLES)}",
        )

    def _handle_role(self, sid: str, session: dict, message: str) -> dict:
        role = message.lower().strip()

        if role in VALID_ROLES:
            session["data"]["role"] = role
            session["data"]["role_type"] = "standard"
            session["data"]["custom_role_id"] = None
            session["stage"] = STAGE_COLLECT_DEPT
            return self._ask(
                sid, STAGE_COLLECT_DEPT,
                f"Role set to '{role}'. Which department should they belong to?\n"
                f"Options: {', '.join(VALID_DEPTS)}",
            )

        # Check custom role
        try:
            from app.services.supabase_client import get_supabase
            sb = get_supabase()
            result = sb.table("custom_roles").select("*").eq("role_slug", role).eq("is_active", True).execute()
            if result.data:
                cr = result.data[0]
                session["data"].update({
                    "role": cr["role_slug"],
                    "role_type": "custom",
                    "custom_role_id": cr["id"],
                    "custom_role_name": cr["role_name"],
                    "custom_role_category": cr["role_category"],
                    "department": cr["access_rules"].get("departments", {}).get("primary", "general"),
                })
                session["stage"] = STAGE_COLLECT_ALLOW
                return self._ask(
                    sid, STAGE_COLLECT_ALLOW,
                    f"Custom role '{cr['role_name']}' selected.\n"
                    f"Primary department: {session['data']['department']}\n\n"
                    f"Which departments should they have ACCESS to?\n"
                    f"Enter comma-separated list, 'same' for own department only, or 'all'.",
                )
        except Exception as e:
            logger.warning(f"Custom role lookup failed: {e}")

        # Show available options
        try:
            from app.services.supabase_client import get_supabase
            sb = get_supabase()
            custom = sb.table("custom_roles").select("role_slug, role_name").eq("is_active", True).execute()
            custom_list = [f"{r['role_slug']} ({r['role_name']})" for r in (custom.data or [])]
            extra = f"\n\nCustom roles: {', '.join(custom_list)}" if custom_list else ""
            return self._ask(sid, STAGE_COLLECT_ROLE,
                             f"Invalid role. Standard roles: {', '.join(VALID_ROLES)}{extra}")
        except Exception:
            return self._ask(sid, STAGE_COLLECT_ROLE,
                             f"Invalid role. Choose from: {', '.join(VALID_ROLES)}")

    def _handle_dept(self, sid: str, session: dict, message: str) -> dict:
        dept = message.lower().strip()
        if dept not in VALID_DEPTS:
            return self._ask(sid, STAGE_COLLECT_DEPT,
                             f"Invalid department. Choose from: {', '.join(VALID_DEPTS)}")
        session["data"]["department"] = dept
        session["stage"] = STAGE_COLLECT_ALLOW
        return self._ask(
            sid, STAGE_COLLECT_ALLOW,
            f"Department set to '{dept}'. Which departments should they have ACCESS to?\n"
            f"Enter comma-separated list, 'same' for own department only, or 'all'.",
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
            "Which departments should be RESTRICTED (forbidden) for this person?\n"
            "Enter comma-separated list, or 'none' for no restrictions.",
        )

    def _handle_restricted(self, sid: str, session: dict, message: str) -> dict:
        msg = message.lower().strip()
        restricted = [] if msg == "none" else [d.strip() for d in msg.split(",") if d.strip() in VALID_DEPTS]
        session["data"]["restricted_departments"] = restricted
        session["stage"] = STAGE_COLLECT_CUSTOM
        return self._ask(
            sid, STAGE_COLLECT_CUSTOM,
            "Any custom instructions for this person's AI persona? "
            "(e.g. 'Do not discuss financial data') — or type 'none'.",
        )

    def _handle_custom(self, sid: str, session: dict, message: str) -> dict:
        session["data"]["custom_instructions"] = "" if message.lower() == "none" else message
        session["stage"] = STAGE_CONFIRM
        d = session["data"]

        role_display = d.get("custom_role_name", d["role"])
        role_type_tag = " (Custom Role)" if d.get("role_type") == "custom" else ""

        summary = (
            f"Please confirm the following:\n"
            f"  Name:        {d['full_name']}\n"
            f"  Email:       {d['personal_email']}\n"
            f"  Role:        {role_display}{role_type_tag}\n"
            f"  Department:  {d['department']}\n"
            f"  Allowed:     {', '.join(d['allowed_departments']) or 'none'}\n"
            f"  Restricted:  {', '.join(d['restricted_departments']) or 'none'}\n"
            f"  Custom note: {d['custom_instructions'] or 'none'}\n\n"
            f"🔐 A secure random password will be generated and emailed to {d['personal_email']}.\n"
            f"   The password will NOT be shown here.\n\n"
            f"Type 'yes' to create, or 'no' to cancel."
        )
        return self._ask(sid, STAGE_CONFIRM, summary)

    def _handle_confirm(self, sid: str, session: dict, message: str) -> dict:
        if message.lower().strip() not in ("yes", "y", "confirm"):
            del _HR_SESSIONS[sid]
            return self._success({"session_id": sid, "cancelled": True}, "Staff creation cancelled.")

        data = session["data"]
        created_by = session["created_by"]

        try:
            result = self._create_staff_in_db(data, created_by)
            session["stage"] = STAGE_DONE

            role_display = data.get("custom_role_name", data["role"])
            role_tag = " (Custom Role)" if data.get("role_type") == "custom" else ""

            if result["email_sent"]:
                delivery_msg = f"✅ Credentials emailed to {data['personal_email']}."
            else:
                delivery_msg = (
                    f"⚠️  Email delivery failed (check GMAIL_ADDRESS / GMAIL_APP_PASSWORD in .env).\n"
                    f"   Please communicate credentials to the staff member out-of-band."
                )

            success_message = (
                f"✅ Staff member created successfully!\n\n"
                f"📋 Account Details:\n"
                f"  • Name:        {result['full_name']}\n"
                f"  • System Email:{result['system_email']}\n"
                f"  • Role:        {role_display}{role_tag}\n"
                f"  • Department:  {result['department']}\n"
                f"  • Employee ID: {result['employee_id']}\n\n"
                f"{delivery_msg}\n"
                f"🤖 Their personalized AI agent is now active."
            )

            return self._success(
                {"session_id": sid, "user_created": {
                    "id": result["id"],
                    "system_email": result["system_email"],
                    "full_name": result["full_name"],
                    "role": result["role"],
                    "department": result["department"],
                    "employee_id": result["employee_id"],
                    "email_sent": result["email_sent"],
                    # NOTE: password is intentionally NOT included in the response
                }},
                success_message,
            )
        except Exception as e:
            logger.error(f"HR Agent failed to create user: {e}")
            return self._error(f"Failed to create staff member: {str(e)}")

    def _create_staff_in_db(self, data: dict, created_by: str) -> dict:
        """Write user + persona constraints to Supabase. Returns result WITHOUT password."""
        from app.core.auth.jwt_handler import hash_password, create_user_in_db, set_persona_constraints
        from app.services.email_service import generate_secure_password, send_credentials_email

        # Generate system email from name
        name_slug = data["full_name"].lower().replace(" ", ".").replace("dr.", "dr")
        system_email = f"{name_slug}@hospital.com"
        emp_id = f"EMP-{uuid.uuid4().hex[:6].upper()}"

        # Generate secure random password — never stored in plaintext
        temp_password = generate_secure_password(length=12)

        user_payload = {
            "email": system_email,
            "full_name": data["full_name"],
            "role": data["role"],
            "department": data["department"],
            "hashed_password": hash_password(temp_password),
            "employee_id": emp_id,
            "created_by": created_by,
            "is_active": True,
            "role_type": data.get("role_type", "standard"),
        }
        if data.get("role_type") == "custom" and data.get("custom_role_id"):
            user_payload["custom_role_id"] = data["custom_role_id"]

        new_user = create_user_in_db(user_payload)

        constraints = {
            "allowed_departments": data.get("allowed_departments", []),
            "restricted_departments": data.get("restricted_departments", []),
            "allowed_actions": [],
            "restricted_actions": [],
            "custom_instructions": data.get("custom_instructions", ""),
        }
        set_persona_constraints(new_user.id, constraints, created_by)

        # Send credentials email — password is used here then discarded
        email_sent = send_credentials_email(
            recipient_email=data["personal_email"],
            full_name=data["full_name"],
            login_email=system_email,
            temp_password=temp_password,
            role=data["role"],
            department=data["department"],
        )

        # temp_password goes out of scope here — never returned or logged
        return {
            "id": new_user.id,
            "system_email": system_email,
            "full_name": new_user.full_name,
            "role": new_user.role.value,
            "department": new_user.department.value,
            "employee_id": new_user.employee_id,
            "email_sent": email_sent,
            "role_type": data.get("role_type", "standard"),
            "custom_role_id": data.get("custom_role_id"),
            # password intentionally omitted
        }

    # ── Staff Management ──────────────────────────────────────────────────────

    def _list_staff(self, action: str = "", user_role: str = "", user_dept: str = "") -> dict:
        """List staff with role-based field filtering."""
        try:
            from app.services.supabase_client import get_supabase
            sb = get_supabase()

            field_map = {
                HospitalRole.BOARD.value:     "id, email, full_name, role, department, employee_id, is_active, created_at",
                HospitalRole.CMO.value:       "id, email, full_name, role, department, employee_id, is_active, created_at",
                HospitalRole.DEPT_HEAD.value: "id, email, full_name, role, department, employee_id, is_active, created_at",
                HospitalRole.DOCTOR.value:    "id, full_name, role, department, created_at",
                HospitalRole.NURSE.value:     "id, full_name, role, department",
                HospitalRole.ADMIN.value:     "id, full_name, role, department, employee_id, created_at",
            }
            select_fields = field_map.get(user_role, "id, full_name, role, department")

            query = sb.table("users").select(select_fields)

            if user_role in [HospitalRole.DEPT_HEAD.value, HospitalRole.DOCTOR.value, HospitalRole.NURSE.value]:
                if user_dept:
                    query = query.eq("department", user_dept)

            action_lower = action.lower()
            found_role = None
            for role in HospitalRole:
                rv = role.value.lower()
                if rv in action_lower or rv.replace("_", " ") in action_lower:
                    found_role = role.value
                    break
            if not found_role and "head" in action_lower:
                found_role = "dept_head"
            if found_role:
                query = query.eq("role", found_role)

            res = query.execute()
            count = len(res.data)

            role_name = found_role.replace("_", " ") if found_role else "staff"
            msg = f"Found {count} {role_name}{'s' if count != 1 else ''}."

            access_note = ""
            if user_role == HospitalRole.DOCTOR.value:
                access_note = " (Names, roles, departments only)"
            elif user_role == HospitalRole.NURSE.value:
                access_note = " (Basic info for your department)"

            return self._success(
                {"staff": res.data, "count": count,
                 "filtered_by_role": found_role,
                 "filtered_by_department": user_dept if user_role in [
                     HospitalRole.DEPT_HEAD.value, HospitalRole.DOCTOR.value, HospitalRole.NURSE.value
                 ] else None},
                msg + access_note,
            )
        except Exception as e:
            return self._error(f"Failed to list staff: {e}")

    def _deactivate_staff(self, context: dict) -> dict:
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

    def _get_hr_status(self) -> dict:
        return self._success(
            {"sessions_active": len(_HR_SESSIONS)},
            "HR Agent operational",
        )

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _ask(self, session_id: str, stage: str, question: str) -> dict:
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
