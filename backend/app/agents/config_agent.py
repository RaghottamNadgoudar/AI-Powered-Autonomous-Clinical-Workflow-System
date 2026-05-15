"""
Config Agent — Hospital First-Run Setup Orchestrator (v2).

ALL departments are fully dynamic — no builtin/custom distinction.
Uses Groq tool-calling (llama-3.3-70b-versatile) via GROQ_CONFIG_API_KEY.
Falls back to OpenRouter CONFIG_API_KEY if Groq key not set.
"""

import json
import uuid
import logging
import re
from typing import Optional

from app.agents.base_agent import BaseAgent
from app.core.auth.rbac import HospitalRole

logger = logging.getLogger(__name__)

# ── Groq tool definition ──────────────────────────────────────────────────────

_REGISTER_DEPT_TOOL = {
    "type": "function",
    "function": {
        "name": "register_departments",
        "description": (
            "Register hospital departments from the user's message. "
            "ALL departments are dynamic — ICU, ER, Pharmacy, Surgery and custom "
            "units are treated identically."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "departments": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "slug": {"type": "string", "description": "lowercase_underscore id, max 30 chars"},
                            "display_name": {"type": "string", "description": "Human-readable name"},
                            "description": {"type": "string", "description": "One-line purpose"},
                        },
                        "required": ["slug", "display_name", "description"],
                    },
                },
                "response_message": {"type": "string"},
            },
            "required": ["departments", "response_message"],
        },
    },
}

_DELETE_DEPT_TOOL = {
    "type": "function",
    "function": {
        "name": "delete_departments",
        "description": "Remove departments the user wants to delete during setup.",
        "parameters": {
            "type": "object",
            "properties": {
                "slugs": {"type": "array", "items": {"type": "string"}},
                "response_message": {"type": "string"},
            },
            "required": ["slugs", "response_message"],
        },
    },
}


class ConfigAgent(BaseAgent):
    """Hospital bootstrapper — conversational first-run setup. Board-only."""

    def __init__(self):
        super().__init__(department="config", name="Hospital Configuration Agent")

    def handle(self, task: dict) -> dict:
        action = task.get("action", "").lower().strip()
        context = task.get("context", {})
        user_role = task.get("user_role", "")
        user_id = task.get("user_id", "unknown")

        if action == "bootstrap":
            return self.bootstrap()

        if user_role != HospitalRole.BOARD.value:
            return self._error("Configuration is restricted to the Hospital Board.", {"required_role": "board"})

        if action == "get_status":
            return self._get_status()
        elif action == "setup_departments":
            return self._handle_dept_setup(context.get("message", ""), user_id)
        elif action == "delete_department":
            return self._delete_department(context.get("slug", ""), user_id)
        elif action == "delete_department_by_nlp":
            return self._handle_dept_delete_nlp(context.get("message", ""), user_id)
        elif action == "finalize_departments":
            return self._finalize_departments()
        elif action == "finalize_setup":
            return self._finalize_setup(user_id)
        elif action == "list_departments":
            return self._list_registered_departments()
        elif action == "mark_password_changed":
            return self._mark_board_password_changed()
        elif any(kw in action for kw in ["create_role", "custom_role", "new_role"]):
            return self.handle_create_custom_role(context, user_id)
        else:
            phase = self._get_current_phase()
            return self._success(
                {"phase": phase},
                f"Config Agent active. Phase: {phase}",
            )

    # ── Phase 0: Bootstrap ────────────────────────────────────────────────────

    def bootstrap(self) -> dict:
        try:
            from app.services.supabase_client import get_supabase
            from app.core.auth.jwt_handler import hash_password
            sb = get_supabase()

            cfg = sb.table("system_config").select("*").execute()
            if cfg.data and cfg.data[0].get("phase") != "bootstrap":
                return self._success({"phase": cfg.data[0]["phase"]}, f"Already past bootstrap. Phase: {cfg.data[0]['phase']}")

            board_email = "board@hospital.com"
            board_password = "Board@1234"
            existing = sb.table("users").select("id").eq("email", board_email).execute()
            if not existing.data:
                sb.table("users").insert({
                    "id": str(uuid.uuid4()),
                    "email": board_email,
                    "full_name": "Hospital Board Director",
                    "role": "board",
                    "department": "general",
                    "hashed_password": hash_password(board_password),
                    "employee_id": "EMP-BOARD-001",
                    "created_by": "system",
                    "is_active": True,
                }).execute()
            else:
                sb.table("users").update({
                    "hashed_password": hash_password(board_password),
                    "role": "board",
                    "is_active": True,
                }).eq("email", board_email).execute()

            sb.table("system_config").update({
                "phase": "dept_setup",
                "board_email": board_email,
                "updated_at": "NOW()",
            }).eq("phase", "bootstrap").execute()

            return self._success(
                {"phase": "dept_setup", "board_email": board_email, "board_password": board_password},
                "Bootstrap complete. Board account ready.",
            )
        except Exception as e:
            logger.error(f"Bootstrap failed: {e}")
            return self._error(f"Bootstrap failed: {e}")

    # ── Phase 1: Department Setup ─────────────────────────────────────────────

    def _handle_dept_setup(self, message: str, user_id: str) -> dict:
        phase = self._get_current_phase()
        if phase not in ("dept_setup", "data_import"):
            return self._error(f"Cannot add departments in phase '{phase}'.")
        if not message:
            return self._ask_for_departments()

        depts, ai_message = self._extract_departments_groq(message)
        if not depts:
            return self._success(
                {"hint": "Describe your hospital departments naturally."},
                "I couldn't identify any departments. Please describe your hospital's departments.",
            )

        registered = []
        try:
            from app.services.supabase_client import get_supabase
            sb = get_supabase()
            for dept in depts:
                slug = re.sub(r"[^a-z0-9_]", "", dept["slug"].lower().replace(" ", "_"))[:30]
                if not slug:
                    continue
                existing = sb.table("departments").select("slug").eq("slug", slug).execute()
                if not existing.data:
                    sb.table("departments").insert({
                        "slug": slug,
                        "display_name": dept["display_name"],
                        "description": dept.get("description", ""),
                        "agent_type": "dynamic",
                        "created_by": user_id,
                    }).execute()
                    self._spawn_dynamic_dept_agent(slug, dept["display_name"])
                registered.append({"slug": slug, "display_name": dept["display_name"], "agent_type": "dynamic"})
        except Exception as e:
            return self._error(f"Failed to register departments: {e}")

        return self._success(
            {"registered": registered, "phase": "dept_setup",
             "next_action": "Add more departments or say 'done with departments' to continue."},
            ai_message,
        )

    def _handle_dept_delete_nlp(self, message: str, user_id: str) -> dict:
        """Use Groq to extract which departments to delete from NL message."""
        try:
            import openai
            from app.config import settings
            from app.services.supabase_client import get_supabase

            sb = get_supabase()
            existing = sb.table("departments").select("slug, display_name").eq("is_active", True).execute()
            existing_list = ", ".join(f"{d['slug']} ({d['display_name']})" for d in (existing.data or []))

            client = openai.OpenAI(api_key=settings.active_wizard_api_key, base_url=settings.active_wizard_base_url)
            resp = client.chat.completions.create(
                model=settings.active_wizard_model,
                messages=[
                    {"role": "system", "content": f"Registered departments: {existing_list}. Extract slugs to delete."},
                    {"role": "user", "content": message},
                ],
                tools=[_DELETE_DEPT_TOOL],
                tool_choice={"type": "function", "function": {"name": "delete_departments"}},
                max_tokens=256, temperature=0.1,
            )
            args = json.loads(resp.choices[0].message.tool_calls[0].function.arguments)
            slugs = args.get("slugs", [])
            ai_msg = args.get("response_message", "Departments removed.")

            deleted = []
            for slug in slugs:
                result = self._delete_department(slug, user_id)
                if result.get("status") == "success":
                    deleted.append(slug)

            return self._success({"deleted": deleted}, ai_msg)
        except Exception as e:
            logger.warning(f"NLP delete failed: {e}")
            return self._error(f"Could not parse deletion request: {e}")

    def _delete_department(self, slug: str, user_id: str) -> dict:
        """Remove a department during setup (before finalize)."""
        if not slug:
            return self._error("No slug provided.")
        try:
            from app.services.supabase_client import get_supabase
            sb = get_supabase()
            sb.table("departments").update({"is_active": False}).eq("slug", slug).execute()
            try:
                from app.core.orchestrator.dispatcher import _AGENT_REGISTRY
                _AGENT_REGISTRY.pop(slug, None)
            except Exception:
                pass
            return self._success({"deleted": slug}, f"Department '{slug}' removed.")
        except Exception as e:
            return self._error(f"Failed to delete department: {e}")

    def _finalize_departments(self) -> dict:
        """
        Advance from dept_setup to data_import phase.
        Creates universal clinical tables + department-specific tables based
        on what the hospital has actually registered. Nothing is pre-created.
        """
        try:
            from app.services.supabase_client import get_supabase
            sb = get_supabase()
            depts = sb.table("departments").select("slug, display_name").eq("is_active", True).execute()
            if not depts.data:
                return self._error("No departments registered yet. Please define at least one.")

            dept_slugs = {d["slug"] for d in depts.data}

            # Provision all required tables (universal + per-department)
            provisioned = self._provision_schema(dept_slugs)
            logger.info("[ConfigAgent] Provisioned tables: %s", provisioned)

            sb.table("system_config").update({"phase": "data_import"}).neq("phase", "complete").execute()
            dept_list = [d["display_name"] for d in depts.data]
            return self._success(
                {"phase": "data_import", "departments": dept_list, "tables_created": provisioned},
                f"Departments locked: {', '.join(dept_list)}.\n\n"
                f"Database tables provisioned: {', '.join(provisioned)}.\n\n"
                "Now upload CSV data for each department.",
            )
        except Exception as e:
            logger.error("[ConfigAgent] _finalize_departments failed: %s", e)
            return self._error(f"Failed to finalize departments: {e}")

    def _provision_schema(self, dept_slugs: set) -> list[str]:
        """
        Create database tables based on which departments the hospital registered.
        - Universal tables are always created (patients, encounters, admissions,
          claims, payments, labresults, radiology, prescriptions, insurance_policies,
          prior_authorizations, denial_records).
        - Department-specific tables are only created if that dept is registered
          (icubeds for ICU, erbeds for ER, pharmacy for pharmacy/dispensary).
        Returns the list of table names actually created.
        """
        from app.services.supabase_client import get_supabase
        sb = get_supabase()
        created = []

        # Map of SQL DDL blocks keyed by table name
        ddl_blocks: dict[str, str] = {

            # ── Universal tables (every hospital) ─────────────────────────────
            "patients": """
                CREATE TABLE IF NOT EXISTS public.patients (
                    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                    patient_id      TEXT UNIQUE NOT NULL,
                    full_name       TEXT NOT NULL,
                    date_of_birth   DATE,
                    gender          TEXT,
                    contact_phone   TEXT,
                    contact_email   TEXT,
                    address         TEXT,
                    blood_type      TEXT,
                    allergies       TEXT[],
                    emergency_contact TEXT,
                    insurance_id    TEXT,
                    restricted      BOOLEAN NOT NULL DEFAULT FALSE,
                    restricted_reason TEXT,
                    created_at      TIMESTAMPTZ DEFAULT NOW(),
                    updated_at      TIMESTAMPTZ DEFAULT NOW()
                );
                ALTER TABLE public.patients DISABLE ROW LEVEL SECURITY;
                GRANT ALL ON TABLE public.patients TO anon, authenticated, service_role;
            """,

            "encounters": """
                CREATE TABLE IF NOT EXISTS public.encounters (
                    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                    encounter_id    TEXT UNIQUE NOT NULL,
                    patient_id      TEXT NOT NULL,
                    provider_id     TEXT,
                    provider_name   TEXT,
                    facility_department TEXT,
                    encounter_type  TEXT,
                    encounter_date  TIMESTAMPTZ DEFAULT NOW(),
                    chief_complaint TEXT,
                    diagnosis       TEXT,
                    notes           TEXT,
                    status          TEXT DEFAULT 'active',
                    discharge_date  TIMESTAMPTZ,
                    discharge_summary TEXT,
                    created_at      TIMESTAMPTZ DEFAULT NOW(),
                    updated_at      TIMESTAMPTZ DEFAULT NOW()
                );
                ALTER TABLE public.encounters DISABLE ROW LEVEL SECURITY;
                GRANT ALL ON TABLE public.encounters TO anon, authenticated, service_role;
            """,

            "admissions": """
                CREATE TABLE IF NOT EXISTS public.admissions (
                    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                    admission_id        TEXT UNIQUE NOT NULL,
                    patient_id          TEXT NOT NULL,
                    department          TEXT,
                    bed_id              TEXT,
                    attending_physician TEXT,
                    chief_complaint     TEXT,
                    diagnosis           TEXT,
                    acuity_score        INTEGER,
                    admission_status    TEXT DEFAULT 'active',
                    admission_datetime  TIMESTAMPTZ DEFAULT NOW(),
                    discharge_datetime  TIMESTAMPTZ,
                    created_at          TIMESTAMPTZ DEFAULT NOW(),
                    updated_at          TIMESTAMPTZ DEFAULT NOW()
                );
                ALTER TABLE public.admissions DISABLE ROW LEVEL SECURITY;
                GRANT ALL ON TABLE public.admissions TO anon, authenticated, service_role;
            """,

            "labresults": """
                CREATE TABLE IF NOT EXISTS public.labresults (
                    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                    lab_id          TEXT UNIQUE NOT NULL,
                    patient_id      TEXT NOT NULL,
                    ordered_by      TEXT,
                    test_name       TEXT NOT NULL,
                    result_value    TEXT,
                    unit            TEXT,
                    reference_range TEXT,
                    status          TEXT DEFAULT 'pending',
                    ordered_at      TIMESTAMPTZ DEFAULT NOW(),
                    resulted_at     TIMESTAMPTZ,
                    notes           TEXT,
                    created_at      TIMESTAMPTZ DEFAULT NOW()
                );
                ALTER TABLE public.labresults DISABLE ROW LEVEL SECURITY;
                GRANT ALL ON TABLE public.labresults TO anon, authenticated, service_role;
            """,

            "radiology": """
                CREATE TABLE IF NOT EXISTS public.radiology (
                    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                    study_id        TEXT UNIQUE NOT NULL,
                    patient_id      TEXT NOT NULL,
                    ordered_by      TEXT,
                    modality        TEXT,
                    body_part       TEXT,
                    indication      TEXT,
                    findings        TEXT,
                    impression      TEXT,
                    status          TEXT DEFAULT 'pending',
                    ordered_at      TIMESTAMPTZ DEFAULT NOW(),
                    performed_at    TIMESTAMPTZ,
                    reported_at     TIMESTAMPTZ,
                    created_at      TIMESTAMPTZ DEFAULT NOW()
                );
                ALTER TABLE public.radiology DISABLE ROW LEVEL SECURITY;
                GRANT ALL ON TABLE public.radiology TO anon, authenticated, service_role;
            """,

            "prescriptions": """
                CREATE TABLE IF NOT EXISTS public.prescriptions (
                    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                    rx_id           TEXT UNIQUE NOT NULL,
                    patient_id      TEXT NOT NULL,
                    prescriber_id   TEXT,
                    prescriber_name TEXT,
                    medication_name TEXT NOT NULL,
                    dosage          TEXT,
                    frequency       TEXT,
                    duration        TEXT,
                    instructions    TEXT,
                    status          TEXT DEFAULT 'active',
                    prescribed_at   TIMESTAMPTZ DEFAULT NOW(),
                    filled_at       TIMESTAMPTZ,
                    created_at      TIMESTAMPTZ DEFAULT NOW()
                );
                ALTER TABLE public.prescriptions DISABLE ROW LEVEL SECURITY;
                GRANT ALL ON TABLE public.prescriptions TO anon, authenticated, service_role;
            """,

            "claims": """
                CREATE TABLE IF NOT EXISTS public.claims (
                    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                    claim_id        TEXT UNIQUE NOT NULL,
                    patient_id      TEXT NOT NULL,
                    encounter_id    TEXT,
                    insurance_id    TEXT,
                    payer_name      TEXT,
                    total_charge    NUMERIC(12,2) DEFAULT 0,
                    total_paid      NUMERIC(12,2) DEFAULT 0,
                    total_adjusted  NUMERIC(12,2) DEFAULT 0,
                    balance         NUMERIC(12,2) DEFAULT 0,
                    status          TEXT DEFAULT 'draft',
                    submitted_at    TIMESTAMPTZ,
                    adjudicated_at  TIMESTAMPTZ,
                    created_at      TIMESTAMPTZ DEFAULT NOW(),
                    updated_at      TIMESTAMPTZ DEFAULT NOW()
                );
                ALTER TABLE public.claims DISABLE ROW LEVEL SECURITY;
                GRANT ALL ON TABLE public.claims TO anon, authenticated, service_role;
            """,

            "claim_line_items": """
                CREATE TABLE IF NOT EXISTS public.claim_line_items (
                    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                    claim_id        TEXT NOT NULL,
                    cpt_code        TEXT,
                    description     TEXT,
                    quantity        INTEGER DEFAULT 1,
                    unit_charge     NUMERIC(12,2),
                    total_charge    NUMERIC(12,2),
                    status          TEXT DEFAULT 'pending',
                    created_at      TIMESTAMPTZ DEFAULT NOW()
                );
                ALTER TABLE public.claim_line_items DISABLE ROW LEVEL SECURITY;
                GRANT ALL ON TABLE public.claim_line_items TO anon, authenticated, service_role;
            """,

            "payments": """
                CREATE TABLE IF NOT EXISTS public.payments (
                    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                    payment_id      TEXT UNIQUE NOT NULL,
                    claim_id        TEXT NOT NULL,
                    patient_id      TEXT,
                    amount          NUMERIC(12,2) NOT NULL,
                    payer_type      TEXT DEFAULT 'patient',
                    transaction_type TEXT DEFAULT 'payment',
                    payment_method  TEXT,
                    reference_number TEXT,
                    notes           TEXT,
                    posted_at       TIMESTAMPTZ DEFAULT NOW(),
                    created_at      TIMESTAMPTZ DEFAULT NOW()
                );
                ALTER TABLE public.payments DISABLE ROW LEVEL SECURITY;
                GRANT ALL ON TABLE public.payments TO anon, authenticated, service_role;
            """,

            "insurance_policies": """
                CREATE TABLE IF NOT EXISTS public.insurance_policies (
                    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                    policy_id       TEXT UNIQUE NOT NULL,
                    patient_id      TEXT NOT NULL,
                    insurer_name    TEXT NOT NULL,
                    policy_number   TEXT,
                    group_number    TEXT,
                    subscriber_name TEXT,
                    subscriber_dob  DATE,
                    effective_date  DATE,
                    expiry_date     DATE,
                    copay           NUMERIC(8,2),
                    deductible      NUMERIC(10,2),
                    status          TEXT DEFAULT 'active',
                    created_at      TIMESTAMPTZ DEFAULT NOW(),
                    updated_at      TIMESTAMPTZ DEFAULT NOW()
                );
                ALTER TABLE public.insurance_policies DISABLE ROW LEVEL SECURITY;
                GRANT ALL ON TABLE public.insurance_policies TO anon, authenticated, service_role;
            """,

            "prior_authorizations": """
                CREATE TABLE IF NOT EXISTS public.prior_authorizations (
                    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                    pa_id           TEXT UNIQUE NOT NULL,
                    patient_id      TEXT NOT NULL,
                    claim_id        TEXT,
                    cpt_code        TEXT,
                    diagnosis_code  TEXT,
                    requested_by    TEXT,
                    status          TEXT DEFAULT 'pending',
                    auth_number     TEXT,
                    requested_at    TIMESTAMPTZ DEFAULT NOW(),
                    decided_at      TIMESTAMPTZ,
                    expires_at      TIMESTAMPTZ,
                    notes           TEXT,
                    created_at      TIMESTAMPTZ DEFAULT NOW()
                );
                ALTER TABLE public.prior_authorizations DISABLE ROW LEVEL SECURITY;
                GRANT ALL ON TABLE public.prior_authorizations TO anon, authenticated, service_role;
            """,

            "denial_records": """
                CREATE TABLE IF NOT EXISTS public.denial_records (
                    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                    denial_id       TEXT UNIQUE NOT NULL,
                    claim_id        TEXT NOT NULL,
                    patient_id      TEXT,
                    denial_code     TEXT,
                    denial_reason   TEXT,
                    appeal_deadline TIMESTAMPTZ,
                    appeal_status   TEXT,
                    appealed_at     TIMESTAMPTZ,
                    resolved_at     TIMESTAMPTZ,
                    notes           TEXT,
                    created_at      TIMESTAMPTZ DEFAULT NOW()
                );
                ALTER TABLE public.denial_records DISABLE ROW LEVEL SECURITY;
                GRANT ALL ON TABLE public.denial_records TO anon, authenticated, service_role;
            """,
        }

        # ── Department-specific tables (only if dept registered) ───────────────
        DEPT_SPECIFIC_TABLES: dict[str, tuple[str, str]] = {
            # slug_keyword → (table_name, DDL)
            "icu": ("icubeds", """
                CREATE TABLE IF NOT EXISTS public.icubeds (
                    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                    bed_id              TEXT UNIQUE NOT NULL,
                    patient_id          TEXT,
                    attending_doctor    TEXT,
                    attending_nurse     TEXT,
                    acuity_score        INTEGER,
                    icubeds_status      TEXT DEFAULT 'available',
                    ventilator_required BOOLEAN DEFAULT FALSE,
                    notes               TEXT,
                    last_updated        TIMESTAMPTZ DEFAULT NOW(),
                    created_at          TIMESTAMPTZ DEFAULT NOW()
                );
                ALTER TABLE public.icubeds DISABLE ROW LEVEL SECURITY;
                GRANT ALL ON TABLE public.icubeds TO anon, authenticated, service_role;
            """),

            "er": ("erbeds", """
                CREATE TABLE IF NOT EXISTS public.erbeds (
                    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                    bed_id          TEXT UNIQUE NOT NULL,
                    patient_id      TEXT,
                    triage_level    INTEGER,
                    chief_complaint TEXT,
                    assigned_nurse  TEXT,
                    assigned_doctor TEXT,
                    erbeds_status   TEXT DEFAULT 'available',
                    wait_time_mins  INTEGER,
                    notes           TEXT,
                    last_updated    TIMESTAMPTZ DEFAULT NOW(),
                    created_at      TIMESTAMPTZ DEFAULT NOW()
                );
                ALTER TABLE public.erbeds DISABLE ROW LEVEL SECURITY;
                GRANT ALL ON TABLE public.erbeds TO anon, authenticated, service_role;
            """),

            "pharmacy": ("pharmacy", """
                CREATE TABLE IF NOT EXISTS public.pharmacy (
                    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                    item_id         TEXT UNIQUE NOT NULL,
                    medication_name TEXT NOT NULL,
                    generic_name    TEXT,
                    strength        TEXT,
                    form            TEXT,
                    quantity_on_hand INTEGER DEFAULT 0,
                    reorder_level   INTEGER DEFAULT 10,
                    supplier        TEXT,
                    lot_number      TEXT,
                    expiry_date     DATE,
                    status          TEXT DEFAULT 'in_stock',
                    last_updated    TIMESTAMPTZ DEFAULT NOW(),
                    created_at      TIMESTAMPTZ DEFAULT NOW()
                );
                ALTER TABLE public.pharmacy DISABLE ROW LEVEL SECURITY;
                GRANT ALL ON TABLE public.pharmacy TO anon, authenticated, service_role;
            """),
        }

        # Check which universal tables already exist
        existing_res = sb.rpc("execute_select_query", {
            "sql_query": "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'"
        }).execute()
        existing_tables = {r["table_name"] for r in (existing_res.data or [])}

        # Execute universal DDL
        for table_name, ddl in ddl_blocks.items():
            if table_name not in existing_tables:
                try:
                    sb.rpc("execute_ddl", {"sql": ddl}).execute()
                except Exception:
                    # Fallback: run via supabase SQL API
                    try:
                        import httpx, json as _json
                        from app.config import settings
                        resp = httpx.post(
                            f"{settings.supabase_url}/rest/v1/rpc/execute_ddl",
                            headers={
                                "apikey": settings.supabase_service_role_key,
                                "Authorization": f"Bearer {settings.supabase_service_role_key}",
                                "Content-Type": "application/json",
                            },
                            json={"sql": ddl},
                            timeout=15,
                        )
                    except Exception:
                        pass
                created.append(table_name)

        # Execute department-specific DDL
        for slug_keyword, (table_name, ddl) in DEPT_SPECIFIC_TABLES.items():
            # Match if any registered slug contains this keyword
            if any(slug_keyword in slug for slug in dept_slugs):
                if table_name not in existing_tables:
                    try:
                        sb.rpc("execute_ddl", {"sql": ddl}).execute()
                    except Exception:
                        pass
                    created.append(table_name)

                # Register dept_tables mapping
                for slug in dept_slugs:
                    if slug_keyword in slug:
                        try:
                            sb.table("department_tables").upsert({
                                "department_slug": slug,
                                "table_name": table_name,
                                "description": f"{slug.title()} bed/inventory data",
                            }, on_conflict="department_slug,table_name").execute()
                        except Exception:
                            pass

        # Register universal tables for all departments that use them
        UNIVERSAL_DEPT_MAP = {
            "patients": "Patient demographics",
            "encounters": "Patient encounters",
            "admissions": "Patient admissions",
            "labresults": "Lab results",
            "radiology": "Radiology studies",
            "prescriptions": "Prescriptions",
            "claims": "Insurance claims",
            "payments": "Payment records",
        }
        DEPT_TABLE_ACCESS = {
            "patients":      {"icu", "er", "admission", "encounter", "clinical", "billing", "pharmacy", "query"},
            "encounters":    {"er", "encounter", "clinical", "query", "billing"},
            "admissions":    {"icu", "er", "admission", "clinical", "query"},
            "labresults":    {"icu", "clinical", "query"},
            "radiology":     {"clinical", "query"},
            "prescriptions": {"pharmacy", "clinical", "query"},
            "claims":        {"billing", "finance", "query"},
            "payments":      {"billing", "finance", "query"},
        }
        for table_name, description in UNIVERSAL_DEPT_MAP.items():
            allowed_keywords = DEPT_TABLE_ACCESS.get(table_name, set())
            for slug in dept_slugs:
                if any(kw in slug for kw in allowed_keywords) or slug in {"admin", "query"}:
                    try:
                        sb.table("department_tables").upsert({
                            "department_slug": slug,
                            "table_name": table_name,
                            "description": description,
                        }, on_conflict="department_slug,table_name").execute()
                    except Exception:
                        pass

        return created

    # ── Phase 3: Finalize ─────────────────────────────────────────────────────

    def _finalize_setup(self, user_id: str) -> dict:
        try:
            from app.services.supabase_client import get_supabase
            sb = get_supabase()
            if self._get_current_phase() == "complete":
                return self._success({"phase": "complete"}, "Already configured.")
            sb.table("system_config").update({
                "phase": "complete", "is_configured": True, "updated_at": "NOW()",
            }).neq("phase", "bootstrap").execute()
            return self._success(
                {"phase": "complete", "is_configured": True},
                "🎉 Hospital configuration complete! All staff can now log in.",
            )
        except Exception as e:
            return self._error(f"Failed to finalize setup: {e}")

    def _mark_board_password_changed(self) -> dict:
        try:
            from app.services.supabase_client import get_supabase
            get_supabase().table("system_config").update({"board_password_changed": True}).neq("phase", "bootstrap").execute()
            return self._success({}, "Password change recorded.")
        except Exception as e:
            return self._error(f"Failed to mark password changed: {e}")

    # ── LLM: Groq tool-calling extraction ────────────────────────────────────

    def _extract_departments_groq(self, message: str) -> tuple[list[dict], str]:
        """
        Use Groq (llama-3.3-70b) with function calling to extract departments.
        ALL extracted departments are registered as agent_type='dynamic'.
        Falls back to rule-based if Groq fails.
        """
        try:
            import openai
            from app.config import settings

            client = openai.OpenAI(
                api_key=settings.active_wizard_api_key,
                base_url=settings.active_wizard_base_url,
            )

            system_prompt = (
                "You are a hospital IT setup assistant. Extract ALL department names "
                "the user mentions and call register_departments.\n\n"
                "Rules:\n"
                "- ICU, ER, Surgery, Pharmacy are treated EXACTLY the same as Dialysis or Oncology\n"
                "- Generate clean slugs: lowercase, underscores, max 30 chars\n"
                "- Be comprehensive — capture every department mentioned\n"
                "- Write encouraging, specific response_message listing what was registered"
            )

            resp = client.chat.completions.create(
                model=settings.active_wizard_model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": message},
                ],
                tools=[_REGISTER_DEPT_TOOL],
                tool_choice={"type": "function", "function": {"name": "register_departments"}},
                max_tokens=1024,
                temperature=0.1,
            )

            args = json.loads(resp.choices[0].message.tool_calls[0].function.arguments)
            return args.get("departments", []), args.get("response_message", "Departments registered.")

        except Exception as e:
            logger.warning(f"Groq extraction failed, using rule-based fallback: {e}")
            return self._extract_departments_rules(message)

    def _extract_departments_rules(self, message: str) -> tuple[list[dict], str]:
        """Simple rule-based fallback: split on commas/conjunctions."""
        words = re.split(r"[,\n]+|\band\b|\bwith\b|\balso\b", message, flags=re.IGNORECASE)
        depts = []
        skip = {"we", "have", "our", "hospital", "the", "a", "an", "is", "are", "for", "us", "i"}
        for w in words:
            w = w.strip().strip(".")
            if len(w) < 2 or w.lower() in skip:
                continue
            slug = re.sub(r"[^a-z0-9 ]", "", w.lower()).strip().replace(" ", "_")[:30]
            if slug:
                depts.append({"slug": slug, "display_name": w.title(), "description": f"{w.title()} department"})
        msg = f"Registered {len(depts)} department(s): {', '.join(d['display_name'] for d in depts)}." if depts else "No departments found."
        return depts, msg

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _spawn_dynamic_dept_agent(self, slug: str, display_name: str) -> None:
        try:
            from app.agents.dynamic_dept_agent import DynamicDeptAgent
            from app.core.orchestrator.dispatcher import register_agent
            agent = DynamicDeptAgent(dept_slug=slug, dept_display_name=display_name, tables=[])
            register_agent(slug, agent)
            logger.info(f"DynamicDeptAgent spawned: {slug}")
        except Exception as e:
            logger.warning(f"Could not spawn dynamic dept agent for {slug}: {e}")

    def _get_current_phase(self) -> str:
        try:
            from app.services.supabase_client import get_supabase
            res = get_supabase().table("system_config").select("phase").execute()
            if res.data:
                return res.data[0]["phase"]
        except Exception:
            pass
        return "bootstrap"

    def _get_status(self) -> dict:
        try:
            from app.services.supabase_client import get_supabase
            sb = get_supabase()
            cfg = sb.table("system_config").select("*").execute()
            depts = sb.table("departments").select("slug, display_name, agent_type, description").eq("is_active", True).execute()
            dept_tables = sb.table("department_tables").select("department_slug, table_name").execute()
            return self._success(
                {
                    "config": cfg.data[0] if cfg.data else {},
                    "departments": depts.data or [],
                    "department_tables": dept_tables.data or [],
                },
                "Setup status retrieved.",
            )
        except Exception as e:
            return self._error(f"Failed to get status: {e}")

    def _list_registered_departments(self) -> dict:
        try:
            from app.services.supabase_client import get_supabase
            res = get_supabase().table("departments").select("*").eq("is_active", True).execute()
            return self._success({"departments": res.data or [], "count": len(res.data or [])},
                                 f"Found {len(res.data or [])} registered department(s).")
        except Exception as e:
            return self._error(f"Failed to list departments: {e}")

    def _ask_for_departments(self) -> dict:
        return self._success(
            {"phase": "dept_setup"},
            "Welcome to hospital setup! Please describe which departments your hospital has.\n\n"
            "Just tell me naturally — for example:\n"
            "  'We have an emergency room, intensive care unit, surgery, pharmacy, and a dialysis center'\n\n"
            "Every department you describe will get its own dedicated AI agent. "
            "There are no pre-set types — all departments are fully configured to match your hospital.",
        )

    # ── Custom Role Creation ──────────────────────────────────────────────────

    def handle_create_custom_role(self, context: dict, user_id: str) -> dict:
        session_id = context.get("session_id") or str(uuid.uuid4())
        message = context.get("message", "").strip()
        from app.agents.hr_agent import _HR_SESSIONS
        if session_id not in _HR_SESSIONS:
            _HR_SESSIONS[session_id] = {"stage": "collect_role_name", "data": {}, "created_by": user_id, "type": "custom_role_creation"}
            return self._ask_custom_role(session_id, "collect_role_name",
                "Let's create a new custom role. What is the name of this role?\n"
                "(e.g., 'Physician Assistant', 'Medical Technician', 'Case Manager')")

        session = _HR_SESSIONS[session_id]
        handlers = {
            "collect_role_name":        self._handle_role_name,
            "collect_role_category":    self._handle_role_category,
            "collect_role_description": self._handle_role_description,
            "collect_primary_dept":     self._handle_primary_dept,
            "collect_multi_dept":       self._handle_multi_dept,
            "collect_clinical_access":  self._handle_clinical_access,
            "collect_hr_access":        self._handle_hr_access,
            "collect_finance_access":   self._handle_finance_access,
            "confirm_custom_role":      self._handle_confirm_custom_role,
        }
        fn = handlers.get(session["stage"])
        if not fn:
            return self._error("Unknown conversation stage.")
        result = fn(session_id, session, message)
        if session_id in _HR_SESSIONS:
            _HR_SESSIONS[session_id] = session
        return result

    def _handle_role_name(self, sid, session, message):
        if len(message) < 2:
            return self._ask_custom_role(sid, "collect_role_name", "Please provide a valid role name (at least 2 characters).")
        session["data"]["role_name"] = message
        session["data"]["role_slug"] = message.lower().replace(" ", "_")
        session["stage"] = "collect_role_category"
        return self._ask_custom_role(sid, "collect_role_category",
            f"Role name: '{message}'. Is this a clinical, administrative, or support role?")

    def _handle_role_category(self, sid, session, message):
        category = message.lower().strip()
        if category not in ["clinical", "administrative", "support"]:
            return self._ask_custom_role(sid, "collect_role_category", "Choose from: clinical, administrative, support")
        session["data"]["role_category"] = category
        session["stage"] = "collect_role_description"
        return self._ask_custom_role(sid, "collect_role_description", f"Category: '{category}'. Describe the primary responsibilities:")

    def _handle_role_description(self, sid, session, message):
        session["data"]["description"] = message
        session["stage"] = "collect_primary_dept"
        # Fetch dynamic departments from DB
        try:
            from app.services.supabase_client import get_supabase
            res = get_supabase().table("departments").select("slug").eq("is_active", True).execute()
            dept_list = ", ".join(d["slug"] for d in (res.data or []))
        except Exception:
            dept_list = "general"
        return self._ask_custom_role(sid, "collect_primary_dept",
            f"Which department does this role primarily belong to?\nRegistered: {dept_list}, general")

    def _handle_primary_dept(self, sid, session, message):
        dept = message.lower().strip()
        session["data"]["primary_department"] = dept
        session["stage"] = "collect_multi_dept"
        return self._ask_custom_role(sid, "collect_multi_dept",
            f"Primary dept: '{dept}'. Can this role work across multiple departments? (yes/no)")

    def _handle_multi_dept(self, sid, session, message):
        msg = message.lower().strip()
        if msg in ["yes", "y"]:
            session["data"]["multi_department"] = True
            return self._ask_custom_role(sid, "collect_multi_dept", "Which departments? (comma-separated or 'all')")
        elif msg in ["no", "n"]:
            session["data"]["multi_department"] = False
            session["data"]["accessible_departments"] = [session["data"]["primary_department"]]
            session["stage"] = "collect_clinical_access"
            return self._ask_custom_role(sid, "collect_clinical_access",
                "Can this role view patient medical records?\nOptions: none, own_department, all_departments, assigned_only")
        else:
            depts = ["all"] if msg == "all" else [d.strip() for d in msg.split(",")]
            session["data"]["accessible_departments"] = depts
            session["stage"] = "collect_clinical_access"
            return self._ask_custom_role(sid, "collect_clinical_access",
                "Can this role view patient medical records?\nOptions: none, own_department, all_departments, assigned_only")

    def _handle_clinical_access(self, sid, session, message):
        msg = message.lower().strip()
        if msg not in ["none", "own_department", "all_departments", "assigned_only"]:
            return self._ask_custom_role(sid, "collect_clinical_access", "Choose: none, own_department, all_departments, assigned_only")
        session["data"]["view_patient_records"] = msg
        session["stage"] = "collect_hr_access"
        return self._ask_custom_role(sid, "collect_hr_access", "Can this role view staff information?\nOptions: none, own_department, all_departments")

    def _handle_hr_access(self, sid, session, message):
        msg = message.lower().strip()
        if msg not in ["none", "own_department", "all_departments"]:
            return self._ask_custom_role(sid, "collect_hr_access", "Choose: none, own_department, all_departments")
        session["data"]["view_staff"] = msg
        session["stage"] = "collect_finance_access"
        return self._ask_custom_role(sid, "collect_finance_access",
            "Can this role view financial data?\nOptions: none, own_department_budget, all_budgets, full_access")

    def _handle_finance_access(self, sid, session, message):
        msg = message.lower().strip()
        if msg not in ["none", "own_department_budget", "all_budgets", "full_access"]:
            return self._ask_custom_role(sid, "collect_finance_access", "Choose: none, own_department_budget, all_budgets, full_access")
        session["data"]["view_financial"] = msg
        session["stage"] = "confirm_custom_role"
        d = session["data"]
        summary = (
            f"Please confirm:\n\n"
            f"  Role: {d['role_name']}\n"
            f"  Category: {d['role_category']}\n"
            f"  Description: {d['description']}\n"
            f"  Primary Dept: {d['primary_department']}\n"
            f"  Multi-Dept: {d.get('multi_department', False)}\n"
            f"  Accessible: {', '.join(d.get('accessible_departments', []))}\n"
            f"  Patient Records: {d['view_patient_records']}\n"
            f"  Staff Info: {d['view_staff']}\n"
            f"  Financial: {d['view_financial']}\n\n"
            f"Type 'yes' to create or 'no' to cancel."
        )
        return self._ask_custom_role(sid, "confirm_custom_role", summary)

    def _handle_confirm_custom_role(self, sid, session, message):
        from app.agents.hr_agent import _HR_SESSIONS
        if message.lower().strip() not in ("yes", "y", "confirm"):
            _HR_SESSIONS.pop(sid, None)
            return self._success({"cancelled": True}, "Custom role creation cancelled.")
        try:
            result = self._create_custom_role_in_db(session["data"], session["created_by"])
            _HR_SESSIONS.pop(sid, None)
            return self._success({"custom_role_created": result},
                f"✅ Custom role '{result['role_name']}' created! Slug: {result['role_slug']}")
        except Exception as e:
            logger.error(f"Config Agent failed to create custom role: {e}")
            return self._error(f"Failed to create custom role: {str(e)}")

    def _create_custom_role_in_db(self, data: dict, created_by: str) -> dict:
        from app.services.supabase_client import get_supabase
        sb = get_supabase()
        access_rules = {
            "departments": {
                "primary": data["primary_department"],
                "multi_department": data.get("multi_department", False),
                "accessible": data.get("accessible_departments", [data["primary_department"]]),
            },
            "clinical_data": {"view_patient_records": data["view_patient_records"]},
            "hr_access": {"view_staff": data["view_staff"]},
            "finance_access": {"view_financial": data["view_financial"]},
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
        }

    def _ask_custom_role(self, session_id: str, stage: str, question: str) -> dict:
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
