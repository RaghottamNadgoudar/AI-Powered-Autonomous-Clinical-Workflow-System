"""
Config Agent — Hospital First-Run Setup Orchestrator.

Drives the 4-phase bootstrapping flow:
  Phase 0 (bootstrap)  : Auto-creates Board user + registers HR Agent.
                          Runs once on first startup, no user input needed.
  Phase 1 (dept_setup) : Board chats to define which departments exist.
                          Uses DeepSeek-R1 to extract dept names from NL.
  Phase 2 (data_import): Board uploads CSVs per department.
                          DBAgent/CsvImporter creates tables in Supabase.
  Phase 3 (role_setup) : Board hands off to HRAgent to create staff roles.
                          Phase ends when Board says "done".

State is persisted in system_config table (not in-memory) so restarts
don't lose progress through setup.

CONFIG_API_KEY is used instead of HIGH_REASONING_API_KEY to keep
setup costs isolated from production API budgets.
"""

import json
import uuid
import logging
import re
from typing import Optional

from app.agents.base_agent import BaseAgent
from app.core.auth.rbac import HospitalRole

logger = logging.getLogger(__name__)

# Known (built-in) departments from the standard clinical set
KNOWN_DEPARTMENTS = {
    "icu": "ICU",
    "er": "Emergency Room",
    "surgery": "Surgery",
    "pharmacy": "Pharmacy",
    "radiology": "Radiology",
    "lab": "Laboratory",
    "hr": "Human Resources",
    "finance": "Finance",
    "compliance": "Compliance",
    "admin": "Administration",
}

# Alias map for natural-language variations
DEPT_ALIASES = {
    "emergency": "er",
    "emergency room": "er",
    "intensive care": "icu",
    "intensive care unit": "icu",
    "operating room": "surgery",
    "operating theater": "surgery",
    "or": "surgery",
    "laboratory": "lab",
    "labs": "lab",
    "human resources": "hr",
    "administration": "admin",
    "accounts": "finance",
    "billing": "finance",
    "x-ray": "radiology",
    "imaging": "radiology",
}


class ConfigAgent(BaseAgent):
    """
    Hospital bootstrapper agent — conversational first-run setup.

    Only active when system_config.is_configured == False.
    Board-only access enforced on all phase transitions.
    """

    def __init__(self):
        super().__init__(department="config", name="Hospital Configuration Agent")

    def handle(self, task: dict) -> dict:
        action = task.get("action", "").lower().strip()
        context = task.get("context", {})
        user_role = task.get("user_role", "")
        user_id = task.get("user_id", "unknown")

        # Allow bootstrap to be called without auth (startup only)
        if action == "bootstrap":
            return self.bootstrap()

        # All other actions require Board role
        if user_role != HospitalRole.BOARD.value:
            return self._error(
                "Configuration is restricted to the Hospital Board.",
                {"required_role": "board", "your_role": user_role},
            )

        if action == "get_status":
            return self._get_status()

        elif action == "setup_departments":
            message = context.get("message", "")
            return self._handle_dept_setup(message, user_id)

        elif action == "finalize_departments":
            return self._finalize_departments()

        elif action == "finalize_setup":
            return self._finalize_setup(user_id)

        elif action == "list_departments":
            return self._list_registered_departments()

        elif any(kw in action for kw in ["create_role", "custom_role", "new_role", "create custom", "add role"]):
            return self.handle_create_custom_role(context, user_id)

        else:
            phase = self._get_current_phase()
            return self._success(
                {"phase": phase, "hint": "Actions: get_status, setup_departments, finalize_departments, finalize_setup, create_custom_role"},
                f"Config Agent active. Current phase: {phase}",
            )

    # ── Phase 0: Auto-Bootstrap ────────────────────────────────────────────────

    def bootstrap(self) -> dict:
        """
        Phase 0 — runs automatically on first startup.
        Creates Board user, registers HR Agent, seeds config row.
        No LLM call needed here — pure DB operations.
        """
        try:
            from app.services.supabase_client import get_supabase
            from app.core.auth.jwt_handler import hash_password

            sb = get_supabase()

            # Check if already bootstrapped
            cfg = sb.table("system_config").select("*").execute()
            if cfg.data and cfg.data[0].get("phase") != "bootstrap":
                return self._success(
                    {"phase": cfg.data[0]["phase"]},
                    f"Already past bootstrap phase. Current: {cfg.data[0]['phase']}",
                )

            # Create Board user if not exists
            board_email = "board@hospital.com"
            board_password = "Board@1234"  # Matches seed store for consistency
            existing = sb.table("users").select("id").eq("email", board_email).execute()

            if not existing.data:
                board_user = {
                    "id": str(uuid.uuid4()),
                    "email": board_email,
                    "full_name": "Hospital Board Director",
                    "role": "board",
                    "department": "general",
                    "hashed_password": hash_password(board_password),
                    "employee_id": "EMP-BOARD-001",
                    "created_by": "system",
                    "is_active": True,
                }
                sb.table("users").insert(board_user).execute()
                logger.info("Board user created: board@hospital.com")
            else:
                # Update password to known setup credential (handles pre-seeded users)
                sb.table("users").update({
                    "hashed_password": hash_password(board_password),
                    "full_name": "Hospital Board Director",
                    "role": "board",
                    "department": "general",
                    "is_active": True,
                }).eq("email", board_email).execute()
                logger.info("Board user password reset to setup credential")

            # Advance phase to dept_setup
            sb.table("system_config").update({
                "phase": "dept_setup",
                "board_email": board_email,
                "updated_at": "NOW()",
            }).eq("phase", "bootstrap").execute()

            return self._success(
                {
                    "phase": "dept_setup",
                    "board_email": board_email,
                    "board_password": board_password,
                    "message": (
                        "Bootstrap complete. Board account created.\n"
                        "Next: Board logs in and defines hospital departments."
                    ),
                },
                "System bootstrapped successfully.",
            )

        except Exception as e:
            logger.error(f"Bootstrap failed: {e}")
            return self._error(f"Bootstrap failed: {e}")

    # ── Phase 1: Department Setup ──────────────────────────────────────────────

    def _handle_dept_setup(self, message: str, user_id: str) -> dict:
        """
        Parse Board's natural language message to extract department names.
        Uses DeepSeek-R1 via CONFIG_API_KEY for structured extraction.
        Registers extracted departments in the `departments` table.
        """
        phase = self._get_current_phase()
        if phase not in ("dept_setup", "data_import"):
            return self._error(
                f"Cannot add departments in phase '{phase}'. Departments are locked after data import."
            )

        if not message:
            return self._ask_for_departments()

        # Extract departments using LLM
        known, custom = self._extract_departments_llm(message)

        if not known and not custom:
            return self._success(
                {"hint": "Try: 'We have ICU, Pharmacy, Emergency, and a Dialysis unit'"},
                "I couldn't identify any departments. Please list the departments your hospital has.",
            )

        # Register all in DB
        registered = []
        try:
            from app.services.supabase_client import get_supabase
            sb = get_supabase()

            for slug in known:
                display = KNOWN_DEPARTMENTS[slug]
                existing = sb.table("departments").select("slug").eq("slug", slug).execute()
                if not existing.data:
                    sb.table("departments").insert({
                        "slug": slug,
                        "display_name": display,
                        "agent_type": "builtin",
                        "created_by": user_id,
                    }).execute()
                registered.append({"slug": slug, "display_name": display, "agent_type": "builtin"})

            for dept_name in custom:
                slug = dept_name.lower().replace(" ", "_")[:30]
                display = dept_name.title()
                existing = sb.table("departments").select("slug").eq("slug", slug).execute()
                if not existing.data:
                    sb.table("departments").insert({
                        "slug": slug,
                        "display_name": display,
                        "agent_type": "dynamic",
                        "created_by": user_id,
                    }).execute()
                    # Spawn and register dynamic dept agent
                    self._spawn_dynamic_dept_agent(slug, display)
                registered.append({"slug": slug, "display_name": display, "agent_type": "dynamic"})

        except Exception as e:
            return self._error(f"Failed to register departments: {e}")

        names_str = ", ".join(f"{r['display_name']} ({'custom' if r['agent_type'] == 'dynamic' else 'standard'})" for r in registered)
        return self._success(
            {
                "registered": registered,
                "phase": "dept_setup",
                "next_action": "Upload CSV data for departments, or type 'done with departments' to proceed.",
            },
            f"Registered {len(registered)} department(s): {names_str}\n\n"
            f"You can add more departments or upload CSV data now.\n"
            f"When ready, say 'done with departments' to move to data import.",
        )

    def _finalize_departments(self) -> dict:
        """Advance from dept_setup to data_import phase."""
        try:
            from app.services.supabase_client import get_supabase
            sb = get_supabase()

            depts = sb.table("departments").select("slug, display_name").eq("is_active", True).execute()
            if not depts.data:
                return self._error("No departments registered yet. Please define at least one department.")

            # Advance phase
            sb.table("system_config").update({"phase": "data_import"}).neq("phase", "complete").execute()

            dept_list = [d["display_name"] for d in depts.data]
            return self._success(
                {
                    "phase": "data_import",
                    "departments": dept_list,
                    "next_action": "Upload CSV files for each department via the upload panel.",
                },
                f"Departments locked in: {', '.join(dept_list)}.\n\n"
                f"Now upload CSV data for each department. You can upload multiple CSVs per department.\n"
                f"When all data is uploaded, say 'done with data' to set up staff roles.",
            )
        except Exception as e:
            return self._error(f"Failed to finalize departments: {e}")

    # ── Phase 3: Finalize Setup ────────────────────────────────────────────────

    def _finalize_setup(self, user_id: str) -> dict:
        """
        Advance to 'complete' — marks the system as configured.
        Called after Board confirms all roles have been set up via HR Agent.
        """
        try:
            from app.services.supabase_client import get_supabase
            sb = get_supabase()

            phase = self._get_current_phase()
            if phase == "complete":
                return self._success({"phase": "complete"}, "System is already fully configured.")

            sb.table("system_config").update({
                "phase": "complete",
                "is_configured": True,
                "updated_at": "NOW()",
            }).neq("phase", "bootstrap").execute()

            return self._success(
                {"phase": "complete", "is_configured": True},
                "🎉 Hospital configuration complete!\n\n"
                "The system is now in operational mode. All staff can log in with their credentials.\n"
                "The Board can access the full dashboard and begin using all registered department agents.",
            )
        except Exception as e:
            return self._error(f"Failed to finalize setup: {e}")

    # ── Helpers ────────────────────────────────────────────────────────────────

    def _extract_departments_llm(self, message: str) -> tuple[list[str], list[str]]:
        """
        Use DeepSeek-R1 via CONFIG_API_KEY to extract department names from
        natural language. Returns (known_slugs, custom_names).

        Falls back to rule-based extraction if LLM call fails.
        """
        try:
            from app.config import settings
            import openai

            api_key = settings.config_api_key or settings.high_reasoning_api_key
            if not api_key:
                raise ValueError("No API key available for config agent")

            client = openai.OpenAI(
                api_key=api_key,
                base_url=settings.openrouter_base_url,
            )

            known_list = ", ".join(f'"{k}" ({v})' for k, v in KNOWN_DEPARTMENTS.items())
            system_prompt = (
                "You are a hospital IT configuration assistant. "
                "Extract department names from the user's message.\n"
                f"Known standard departments: {known_list}\n"
                "Map variations (e.g. 'emergency' → 'er', 'intensive care' → 'icu') to known slugs.\n"
                "Any department not in the known list is 'custom'.\n"
                "Respond ONLY with valid JSON: "
                '{"known": ["icu", "pharmacy"], "custom": ["dialysis unit", "oncology"]}'
            )

            resp = client.chat.completions.create(
                model=settings.config_model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": message},
                ],
                max_tokens=256,
                temperature=0.1,
            )

            content = resp.choices[0].message.content
            if not content:
                logger.warning("Config agent LLM returned None. Falling back to rule-based.")
                return self._extract_departments_rules(message)
            raw = content.strip()
            # Strip DeepSeek reasoning tags if present
            raw = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL).strip()
            # Extract JSON from response
            json_match = re.search(r"\{.*\}", raw, re.DOTALL)
            if json_match:
                parsed = json.loads(json_match.group())
                known_slugs = [s.lower() for s in parsed.get("known", []) if s.lower() in KNOWN_DEPARTMENTS]
                custom_names = [c for c in parsed.get("custom", []) if c]
                return known_slugs, custom_names

        except Exception as e:
            logger.warning(f"LLM extraction failed, falling back to rule-based: {e}")

        # Rule-based fallback
        return self._extract_departments_rules(message)

    def _extract_departments_rules(self, message: str) -> tuple[list[str], list[str]]:
        """Rule-based department extraction as LLM fallback."""
        msg_lower = message.lower()
        known_found = []
        remaining = msg_lower

        # Check aliases first
        for alias, slug in DEPT_ALIASES.items():
            if alias in msg_lower and slug not in known_found:
                known_found.append(slug)
                remaining = remaining.replace(alias, "")

        # Check direct slug matches
        for slug in KNOWN_DEPARTMENTS:
            if slug in msg_lower and slug not in known_found:
                known_found.append(slug)
                remaining = remaining.replace(slug, "")

        # Remaining unknown words that look like department names
        custom = []
        words = re.findall(r"\b[a-z][a-z\s]{2,20}\b", remaining)
        stop_words = {"have", "and", "the", "our", "hospital", "unit", "center", "wing", "also", "with", "for", "are", "we"}
        for w in words:
            w = w.strip()
            if len(w) > 3 and w not in stop_words and w not in KNOWN_DEPARTMENTS:
                custom.append(w)

        return known_found, custom

    def _spawn_dynamic_dept_agent(self, slug: str, display_name: str) -> None:
        """Spawn and register a DynamicDeptAgent for a custom department."""
        try:
            from app.agents.dynamic_dept_agent import DynamicDeptAgent
            from app.core.orchestrator.dispatcher import register_agent
            agent = DynamicDeptAgent(dept_slug=slug, dept_display_name=display_name, tables=[])
            register_agent(slug, agent)
            logger.info(f"DynamicDeptAgent spawned: {slug}")
        except Exception as e:
            logger.warning(f"Could not spawn dynamic dept agent for {slug}: {e}")

    def _get_current_phase(self) -> str:
        """Read the current setup phase from system_config."""
        try:
            from app.services.supabase_client import get_supabase
            sb = get_supabase()
            res = sb.table("system_config").select("phase").execute()
            if res.data:
                return res.data[0]["phase"]
        except Exception:
            pass
        return "bootstrap"

    def _get_status(self) -> dict:
        """Return current setup status including phase and registered depts."""
        try:
            from app.services.supabase_client import get_supabase
            sb = get_supabase()
            cfg = sb.table("system_config").select("*").execute()
            depts = sb.table("departments").select("slug, display_name, agent_type").eq("is_active", True).execute()
            dept_tables = sb.table("department_tables").select("department_slug, table_name").execute()

            return self._success(
                {
                    "config": cfg.data[0] if cfg.data else {},
                    "departments": depts.data or [],
                    "department_tables": dept_tables.data or [],
                    "phase_descriptions": {
                        "bootstrap": "Auto-init: creating Board user and core DB structure",
                        "dept_setup": "Board is defining hospital departments",
                        "data_import": "Board is uploading CSV data per department",
                        "role_setup": "Board is creating staff roles via HR Agent",
                        "complete": "System is fully configured and operational",
                    },
                },
                "Setup status retrieved.",
            )
        except Exception as e:
            return self._error(f"Failed to get status: {e}")

    def _list_registered_departments(self) -> dict:
        """List all departments currently registered in the system."""
        try:
            from app.services.supabase_client import get_supabase
            sb = get_supabase()
            res = sb.table("departments").select("*").eq("is_active", True).execute()
            return self._success(
                {"departments": res.data or [], "count": len(res.data or [])},
                f"Found {len(res.data or [])} registered department(s).",
            )
        except Exception as e:
            return self._error(f"Failed to list departments: {e}")

    def _ask_for_departments(self) -> dict:
        """Return the initial department-collection prompt."""
        return self._success(
            {
                "phase": "dept_setup",
                "known_departments": list(KNOWN_DEPARTMENTS.values()),
                "hint": "List all departments your hospital has. Custom departments are also supported.",
            },
            "Welcome to hospital setup! Please tell me which departments your hospital has.\n\n"
            "Standard departments available: " + ", ".join(KNOWN_DEPARTMENTS.values()) + "\n\n"
            "You can also add custom departments like 'Dialysis', 'Oncology', 'NICU', etc.\n\n"
            "Example: 'We have ICU, Pharmacy, Emergency Room, and a Dialysis unit'",
        )


    # ── Custom Role Creation (Phase 4) ─────────────────────────────────────────

    def handle_create_custom_role(self, context: dict, user_id: str) -> dict:
        """
        Drive the multi-turn conversation to create a custom role.
        context must contain: session_id, message (user's reply)
        """
        session_id = context.get("session_id") or str(uuid.uuid4())
        message = context.get("message", "").strip()

        # Import session storage
        from app.agents.hr_agent import _HR_SESSIONS
        
        # New session
        if session_id not in _HR_SESSIONS:
            _HR_SESSIONS[session_id] = {
                "stage": "collect_role_name",
                "data": {},
                "created_by": user_id,
                "type": "custom_role_creation",
            }
            return self._ask_custom_role(
                session_id,
                "collect_role_name",
                "Let's create a new custom role. What is the name of this role?\n"
                "(e.g., 'Physician Assistant', 'Medical Technician', 'Case Manager')",
            )

        session = _HR_SESSIONS[session_id]
        stage = session["stage"]

        # Route to the right stage handler
        if stage == "collect_role_name":
            return self._handle_role_name(session_id, session, message)
        elif stage == "collect_role_category":
            return self._handle_role_category(session_id, session, message)
        elif stage == "collect_role_description":
            return self._handle_role_description(session_id, session, message)
        elif stage == "collect_primary_dept":
            return self._handle_primary_dept(session_id, session, message)
        elif stage == "collect_multi_dept":
            return self._handle_multi_dept(session_id, session, message)
        elif stage == "collect_clinical_access":
            return self._handle_clinical_access(session_id, session, message)
        elif stage == "collect_hr_access":
            return self._handle_hr_access(session_id, session, message)
        elif stage == "collect_finance_access":
            return self._handle_finance_access(session_id, session, message)
        elif stage == "confirm_custom_role":
            return self._handle_confirm_custom_role(session_id, session, message)
        else:
            return self._error("Unknown conversation stage.")

    def _handle_role_name(self, sid: str, session: dict, message: str) -> dict:
        if len(message) < 2:
            return self._ask_custom_role(sid, "collect_role_name",
                                        "Please provide a valid role name (at least 2 characters).")
        session["data"]["role_name"] = message
        session["data"]["role_slug"] = message.lower().replace(" ", "_")
        session["stage"] = "collect_role_category"
        return self._ask_custom_role(
            sid, "collect_role_category",
            f"Role name set to '{message}'. Is this a clinical, administrative, or support role?\n"
            f"Options: clinical, administrative, support",
        )

    def _handle_role_category(self, sid: str, session: dict, message: str) -> dict:
        category = message.lower().strip()
        if category not in ["clinical", "administrative", "support"]:
            return self._ask_custom_role(sid, "collect_role_category",
                                        "Invalid category. Choose from: clinical, administrative, support")
        session["data"]["role_category"] = category
        session["stage"] = "collect_role_description"
        return self._ask_custom_role(
            sid, "collect_role_description",
            f"Category set to '{category}'. Describe the primary responsibilities of this role:",
        )

    def _handle_role_description(self, sid: str, session: dict, message: str) -> dict:
        session["data"]["description"] = message
        session["stage"] = "collect_primary_dept"
        return self._ask_custom_role(
            sid, "collect_primary_dept",
            "Which department does this role primarily belong to?\n"
            "Options: icu, er, surgery, pharmacy, radiology, lab, hr, finance, admin, general",
        )

    def _handle_primary_dept(self, sid: str, session: dict, message: str) -> dict:
        dept = message.lower().strip()
        valid_depts = ["icu", "er", "surgery", "pharmacy", "radiology", "lab", "hr", "finance", "admin", "general"]
        if dept not in valid_depts:
            return self._ask_custom_role(sid, "collect_primary_dept",
                                        f"Invalid department. Choose from: {', '.join(valid_depts)}")
        session["data"]["primary_department"] = dept
        session["stage"] = "collect_multi_dept"
        return self._ask_custom_role(
            sid, "collect_multi_dept",
            f"Primary department set to '{dept}'. Can this role work across multiple departments?\n"
            f"Type 'yes' or 'no'",
        )

    def _handle_multi_dept(self, sid: str, session: dict, message: str) -> dict:
        msg = message.lower().strip()
        if msg in ["yes", "y"]:
            session["data"]["multi_department"] = True
            return self._ask_custom_role(
                sid, "collect_multi_dept",
                "Which departments can they access? (comma-separated list or 'all')",
            )
        elif msg in ["no", "n"]:
            session["data"]["multi_department"] = False
            session["data"]["accessible_departments"] = [session["data"]["primary_department"]]
            session["stage"] = "collect_clinical_access"
            return self._ask_custom_role(
                sid, "collect_clinical_access",
                "Can this role view patient medical records?\n"
                "Options: none, own_department, all_departments, assigned_only",
            )
        else:
            # Assume it's a comma-separated list of departments
            depts = [d.strip() for d in msg.split(",")]
            if msg == "all":
                depts = ["icu", "er", "surgery", "pharmacy", "radiology", "lab", "hr", "finance", "admin"]
            session["data"]["accessible_departments"] = depts
            session["stage"] = "collect_clinical_access"
            return self._ask_custom_role(
                sid, "collect_clinical_access",
                "Can this role view patient medical records?\n"
                "Options: none, own_department, all_departments, assigned_only",
            )

    def _handle_clinical_access(self, sid: str, session: dict, message: str) -> dict:
        msg = message.lower().strip()
        valid_options = ["none", "own_department", "all_departments", "assigned_only"]
        if msg not in valid_options:
            return self._ask_custom_role(sid, "collect_clinical_access",
                                        f"Invalid option. Choose from: {', '.join(valid_options)}")
        
        session["data"]["view_patient_records"] = msg
        session["stage"] = "collect_hr_access"
        return self._ask_custom_role(
            sid, "collect_hr_access",
            "Can this role view staff information?\n"
            "Options: none, own_department, all_departments",
        )

    def _handle_hr_access(self, sid: str, session: dict, message: str) -> dict:
        msg = message.lower().strip()
        valid_options = ["none", "own_department", "all_departments"]
        if msg not in valid_options:
            return self._ask_custom_role(sid, "collect_hr_access",
                                        f"Invalid option. Choose from: {', '.join(valid_options)}")
        
        session["data"]["view_staff"] = msg
        session["stage"] = "collect_finance_access"
        return self._ask_custom_role(
            sid, "collect_finance_access",
            "Can this role view financial data?\n"
            "Options: none, own_department_budget, all_budgets, full_access",
        )

    def _handle_finance_access(self, sid: str, session: dict, message: str) -> dict:
        msg = message.lower().strip()
        valid_options = ["none", "own_department_budget", "all_budgets", "full_access"]
        if msg not in valid_options:
            return self._ask_custom_role(sid, "collect_finance_access",
                                        f"Invalid option. Choose from: {', '.join(valid_options)}")
        
        session["data"]["view_financial"] = msg
        session["stage"] = "confirm_custom_role"
        
        # Build access rules JSON
        d = session["data"]
        summary = (
            f"Please confirm the custom role:\n\n"
            f"  Role Name: {d['role_name']}\n"
            f"  Category: {d['role_category']}\n"
            f"  Description: {d['description']}\n"
            f"  Primary Department: {d['primary_department']}\n"
            f"  Multi-Department: {d.get('multi_department', False)}\n"
            f"  Accessible Departments: {', '.join(d.get('accessible_departments', []))}\n"
            f"  Patient Records Access: {d['view_patient_records']}\n"
            f"  Staff Info Access: {d['view_staff']}\n"
            f"  Financial Access: {d['view_financial']}\n\n"
            f"Type 'yes' to create this custom role, or 'no' to cancel."
        )
        return self._ask_custom_role(sid, "confirm_custom_role", summary)

    def _handle_confirm_custom_role(self, sid: str, session: dict, message: str) -> dict:
        if message.lower().strip() not in ("yes", "y", "confirm"):
            from app.agents.hr_agent import _HR_SESSIONS
            del _HR_SESSIONS[sid]
            return self._success(
                {"session_id": sid, "cancelled": True},
                "Custom role creation cancelled.",
            )

        data = session["data"]
        created_by = session["created_by"]

        try:
            result = self._create_custom_role_in_db(data, created_by)
            from app.agents.hr_agent import _HR_SESSIONS
            del _HR_SESSIONS[sid]
            
            return self._success(
                {
                    "session_id": sid,
                    "custom_role_created": result,
                },
                f"✅ Custom role '{result['role_name']}' created successfully!\n\n"
                f"This role is now available for assignment during staff onboarding.\n"
                f"Role slug: {result['role_slug']}",
            )
        except Exception as e:
            logger.error(f"Config Agent failed to create custom role: {e}")
            return self._error(f"Failed to create custom role: {str(e)}")

    def _create_custom_role_in_db(self, data: dict, created_by: str) -> dict:
        """Write custom role to Supabase custom_roles table."""
        from app.services.supabase_client import get_supabase
        
        sb = get_supabase()
        
        # Build access_rules JSONB
        access_rules = {
            "departments": {
                "primary": data["primary_department"],
                "multi_department": data.get("multi_department", False),
                "accessible": data.get("accessible_departments", [data["primary_department"]]),
            },
            "clinical_data": {
                "view_patient_records": data["view_patient_records"],
                "modify_treatment_plans": "no",
                "order_lab_tests": False,
                "order_radiology": False,
                "prescribe_medications": False,
                "prescribe_controlled": False,
                "admit_discharge": False,
            },
            "hr_access": {
                "view_staff": data["view_staff"],
                "staff_info_visible": ["names", "schedules", "qualifications"],
                "request_hires": False,
                "approve_hires": False,
                "modify_schedules": False,
            },
            "finance_access": {
                "view_financial": data["view_financial"],
                "visible_data": [],
                "approve_budgets": False,
                "authorize_payments": False,
            },
            "pharmacy_access": {
                "view_orders": "none",
                "prescribe": False,
                "prescribe_controlled": False,
                "administer": False,
                "view_inventory": False,
                "manage_inventory": False,
            },
            "lab_radiology_access": {
                "order_lab": False,
                "order_radiology": False,
                "view_results": "none",
                "enter_results": False,
                "manage_equipment": False,
            },
            "compliance_access": {
                "view_audit_logs": False,
                "view_incidents": "none",
                "create_incidents": False,
                "investigate": False,
            },
            "admin_access": {
                "system_config": False,
                "user_management": False,
                "view_reports": True,
                "equipment_inventory": False,
            },
            "special_permissions": {
                "emergency_override": False,
                "cross_dept_emergency": False,
                "delegate_tasks": False,
                "approve_timeoff": "none",
            },
            "data_sensitivity_max": 3,
            "audit_requirements": {
                "log_all_actions": False,
                "log_sensitive_only": True,
                "require_dual_auth": False,
                "periodic_review": True,
                "review_frequency": "quarterly",
            },
        }
        
        role_payload = {
            "role_name": data["role_name"],
            "role_slug": data["role_slug"],
            "role_category": data["role_category"],
            "description": data["description"],
            "is_active": True,
            "is_custom": True,
            "access_rules": access_rules,
            "created_by": created_by,
        }
        
        result = sb.table("custom_roles").insert(role_payload).execute()
        
        if not result.data:
            raise RuntimeError("Failed to create custom role in database")
        
        return {
            "id": result.data[0]["id"],
            "role_name": result.data[0]["role_name"],
            "role_slug": result.data[0]["role_slug"],
            "role_category": result.data[0]["role_category"],
            "description": result.data[0]["description"],
        }

    def _ask_custom_role(self, session_id: str, stage: str, question: str) -> dict:
        """Return a question prompt to continue the custom role creation conversation."""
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
config_agent = ConfigAgent()
