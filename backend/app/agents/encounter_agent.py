"""
Encounter Agent — Conversational clinical visit (encounter) management.

RBAC:
  Create encounter : doctor, nurse
  View encounter   : doctor, nurse, cmo, board
  Close encounter  : doctor only
  Add diagnoses    : doctor only

Wizard flow (always starts by asking for patient):
  Step 1  Patient name or ID
  Step 2  Encounter type (inpatient / outpatient / emergency)
  Step 3  Department
  Step 4  Attending provider (optional)
  Step 5  Chief complaint
  Step 6  ICD-10 diagnosis codes (optional)
  Step 7  Confirm → INSERT into encounters table
"""

import re
import uuid
import logging
from typing import Optional

from app.agents.base_agent import BaseAgent
from app.core.auth.rbac import HospitalRole

logger = logging.getLogger(__name__)

# In-memory session store (replace with Redis for multi-instance prod)
_ENCOUNTER_SESSIONS: dict[str, dict] = {}

# ── Stage constants ───────────────────────────────────────────────────────────
STAGE_PATIENT  = "patient"
STAGE_TYPE     = "enc_type"
STAGE_DEPT     = "department"
STAGE_PROVIDER = "provider"
STAGE_COMPLAINT = "complaint"
STAGE_DIAGNOSES = "diagnoses"
STAGE_CONFIRM  = "confirm"
STAGE_DONE     = "done"

VALID_TYPES = {"inpatient", "outpatient", "emergency"}
VALID_DEPTS = {"icu", "er", "general", "surgery", "radiology", "lab"}

CAN_CREATE   = {HospitalRole.DOCTOR.value, HospitalRole.NURSE.value}
CAN_VIEW     = {HospitalRole.DOCTOR.value, HospitalRole.NURSE.value,
                HospitalRole.CMO.value,    HospitalRole.BOARD.value}
CAN_CLOSE    = {HospitalRole.DOCTOR.value}
CAN_DIAGNOSE = {HospitalRole.DOCTOR.value}


class EncounterAgent(BaseAgent):
    def __init__(self):
        super().__init__(department="encounter", name="Encounter Agent")

    # ── Main router ──────────────────────────────────────────────────────────

    def handle(self, task: dict) -> dict:
        action    = task.get("action", "").lower().strip()
        context   = task.get("context", {})
        user_role = task.get("user_role", "")
        user_id   = task.get("user_id", "unknown")
        sid       = context.get("session_id", "")

        # ── Active wizard session: always continue it ────────────────────────
        if sid and sid in _ENCOUNTER_SESSIONS:
            if user_role not in CAN_CREATE:
                return self._error(
                    f"Access denied. Only doctors and nurses can create encounters."
                )
            return self._wizard(sid, context, user_role, user_id)

        # ── View / list encounters ───────────────────────────────────────────
        view_kws = ["show encounter", "list encounter", "get encounter",
                    "view encounter", "encounters for", "encounter history"]
        if any(k in action for k in view_kws):
            if user_role not in CAN_VIEW:
                return self._error(f"Access denied: {user_role} cannot view encounters.")
            return self._handle_view(action, context, user_role, user_id)

        # ── Close encounter ──────────────────────────────────────────────────
        if "close encounter" in action:
            if user_role not in CAN_CLOSE:
                return self._error("Only doctors can close encounters.")
            return self._handle_close(action, context)

        # ── Add diagnosis ────────────────────────────────────────────────────
        if "add diagnosis" in action or ("diagnosis" in action and "enc-" in action):
            if user_role not in CAN_DIAGNOSE:
                return self._error("Only doctors can add diagnoses.")
            return self._handle_add_diagnosis(action, context)

        # ── Encounter summary / invoice ──────────────────────────────────────
        if "summary" in action or ("invoice" in action and "enc-" in action):
            return self._handle_summary(action, context, user_role)

        # ── Direct ENC- lookup ───────────────────────────────────────────────
        if re.search(r'ENC-\d{8}-[A-Z0-9]+', action.upper()):
            if user_role not in CAN_VIEW:
                return self._error(f"Access denied: {user_role} cannot view encounters.")
            return self._handle_view(action, context, user_role, user_id)

        # ── Create encounter — ALWAYS start wizard from step 1 ───────────────
        create_kws = ["create encounter", "new encounter", "open encounter",
                      "start encounter", "add encounter", "encounter"]
        if any(k in action for k in create_kws):
            if user_role not in CAN_CREATE:
                return self._error(
                    f"Access denied. Only doctors and nurses can create encounters. "
                    f"Your role: {user_role}."
                )
            return self._start_wizard(context, user_id, user_role)

        return self._success(
            {"hint": "Say 'create encounter', 'show encounters for P-0001', or 'close encounter ENC-...'"},
            "Encounter Agent ready. Say 'create encounter' to start a new clinical visit record.",
        )

    # ── Wizard: start ────────────────────────────────────────────────────────

    def _start_wizard(self, context: dict, user_id: str, user_role: str) -> dict:
        """Always begin at Step 1: ask for patient name or ID."""
        sid = context.get("session_id") or str(uuid.uuid4())
        _ENCOUNTER_SESSIONS[sid] = {
            "stage":      STAGE_PATIENT,
            "data":       {},
            "created_by": user_id,
            "user_role":  user_role,
        }
        return self._ask(
            sid, STAGE_PATIENT,
            "New Clinical Encounter\n\n"
            "Step 1 of 6: Patient\n"
            "Enter the patient's name or ID (e.g. P-0001) to search:"
        )

    # ── Wizard: continue ─────────────────────────────────────────────────────

    def _wizard(self, sid: str, context: dict, user_role: str, user_id: str) -> dict:
        """Route incoming message to the correct stage handler."""
        session = _ENCOUNTER_SESSIONS[sid]
        stage   = session["stage"]
        message = context.get("message", "").strip()

        if stage == STAGE_DONE:
            return self._success({"session_id": sid}, "This encounter is already recorded.")

        handlers = {
            STAGE_PATIENT:   self._s_patient,
            STAGE_TYPE:      self._s_type,
            STAGE_DEPT:      self._s_dept,
            STAGE_PROVIDER:  self._s_provider,
            STAGE_COMPLAINT: self._s_complaint,
            STAGE_DIAGNOSES: self._s_diagnoses,
            STAGE_CONFIRM:   self._s_confirm,
        }
        fn = handlers.get(stage)
        if not fn:
            return self._error(f"Unknown stage: {stage}")
        return fn(sid, session, message)

    # ── Stage handlers ────────────────────────────────────────────────────────

    def _s_patient(self, sid, session, msg):
        """Step 1: resolve patient by ID or name."""
        m = re.search(r'P-\d+', msg.upper())
        if m:
            pid = m.group()
            patient = self._lookup_patient_by_id(pid)
            if patient is None:
                nearby = self._lookup_nearby_ids(pid)
                hint = ("\nDid you mean: " + ", ".join(nearby)) if nearby else ""
                return self._ask(sid, STAGE_PATIENT,
                    f"Patient {pid} not found.{hint}\n\n"
                    "Enter the patient's name or a valid patient ID to search:")
            session["data"]["patient_id"]   = patient["patient_id"]
            session["data"]["patient_name"] = patient.get("full_name", "")
        else:
            name = msg.strip()
            if len(name) < 2:
                return self._ask(sid, STAGE_PATIENT,
                    "Enter at least 2 characters of the patient's name, or their ID (e.g. P-0001):")
            patients = self._lookup_patient_by_name(name)
            if not patients:
                return self._ask(sid, STAGE_PATIENT,
                    f"No patients found matching '{name}'.\n"
                    "Try a different spelling or their patient ID (e.g. P-0001):")
            if len(patients) == 1:
                session["data"]["patient_id"]   = patients[0]["patient_id"]
                session["data"]["patient_name"] = patients[0].get("full_name", "")
            else:
                options = "\n".join(
                    f"  {p['patient_id']} — {p.get('full_name', 'Unknown')}"
                    for p in patients[:8]
                )
                return self._ask(sid, STAGE_PATIENT,
                    f"Multiple patients found for '{name}':\n{options}\n\n"
                    "Enter the exact patient ID (e.g. P-0001):")

        pid   = session["data"]["patient_id"]
        pname = session["data"].get("patient_name", "")
        session["stage"] = STAGE_TYPE
        return self._ask(sid, STAGE_TYPE,
            f"Patient: {pid}{' — ' + pname if pname else ''}\n\n"
            "Step 2 of 6: Encounter Type\n"
            "Is this incoming (inpatient) or outgoing (outpatient), or emergency?\n"
            "  inpatient  /  outpatient  /  emergency")

    def _s_type(self, sid, session, msg):
        """Step 2: encounter type."""
        # Accept common aliases
        aliases = {
            "in": "inpatient", "incoming": "inpatient", "admitted": "inpatient",
            "out": "outpatient", "outgoing": "outpatient", "visit": "outpatient",
            "em": "emergency", "emerg": "emergency", "urgent": "emergency",
        }
        t = aliases.get(msg.lower(), msg.strip().lower())
        if t not in VALID_TYPES:
            return self._ask(sid, STAGE_TYPE,
                "Please choose: inpatient  /  outpatient  /  emergency\n"
                "(You can also type 'incoming' or 'outgoing')")
        session["data"]["encounter_type"] = t
        session["stage"] = STAGE_DEPT
        return self._ask(sid, STAGE_DEPT,
            f"Encounter type: {t.upper()}\n\n"
            "Step 3 of 6: Department\n"
            "  icu  /  er  /  general  /  surgery  /  radiology  /  lab")

    def _s_dept(self, sid, session, msg):
        """Step 3: department."""
        aliases = {"emergency": "er", "emergency room": "er",
                   "intensive care": "icu", "general ward": "general", "ward": "general"}
        d = aliases.get(msg.lower(), msg.strip().lower())
        if d not in VALID_DEPTS:
            return self._ask(sid, STAGE_DEPT,
                "Valid departments: icu / er / general / surgery / radiology / lab")
        session["data"]["facility_department"] = d
        session["stage"] = STAGE_PROVIDER
        return self._ask(sid, STAGE_PROVIDER,
            f"Department: {d.upper()}\n\n"
            "Step 4 of 6: Attending Provider\n"
            "Enter provider name or staff ID (or type 'skip' to leave unassigned):")

    def _s_provider(self, sid, session, msg):
        """Step 4: attending provider (optional)."""
        v = msg.strip()
        session["data"]["provider_name"] = "" if v.lower() in ("skip", "none", "-") else v
        session["stage"] = STAGE_COMPLAINT
        return self._ask(sid, STAGE_COMPLAINT,
            "Step 5 of 6: Chief Complaint\n"
            "What is the reason for this visit or admission?")

    def _s_complaint(self, sid, session, msg):
        """Step 5: chief complaint."""
        if len(msg.strip()) < 3:
            return self._ask(sid, STAGE_COMPLAINT,
                "Please describe the chief complaint or reason for the visit:")
        session["data"]["chief_complaint"] = msg.strip()
        session["stage"] = STAGE_DIAGNOSES
        return self._ask(sid, STAGE_DIAGNOSES,
            "Step 6 of 6: Diagnosis Codes (Optional)\n"
            "Enter ICD-10 codes separated by commas (e.g. J18.9, I10)\n"
            "Or type 'none' to skip:")

    def _s_diagnoses(self, sid, session, msg):
        """Step 6: ICD-10 codes (optional)."""
        if msg.strip().lower() in ("none", "skip", "-", "n/a"):
            codes = []
        else:
            codes = re.findall(r'[A-Za-z]\d{2}(?:\.\d+)?', msg.upper())
        session["data"]["diagnosis_codes"] = codes
        session["stage"] = STAGE_CONFIRM
        d = session["data"]
        pid   = d["patient_id"]
        pname = d.get("patient_name", "")
        return self._ask(sid, STAGE_CONFIRM,
            "Encounter Summary\n\n"
            f"Patient    : {pid}{' — ' + pname if pname else ''}\n"
            f"Type       : {d['encounter_type'].upper()}\n"
            f"Department : {d['facility_department'].upper()}\n"
            f"Provider   : {d.get('provider_name') or 'Not assigned'}\n"
            f"Complaint  : {d['chief_complaint']}\n"
            f"Diagnoses  : {', '.join(codes) if codes else 'None'}\n\n"
            "Type 'yes' to confirm and create the encounter, or 'no' to cancel.")

    def _s_confirm(self, sid, session, msg):
        """Final step: write to DB."""
        if msg.strip().lower() not in ("yes", "y", "confirm", "ok"):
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
            pid   = d["patient_id"]
            pname = d.get("patient_name", "")
            return self._success(
                {"encounter_id": enc["encounter_id"], "patient_id": pid},
                f"Encounter created successfully!\n\n"
                f"Encounter ID : {enc['encounter_id']}\n"
                f"Patient      : {pid}{' — ' + pname if pname else ''}\n"
                f"Type         : {d['encounter_type'].upper()}\n"
                f"Department   : {d['facility_department'].upper()}\n"
                f"Status       : OPEN\n\n"
                f"You can now add procedure charges or close this encounter "
                f"when clinical work is complete."
            )
        except Exception as e:
            logger.error("[EncounterAgent] create_encounter failed: %s", e)
            return self._error(f"Encounter creation failed: {e}")

    # ── Non-wizard handlers ───────────────────────────────────────────────────

    def _handle_view(self, action: str, context: dict,
                     user_role: str = "", user_id: str = "unknown") -> dict:
        from app.services.encounter_service import EncounterService
        svc = EncounterService()

        # Direct ENC-XXXX lookup
        enc_match = re.search(r'ENC-\d{8}-[A-Z0-9]+', action.upper())
        if enc_match:
            enc = svc.get_encounter(enc_match.group())
            if not enc:
                return self._error(f"Encounter {enc_match.group()} not found.")
            return self._success({"encounter": enc}, self._fmt(enc))

        # Patient ID lookup
        pat_match = re.search(r'P-\d+', action.upper())
        pid = pat_match.group() if pat_match else context.get("patient_id")
        if not pid:
            return self._error("Specify a patient ID (e.g. P-0001) or encounter ID (ENC-...).")

        encs = svc.get_patient_encounters(pid)
        if not encs:
            # No encounters yet — auto-start creation wizard if authorised
            if user_role not in CAN_CREATE:
                return self._success(
                    {"encounters": [], "patient_id": pid},
                    f"No encounters found for patient {pid}."
                )
            patient = self._lookup_patient_by_id(pid)
            if patient is None:
                return self._error(f"Patient {pid} not found in the system.")
            sid = context.get("session_id") or str(uuid.uuid4())
            _ENCOUNTER_SESSIONS[sid] = {
                "stage":      STAGE_TYPE,
                "data":       {
                    "patient_id":   pid,
                    "patient_name": patient.get("full_name", ""),
                },
                "created_by": user_id,
                "user_role":  user_role,
            }
            pname = patient.get("full_name", "")
            return self._ask(sid, STAGE_TYPE,
                f"No encounters found for {pid}{' — ' + pname if pname else ''}.\n\n"
                "Starting a new encounter.\n\n"
                "Step 2 of 6: Encounter Type\n"
                "  inpatient  /  outpatient  /  emergency")

        msg = f"Found {len(encs)} encounter(s) for {pid}:\n"
        for e in encs[:5]:
            msg += (f"  {e['encounter_id']} | {e['status'].upper()} | "
                    f"{e['encounter_type']} | {e['facility_department'].upper()} | "
                    f"{e['encounter_date'][:10]}\n")
        return self._success({"encounters": encs}, msg)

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
        codes  = re.findall(r'\b[A-Z]\d{2}(?:\.\d+)?\b', action.upper())
        if not enc_id:
            return self._error("Specify the encounter ID.")
        if not codes:
            return self._error("Provide at least one ICD-10 code (e.g. J18.9).")
        try:
            svc.add_diagnosis(enc_id, codes)
            return self._success(
                {"encounter_id": enc_id, "added": codes},
                f"Diagnosis codes {', '.join(codes)} added to {enc_id}."
            )
        except ValueError as e:
            return self._error(str(e))

    def _handle_summary(self, action: str, context: dict, user_role: str) -> dict:
        if user_role not in CAN_VIEW:
            return self._error("Access denied.")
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
        """Fuzzy name search — up to 8 matches. Never raises."""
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
        """Suggest nearby real patient IDs when the typed one doesn't exist."""
        try:
            m = re.search(r'\d+', patient_id)
            if not m:
                return []
            num = int(m.group())
            candidates = [f"P-{n:04d}" for n in range(max(1, num - 3), num + 4) if n != num]
            from app.services.supabase_client import get_supabase
            sb = get_supabase()
            results = []
            for pid in candidates:
                r = sb.table("patients").select("patient_id, full_name") \
                    .eq("patient_id", pid).limit(1).execute()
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
            f"Encounter  : {enc['encounter_id']}\n"
            f"Patient    : {enc['patient_id']}\n"
            f"Status     : {enc['status'].upper()}\n"
            f"Type       : {enc['encounter_type']}\n"
            f"Department : {enc['facility_department'].upper()}\n"
            f"Provider   : {enc.get('provider_name') or 'Not assigned'}\n"
            f"Complaint  : {enc['chief_complaint']}\n"
            f"Diagnoses  : {', '.join(enc.get('diagnosis_codes') or []) or 'None'}\n"
            f"Date       : {enc['encounter_date'][:10]}"
        )

    def _ask(self, session_id: str, stage: str, question: str) -> dict:
        self._tasks_handled += 1
        return {
            "status":     "conversation",
            "department": self.department,
            "session_id": session_id,
            "stage":      stage,
            "message":    question,
            "result":     {},
            "alerts":     [],
        }


# Singleton
encounter_agent = EncounterAgent()
