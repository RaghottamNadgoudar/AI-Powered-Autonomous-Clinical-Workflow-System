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
from typing import Optional

from app.agents.base_agent import BaseAgent
from app.core.auth.rbac import HospitalRole

logger = logging.getLogger(__name__)

_ENCOUNTER_SESSIONS: dict[str, dict] = {}

STAGE_PATIENT_ID = "patient_id"
STAGE_ENC_TYPE   = "enc_type"
STAGE_DEPARTMENT = "department"
STAGE_PROVIDER   = "provider"
STAGE_COMPLAINT  = "complaint"
STAGE_DIAGNOSES  = "diagnoses"
STAGE_CONFIRM    = "confirm"
STAGE_DONE       = "done"

VALID_ENC_TYPES   = {"inpatient", "outpatient", "emergency"}
VALID_DEPARTMENTS = {"icu", "er", "general", "surgery", "radiology", "lab"}

CAN_CREATE   = {HospitalRole.DOCTOR.value, HospitalRole.NURSE.value}
CAN_VIEW     = {HospitalRole.DOCTOR.value, HospitalRole.NURSE.value,
                HospitalRole.CMO.value, HospitalRole.BOARD.value}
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

        view_kws = ["show encounter", "list encounter", "get encounter",
                    "view encounter", "encounters for", "encounter history"]
        if any(k in action for k in view_kws):
            if user_role not in CAN_VIEW:
                return self._error(f"Access denied: {user_role} cannot view encounters.")
            return self._handle_view(action, context, user_role=user_role, user_id=user_id)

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

        create_kws = ["create encounter", "new encounter", "open encounter",
                      "start encounter", "encounter for"]
        # Also catch active wizard sessions (continue conversation regardless of message)
        has_active_session = context.get("session_id") in _ENCOUNTER_SESSIONS
        if any(k in action for k in create_kws) or has_active_session:
            if user_role not in CAN_CREATE:
                return self._error(
                    f"Access denied: only doctors and nurses can create encounters. "
                    f"Your role: {user_role}."
                )
            return self._start_or_continue(context, user_id, user_role, action)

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

    def _handle_view(self, action: str, context: dict, user_role: str = "", user_id: str = "unknown") -> dict:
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
                # No encounters found — offer to create one and start wizard immediately
                if user_role not in CAN_CREATE:
                    return self._success(
                        {"encounters": [], "patient_id": pid},
                        f"No encounters found for patient {pid}."
                    )
                # Pre-fill and start a create session for this patient
                import uuid as _uuid
                session_id = context.get("session_id") or str(_uuid.uuid4())
                # Validate patient exists before pre-filling
                patient = self._lookup_patient_by_id(pid)
                if patient is None:
                    return self._error(f"Patient {pid} not found in the system.")
                _ENCOUNTER_SESSIONS[session_id] = {
                    "stage":      STAGE_ENC_TYPE,
                    "data":       {
                        "patient_id":   pid,
                        "patient_name": patient.get("full_name", ""),
                    },
                    "created_by": user_id,
                    "user_role":  user_role,
                }
                pname = patient.get("full_name", "")
                return self._ask(
                    session_id, STAGE_ENC_TYPE,
                    f"No encounters found for {pid}{' — ' + pname if pname else ''}.\n\n"
                    f"Starting a new encounter for this patient.\n\n"
                    f"Encounter type?\n  inpatient  /  outpatient  /  emergency"
                )
            msg = f"Found {len(encs)} encounter(s) for {pid}:\n"
            for e in encs[:5]:
                msg += (f"  {e['encounter_id']} | {e['status'].upper()} | "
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
            # Try to extract a P-XXXX id from the action string
            pat = re.search(r'P-\d+', action.upper())
            prefilled_pid = pat.group() if pat else ""

            # Validate the prefilled patient_id against DB before skipping the stage
            validated_patient = None
            if prefilled_pid:
                validated_patient = self._lookup_patient_by_id(prefilled_pid)
                if validated_patient is None:
                    # Tell the user the ID wasn't found — DON'T silently drop
                    _ENCOUNTER_SESSIONS[session_id] = {
                        "stage":      STAGE_PATIENT_ID,
                        "data":       {"patient_id": ""},
                        "created_by": user_id,
                        "user_role":  user_role,
                    }
                    # Try name search to suggest alternatives
                    suggestions = self._lookup_nearby_ids(prefilled_pid)
                    hint = ""
                    if suggestions:
                        hint = "\nDid you mean: " + ", ".join(suggestions)
                    return self._ask(
                        session_id, STAGE_PATIENT_ID,
                        f"Patient {prefilled_pid} not found in the system.{hint}\n\n"
                        f"Enter the correct patient ID (e.g. P-0001) or type the patient's name to search:"
                    )
                prefilled_pid = validated_patient["patient_id"]

            _ENCOUNTER_SESSIONS[session_id] = {
                "stage":      STAGE_ENC_TYPE if prefilled_pid else STAGE_PATIENT_ID,
                "data":       {
                    "patient_id":   prefilled_pid,
                    "patient_name": validated_patient.get("full_name", "") if validated_patient else "",
                },
                "created_by": user_id,
                "user_role":  user_role,
            }
            if prefilled_pid:
                pname = validated_patient.get("full_name", "") if validated_patient else ""
                return self._ask(session_id, STAGE_ENC_TYPE,
                    f"Creating encounter for {prefilled_pid}{' — ' + pname if pname else ''}.\n\n"
                    "Encounter type?\n  inpatient  /  outpatient  /  emergency")
            return self._ask(session_id, STAGE_PATIENT_ID,
                "New Clinical Encounter\n\nEnter patient ID (e.g. P-0001) or patient name to search:")


        session = _ENCOUNTER_SESSIONS[session_id]
        stage   = session["stage"]
        handlers = {
            STAGE_PATIENT_ID: self._h_patient,
            STAGE_ENC_TYPE:   self._h_type,
            STAGE_DEPARTMENT: self._h_dept,
            STAGE_PROVIDER:   self._h_provider,
            STAGE_COMPLAINT:  self._h_complaint,
            STAGE_DIAGNOSES:  self._h_diagnoses,
            STAGE_CONFIRM:    self._h_confirm,
        }
        if stage == STAGE_DONE:
            return self._success({"session_id": session_id}, "Encounter already recorded.")
        fn = handlers.get(stage)
        return fn(session_id, session, message) if fn else self._error(f"Unknown stage: {stage}")

    def _h_patient(self, sid, session, msg):
        """Validate patient by P-XXXX ID or name search."""
        m = re.search(r'P-\d+', msg.upper())
        if m:
            pid = m.group()
            patient = self._lookup_patient_by_id(pid)
            if patient is None:
                return self._ask(sid, STAGE_PATIENT_ID,
                    f"Patient ID {pid} not found in the system.\n"
                    "Please check the ID or enter the patient's full name to search.")
            session["data"]["patient_id"] = pid
            session["data"]["patient_name"] = patient.get("full_name", "")
        else:
            # Name search
            name = msg.strip()
            if len(name) < 2:
                return self._ask(sid, STAGE_PATIENT_ID,
                    "Enter a valid patient ID (e.g. P-0001) or at least 2 characters of the patient's name.")
            patients = self._lookup_patient_by_name(name)
            if not patients:
                return self._ask(sid, STAGE_PATIENT_ID,
                    f"No patients found matching '{name}'.\n"
                    "Try the exact patient ID (e.g. P-0001) or a different name spelling.")
            if len(patients) == 1:
                pid = patients[0]["patient_id"]
                session["data"]["patient_id"] = pid
                session["data"]["patient_name"] = patients[0].get("full_name", "")
            else:
                # Multiple matches — show list and ask them to pick
                options = "\n".join(
                    f"  {p['patient_id']} — {p.get('full_name', 'Unknown')}"
                    for p in patients[:8]
                )
                return self._ask(sid, STAGE_PATIENT_ID,
                    f"Multiple patients found for '{name}':\n{options}\n\n"
                    "Please enter the exact patient ID (e.g. P-0001).")

        pname = session["data"].get("patient_name", "")
        session["stage"] = STAGE_ENC_TYPE
        return self._ask(sid, STAGE_ENC_TYPE,
            f"Patient confirmed: {session['data']['patient_id']}{' — ' + pname if pname else ''}\n\n"
            "Encounter type?\n  inpatient  /  outpatient  /  emergency")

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
            del _ENCOUNTER_SESSIONS[sid]
            return self._success({"cancelled": True}, "Encounter creation cancelled.")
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
            session["stage"] = STAGE_DONE
            return self._success(
                {"encounter_id": enc["encounter_id"], "patient_id": d["patient_id"]},
                f"Encounter created!\n\n"
                f"Encounter ID : {enc['encounter_id']}\n"
                f"Patient      : {d['patient_id']}\n"
                f"Type         : {d['encounter_type']}\n"
                f"Department   : {d['facility_department'].upper()}\n"
                f"Status       : OPEN\n\n"
                f"Add procedure charges or close this encounter when clinical work is complete."
            )
        except Exception as e:
            return self._error(f"Encounter creation failed: {e}")

    # ── DB helpers ────────────────────────────────────────────────────────────

    def _lookup_patient_by_id(self, patient_id: str) -> Optional[dict]:
        """Return patient row or None. Never raises."""
        try:
            from app.services.supabase_client import get_supabase
            res = get_supabase().table("patients") \
                .select("patient_id, full_name") \
                .eq("patient_id", patient_id.strip().upper()) \
                .limit(1).execute()
            return res.data[0] if res.data else None
        except Exception as e:
            logger.error("[EncounterAgent] patient ID lookup failed: %s", e)
            return None

    def _lookup_patient_by_name(self, name: str) -> list:
        """Fuzzy name search — returns up to 8 matches. Never raises."""
        try:
            from app.services.supabase_client import get_supabase
            res = get_supabase().table("patients") \
                .select("patient_id, full_name") \
                .ilike("full_name", f"%{name}%") \
                .limit(8).execute()
            return res.data or []
        except Exception as e:
            logger.error("[EncounterAgent] patient name lookup failed: %s", e)
            return []

    def _lookup_nearby_ids(self, patient_id: str) -> list[str]:
        """
        Given a non-existent P-XXXX ID, return up to 3 real IDs nearby numerically.
        E.g. user typed P-1001 → suggest P-1000, P-1002, P-1003 if they exist.
        """
        try:
            m = re.search(r'\d+', patient_id)
            if not m:
                return []
            num = int(m.group())
            # Check a window of ±5 around the typed number
            candidates = [f"P-{n:04d}" for n in range(max(1, num - 3), num + 4) if n != num]
            from app.services.supabase_client import get_supabase
            sb = get_supabase()
            results = []
            for pid in candidates:
                r = sb.table("patients").select("patient_id, full_name").eq("patient_id", pid).limit(1).execute()
                if r.data:
                    row = r.data[0]
                    results.append(f"{row['patient_id']} ({row.get('full_name', '')})")
                if len(results) >= 3:
                    break
            return results
        except Exception as e:
            logger.error("[EncounterAgent] nearby ID lookup failed: %s", e)
            return []


    # ── Formatting helpers ────────────────────────────────────────────────────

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
