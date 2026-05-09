"""
Encounter Agent — Conversational clinical visit (encounter) management.

RBAC:
  Create encounter : doctor, nurse
  View encounter   : doctor, nurse, cmo, board
  Close encounter  : doctor only
  Add diagnoses    : doctor only
"""

import re
import uuid
import logging

from app.agents.base_agent import BaseAgent
from app.core.auth.rbac import HospitalRole

logger = logging.getLogger(__name__)

from app.services.wizard_session_store import WizardSessionStore

# File-backed — survives uvicorn --reload between wizard steps
_ENCOUNTER_SESSIONS = WizardSessionStore("encounter")


STAGE_PATIENT_ID       = "patient_id"
STAGE_ENC_TYPE         = "enc_type"
STAGE_DEPARTMENT       = "department"
STAGE_PROVIDER         = "provider"
STAGE_COMPLAINT        = "complaint"
STAGE_DIAGNOSES        = "diagnoses"
STAGE_CONFIRM          = "confirm"
STAGE_NEW_PATIENT_NAME = "new_patient_name"   # collect name when patient not found
STAGE_NEW_PATIENT_DOB  = "new_patient_dob"    # collect DOB/gender (optional)
STAGE_DONE             = "done"

VALID_ENC_TYPES   = {"inpatient", "outpatient", "emergency"}
VALID_DEPARTMENTS = {"icu", "er", "general", "surgery", "radiology", "lab"}

CAN_CREATE   = {HospitalRole.DOCTOR.value, HospitalRole.NURSE.value,
                HospitalRole.RECEPTIONIST.value}
CAN_VIEW     = {HospitalRole.DOCTOR.value, HospitalRole.NURSE.value,
                HospitalRole.CMO.value, HospitalRole.BOARD.value,
                HospitalRole.RECEPTIONIST.value}
CAN_CLOSE    = {HospitalRole.DOCTOR.value}
CAN_DIAGNOSE = {HospitalRole.DOCTOR.value}


class EncounterAgent(BaseAgent):
    def __init__(self):
        super().__init__(department="encounter", name="Encounter Agent")

    def handle(self, task: dict) -> dict:
        action    = task.get("action", "").lower()
        context   = task.get("context", {})
        user_role = task.get("user_role", "")
        user_id   = task.get("user_id", "unknown")

        # ── Create / wizard ── checked FIRST so "create encounters for P-1001"
        # is never hijacked by the "encounters for" view keyword below.
        create_kws = ["create encounter", "new encounter", "open encounter",
                      "start encounter", "encounter for"]
        if any(k in action for k in create_kws) or \
                context.get("session_id") in _ENCOUNTER_SESSIONS:
            if user_role not in CAN_CREATE:
                return self._error(
                    f"Access denied: only doctors and nurses can create encounters. "
                    f"Your role: {user_role}."
                )
            return self._start_or_continue(context, user_id, user_role, action)

        # ── View ──────────────────────────────────────────────────────────────
        view_kws = ["show encounter", "list encounter", "get encounter",
                    "view encounter", "encounters for", "encounter history"]
        if any(k in action for k in view_kws):
            if user_role not in CAN_VIEW:
                return self._error(f"Access denied: {user_role} cannot view encounters.")
            return self._handle_view(action, context)

        if "close encounter" in action:
            if user_role not in CAN_CLOSE:
                return self._error("Access denied: only doctors can close encounters.")
            return self._handle_close(action, context)

        if "add diagnosis" in action or ("diagnosis" in action and "enc-" in action.lower()):
            if user_role not in CAN_DIAGNOSE:
                return self._error("Access denied: only doctors can add diagnoses.")
            return self._handle_add_diagnosis(action, context)

        if "summary" in action or ("invoice" in action and "enc-" in action.lower()):
            return self._handle_summary(action, context, user_role)

        # ENC- direct lookup
        if re.search(r'ENC-\d{8}-[A-Z0-9]+', action.upper()):
            if user_role not in CAN_VIEW:
                return self._error(f"Access denied: {user_role} cannot view encounters.")
            return self._handle_view(action, context)

        return self._success(
            {"hint": "Say 'create encounter for P-1001', 'show encounters for P-1001', or 'close encounter ENC-...'"},
            "Encounter Agent ready. I manage clinical visit records.",
        )

    # ── View ─────────────────────────────────────────────────────────────────

    def _handle_view(self, action: str, context: dict) -> dict:
        from app.services.encounter_service import EncounterService
        svc = EncounterService()
        enc_match = re.search(r'ENC-\d{8}-[A-Z0-9]+', action.upper())
        if enc_match:
            enc = svc.get_encounter(enc_match.group())
            if not enc:
                return self._error(f"Encounter {enc_match.group()} not found.")
            return self._success({"encounter": enc}, self._fmt(enc))
        pat_match = re.search(r'P-\d+', action.upper())
        pid = pat_match.group() if pat_match else context.get("patient_id")
        if pid:
            encs = svc.get_patient_encounters(pid)
            if not encs:
                return self._success({"encounters": []}, f"No encounters found for {pid}.")
            msg = f"Found {len(encs)} encounter(s) for {pid}:\n"
            for e in encs[:5]:
                msg += (f"  • {e['encounter_id']} | {e['status'].upper()} | "
                        f"{e['encounter_type']} | {e['facility_department'].upper()} | "
                        f"{e['encounter_date'][:10]}\n")
            return self._success({"encounters": encs}, msg)
        return self._error("Specify a patient ID or encounter ID.")

    def _handle_close(self, action: str, context: dict) -> dict:
        from app.services.encounter_service import EncounterService
        svc = EncounterService()
        m = re.search(r'ENC-\d{8}-[A-Z0-9]+', action.upper())
        enc_id = m.group() if m else context.get("encounter_id")
        if not enc_id:
            return self._error("Specify the encounter ID to close (e.g. ENC-20260508-AB12).")
        try:
            svc.close_encounter(enc_id)
            return self._success(
                {"encounter_id": enc_id, "status": "closed"},
                f"Encounter {enc_id} closed. Draft invoice auto-generated if charges exist."
            )
        except ValueError as e:
            return self._error(str(e))
        except Exception as e:
            return self._error(f"Failed to close encounter: {e}")

    def _handle_add_diagnosis(self, action: str, context: dict) -> dict:
        from app.services.encounter_service import EncounterService
        svc = EncounterService()
        m = re.search(r'ENC-\d{8}-[A-Z0-9]+', action.upper())
        enc_id = m.group() if m else context.get("encounter_id")
        codes = re.findall(r'\b[A-Z]\d{2}(?:\.\d+)?\b', action.upper())
        if not enc_id:
            return self._error("Specify the encounter ID.")
        if not codes:
            return self._error("Provide at least one ICD-10 code (e.g. J18.9).")
        try:
            updated = svc.add_diagnosis(enc_id, codes)
            return self._success(
                {"encounter_id": enc_id, "added": codes},
                f"Diagnosis codes {', '.join(codes)} added to {enc_id}."
            )
        except ValueError as e:
            return self._error(str(e))

    def _handle_summary(self, action: str, context: dict, user_role: str) -> dict:
        if user_role not in CAN_VIEW:
            return self._error(f"Access denied.")
        from app.services.encounter_service import EncounterService
        svc = EncounterService()
        m = re.search(r'ENC-\d{8}-[A-Z0-9]+', action.upper())
        enc_id = m.group() if m else context.get("encounter_id")
        if not enc_id:
            return self._error("Specify an encounter ID.")
        s = svc.get_summary(enc_id)
        if "error" in s:
            return self._error(s["error"])
        msg = (
            f"Encounter {enc_id} Summary\n"
            f"Patient   : {s['patient_id']}\n"
            f"Status    : {s['status'].upper()}\n"
            f"Date      : {s['encounter_date'][:10]}\n"
            f"Dept      : {s['department'].upper()}\n"
            f"Provider  : {s['provider'] or 'Not assigned'}\n"
            f"Complaint : {s['chief_complaint']}\n"
            f"Diagnoses : {', '.join(s['diagnosis_codes']) or 'None'}\n"
            f"Charges   : {s['line_item_count']} item(s) | "
            f"${s['total_charge']:.2f} total | ${s['balance']:.2f} balance"
        )
        return self._success(s, msg)

    # ── Conversational wizard ─────────────────────────────────────────────────

    def _start_or_continue(self, context: dict, user_id: str, user_role: str, action: str) -> dict:
        session_id = context.get("session_id") or str(uuid.uuid4())
        message    = context.get("message", "").strip() or action.strip()

        if session_id not in _ENCOUNTER_SESSIONS:
            pat = re.search(r'P-\d+', action.upper())
            _ENCOUNTER_SESSIONS[session_id] = {
                "stage":      STAGE_ENC_TYPE if pat else STAGE_PATIENT_ID,
                "data":       {"patient_id": pat.group() if pat else ""},
                "created_by": user_id,
                "user_role":  user_role,
            }
            if pat:
                return self._ask(session_id, STAGE_ENC_TYPE,
                    f"Creating encounter for {pat.group()}.\n\n"
                    "Encounter type?\n  inpatient  /  outpatient  /  emergency")
            return self._ask(session_id, STAGE_PATIENT_ID,
                "New Clinical Encounter\n\nPatient ID? (e.g. P-1001)")

        session = _ENCOUNTER_SESSIONS[session_id]
        stage   = session["stage"]
        handlers = {
            STAGE_PATIENT_ID:       self._h_patient,
            STAGE_ENC_TYPE:         self._h_type,
            STAGE_DEPARTMENT:       self._h_dept,
            STAGE_PROVIDER:         self._h_provider,
            STAGE_COMPLAINT:        self._h_complaint,
            STAGE_DIAGNOSES:        self._h_diagnoses,
            STAGE_CONFIRM:          self._h_confirm,
            STAGE_NEW_PATIENT_NAME: self._h_new_patient_name,
            STAGE_NEW_PATIENT_DOB:  self._h_new_patient_dob,
        }
        if stage == STAGE_DONE:
            return self._success({"session_id": session_id}, "Encounter already recorded.")
        fn = handlers.get(stage)
        if not fn:
            return self._error(f"Unknown stage: {stage}")
        result = fn(session_id, session, message)
        # Write back — WizardSessionStore returns copies, so mutations
        # must be explicitly re-saved after each handler runs.
        if session_id in _ENCOUNTER_SESSIONS:
            _ENCOUNTER_SESSIONS[session_id] = session
        return result

    def _h_patient(self, sid, session, msg):
        m = re.search(r'P-\d+', msg.upper())
        pid = m.group() if m else msg.strip().upper()
        try:
            from app.services.supabase_client import get_supabase
            sb = get_supabase()
            res = sb.table("patients").select("patient_id").eq("patient_id", pid).execute()
            if not res.data:
                return self._ask(sid, STAGE_PATIENT_ID, f"Patient {pid} not found. Check the ID.")
        except Exception:
            pass
        session["data"]["patient_id"] = pid
        # If returning from confirm (all other data already collected), skip back to confirm
        d = session["data"]
        if d.get("encounter_type") and d.get("facility_department") and d.get("chief_complaint"):
            session["stage"] = STAGE_CONFIRM
            return self._ask(sid, STAGE_CONFIRM,
                f"Encounter Summary — Confirm?\n\n"
                f"Patient    : {pid}\n"
                f"Type       : {d['encounter_type']}\n"
                f"Department : {d['facility_department'].upper()}\n"
                f"Provider   : {d.get('provider_name') or 'Not assigned'}\n"
                f"Complaint  : {d['chief_complaint']}\n"
                f"Diagnoses  : {', '.join(d.get('diagnosis_codes', [])) or 'None'}\n\n"
                "Type 'yes' to confirm or 'no' to cancel.")
        session["stage"] = STAGE_ENC_TYPE
        return self._ask(sid, STAGE_ENC_TYPE, f"Patient: {pid}\n\nEncounter type?\n  inpatient / outpatient / emergency")

    def _h_type(self, sid, session, msg):
        t = msg.strip().lower()
        if t not in VALID_ENC_TYPES:
            return self._ask(sid, STAGE_ENC_TYPE, "Choose: inpatient / outpatient / emergency")
        session["data"]["encounter_type"] = t
        session["stage"] = STAGE_DEPARTMENT
        return self._ask(sid, STAGE_DEPARTMENT, "Department?\n  icu / er / general / surgery / radiology / lab")

    def _h_dept(self, sid, session, msg):
        d = msg.strip().lower()
        if d not in VALID_DEPARTMENTS:
            return self._ask(sid, STAGE_DEPARTMENT, "Valid: icu / er / general / surgery / radiology / lab")
        session["data"]["facility_department"] = d
        session["stage"] = STAGE_PROVIDER
        return self._ask(sid, STAGE_PROVIDER, "Attending provider name or ID? (type 'none' to skip)")

    def _h_provider(self, sid, session, msg):
        v = msg.strip()
        session["data"]["provider_name"] = "" if v.lower() == "none" else v
        session["stage"] = STAGE_COMPLAINT
        return self._ask(sid, STAGE_COMPLAINT, "Chief complaint / reason for visit?")

    def _h_complaint(self, sid, session, msg):
        if len(msg.strip()) < 3:
            return self._ask(sid, STAGE_COMPLAINT, "Please describe the chief complaint.")
        session["data"]["chief_complaint"] = msg.strip()
        session["stage"] = STAGE_DIAGNOSES
        return self._ask(sid, STAGE_DIAGNOSES,
            "Any ICD-10 diagnosis codes? (e.g. J18.9, I10)\nType codes or 'none' to skip.")

    def _h_diagnoses(self, sid, session, msg):
        codes = [] if msg.strip().lower() == "none" else re.findall(r'[A-Za-z]\d{2}(?:\.\d+)?', msg.upper())
        session["data"]["diagnosis_codes"] = codes
        session["stage"] = STAGE_CONFIRM
        d = session["data"]
        return self._ask(sid, STAGE_CONFIRM,
            f"Encounter Summary — Confirm?\n\n"
            f"Patient    : {d['patient_id']}\n"
            f"Type       : {d['encounter_type']}\n"
            f"Department : {d['facility_department'].upper()}\n"
            f"Provider   : {d.get('provider_name') or 'Not assigned'}\n"
            f"Complaint  : {d['chief_complaint']}\n"
            f"Diagnoses  : {', '.join(codes) or 'None'}\n\n"
            "Type 'yes' to confirm or 'no' to cancel.")

    def _h_confirm(self, sid, session, msg):
        if msg.strip().lower() not in ("yes", "y", "confirm"):
            _ENCOUNTER_SESSIONS.pop(sid, None)
            return self._success({"cancelled": True}, "Encounter creation cancelled.")
        d = session["data"]
        # Check if patient exists in the system
        patient_exists = False
        try:
            from app.services.supabase_client import get_supabase
            sb = get_supabase()
            res = sb.table("patients").select("patient_id").eq("patient_id", d["patient_id"]).execute()
            patient_exists = bool(res.data)
        except Exception:
            patient_exists = True  # assume exists if DB check fails; real error surfaces at insert

        if not patient_exists:
            # Patient not found — collect name to register them first
            session["stage"] = STAGE_NEW_PATIENT_NAME
            return self._ask(sid, STAGE_NEW_PATIENT_NAME,
                f"Patient {d['patient_id']} is not yet registered in the system.\n\n"
                "I'll register them now before creating the encounter.\n"
                "Full name of the patient?")


        return self._do_create_encounter(sid, session)

    def _h_new_patient_name(self, sid, session, msg):
        name = msg.strip()
        if len(name) < 2:
            return self._ask(sid, STAGE_NEW_PATIENT_NAME,
                "Please provide the patient's full name (at least 2 characters).")
        session["data"]["new_patient_name"] = name
        session["stage"] = STAGE_NEW_PATIENT_DOB
        return self._ask(sid, STAGE_NEW_PATIENT_DOB,
            f"Date of birth for {name}? (e.g. 1990-05-15)\n"
            "Type 'skip' to leave blank.")

    def _h_new_patient_dob(self, sid, session, msg):
        text = msg.strip()
        if text.lower() != "skip":
            import re as _re
            if _re.match(r'^\d{4}-\d{2}-\d{2}$', text):
                session["data"]["new_patient_dob"] = text
            else:
                return self._ask(sid, STAGE_NEW_PATIENT_DOB,
                    "Format: YYYY-MM-DD (e.g. 1990-05-15) or type 'skip'.")
        # Create the patient record then the encounter
        d = session["data"]
        try:
            from app.services.supabase_client import get_supabase
            sb = get_supabase()
            patient_payload = {
                "patient_id": d["patient_id"],
                "full_name":  d["new_patient_name"],
                "status":     "active",
            }
            if d.get("new_patient_dob"):
                patient_payload["dob"] = d["new_patient_dob"]
            sb.table("patients").insert(patient_payload).execute()
            logger.info("[EncounterAgent] Auto-registered patient %s", d["patient_id"])
        except Exception as e:
            return self._error(f"Failed to register patient {d['patient_id']}: {e}")

        return self._do_create_encounter(sid, session)

    def _do_create_encounter(self, sid, session):
        """Insert the encounter row and clean up the wizard session."""
        d = session["data"]
        try:
            from app.services.encounter_service import EncounterService
            enc = EncounterService().create_encounter(
                patient_id          = d["patient_id"],
                created_by          = session["created_by"],
                encounter_type      = d["encounter_type"],
                facility_department = d["facility_department"],
                chief_complaint     = d["chief_complaint"],
                provider_name       = d.get("provider_name", ""),
                diagnosis_codes     = d.get("diagnosis_codes", []),
            )
            _ENCOUNTER_SESSIONS.pop(sid, None)  # wizard complete
            new_patient_note = ""
            if d.get("new_patient_name"):
                new_patient_note = f"Patient registered : {d['new_patient_name']}\n"
            return self._success(
                {"encounter_id": enc["encounter_id"], "patient_id": d["patient_id"]},
                f"Encounter created!\n\n"
                f"{new_patient_note}"
                f"Encounter ID : {enc['encounter_id']}\n"
                f"Patient      : {d['patient_id']}\n"
                f"Type         : {d['encounter_type']}\n"
                f"Department   : {d['facility_department'].upper()}\n"
                f"Status       : OPEN\n\n"
                f"Add procedure charges or close this encounter when clinical work is complete."
            )
        except Exception as e:
            return self._error(f"Encounter creation failed: {e}")

    # ── Helpers ──────────────────────────────────────────────────────────────

    def _fmt(self, enc: dict) -> str:
        return (
            f"Encounter: {enc['encounter_id']}\n"
            f"Patient   : {enc['patient_id']}\n"
            f"Status    : {enc['status'].upper()}\n"
            f"Type      : {enc['encounter_type']}\n"
            f"Dept      : {enc['facility_department'].upper()}\n"
            f"Provider  : {enc.get('provider_name') or 'Not assigned'}\n"
            f"Complaint : {enc['chief_complaint']}\n"
            f"Diagnoses : {', '.join(enc.get('diagnosis_codes') or []) or 'None'}\n"
            f"Date      : {enc['encounter_date'][:10]}"
        )

    def _ask(self, session_id: str, stage: str, question: str) -> dict:
        self._tasks_handled += 1
        return {"status": "conversation", "department": self.department,
                "session_id": session_id, "stage": stage,
                "message": question, "result": {}, "alerts": []}


# Singleton
encounter_agent = EncounterAgent()
