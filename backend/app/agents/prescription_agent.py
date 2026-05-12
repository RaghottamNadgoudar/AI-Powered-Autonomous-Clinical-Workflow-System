"""
Prescription Agent — Conversational prescription generation wizard.

RBAC:
  Generate prescription : doctor, cmo
  View prescriptions    : doctor, nurse, cmo, board, admin

Wizard stages (per prescription session):
  1. medicines  — ask for medicine name (or 'done' to finish)
  2. dosage     — ask for dosage (e.g. 500mg, 10ml)
  3. cycle      — ask for frequency (e.g. twice a day, thrice a day, at night)
  4. duration   — ask for how many days
  5. with_food  — ask: before/after/with meals or at any time?
  6. more       — ask if they want to add another medicine
  7. notes      — ask for special instructions (or 'none')
  8. confirm    — show full summary and ask to confirm
  9. done       — save and generate prescription record
"""

import uuid
import logging
from datetime import datetime, timezone

from app.agents.base_agent import BaseAgent
from app.core.auth.rbac import HospitalRole
from app.services.wizard_session_store import WizardSessionStore
from app.core.llm.agent_llm import parse_agent_action

logger = logging.getLogger(__name__)

# File-backed session store — survives uvicorn --reload
_PRESCRIPTION_SESSIONS = WizardSessionStore("prescription")

# ── RBAC ──────────────────────────────────────────────────────────────────────
CAN_GENERATE = {HospitalRole.DOCTOR.value, HospitalRole.CMO.value}
CAN_VIEW     = {
    HospitalRole.DOCTOR.value, HospitalRole.CMO.value,
    HospitalRole.NURSE.value, HospitalRole.BOARD.value,
    HospitalRole.ADMIN.value,
}

# ── Wizard stages ──────────────────────────────────────────────────────────────
STAGE_MEDICINE  = "medicine"
STAGE_DOSAGE    = "dosage"
STAGE_CYCLE     = "cycle"
STAGE_DURATION  = "duration"
STAGE_WITH_FOOD = "with_food"
STAGE_MORE      = "more"
STAGE_NOTES     = "notes"
STAGE_CONFIRM   = "confirm"
STAGE_DONE      = "done"

# Common frequency shortcuts for user-friendly input
CYCLE_ALIASES = {
    "once": "once a day (OD)",
    "1": "once a day (OD)",
    "od": "once a day (OD)",
    "twice": "twice a day (BD)",
    "2": "twice a day (BD)",
    "bd": "twice a day (BD)",
    "thrice": "thrice a day (TDS)",
    "3": "thrice a day (TDS)",
    "tds": "thrice a day (TDS)",
    "four": "four times a day (QID)",
    "4": "four times a day (QID)",
    "qid": "four times a day (QID)",
    "sos": "as needed (SOS)",
    "as needed": "as needed (SOS)",
    "prn": "as needed (SOS)",
    "night": "at bedtime (HS)",
    "bedtime": "at bedtime (HS)",
    "hs": "at bedtime (HS)",
    "morning": "every morning",
    "weekly": "once a week",
}

WITH_FOOD_ALIASES = {
    "before": "before meals",
    "bf": "before meals",
    "after": "after meals",
    "af": "after meals",
    "with": "with meals",
    "wf": "with meals",
    "any": "at any time",
    "empty": "on empty stomach",
    "stomach": "on empty stomach",
}


def _normalize_cycle(text: str) -> str:
    t = text.strip().lower()
    return CYCLE_ALIASES.get(t, text.strip())


def _normalize_food(text: str) -> str:
    t = text.strip().lower()
    return WITH_FOOD_ALIASES.get(t, text.strip())


def _generate_rx_id() -> str:
    now = datetime.now(timezone.utc)
    return f"RX-{now.strftime('%Y%m%d')}-{uuid.uuid4().hex[:4].upper()}"


def _format_medicines(medicines: list[dict]) -> str:
    if not medicines:
        return "  (no medicines added)"
    lines = []
    for i, m in enumerate(medicines, 1):
        lines.append(
            f"  {i}. {m['name']} — {m['dosage']}, {m['cycle']}, "
            f"for {m['duration']}, {m['with_food']}"
        )
    return "\n".join(lines)


class PrescriptionAgent(BaseAgent):
    """
    Conversational prescription generation agent.
    Guides the doctor through adding medicines one-by-one,
    then generates a prescription record.
    """

    def __init__(self):
        super().__init__(department="prescription", name="Prescription Agent")

    def handle(self, task: dict) -> dict:
        action      = (task.get("action") or "").strip()
        context     = task.get("context") or {}
        user_role   = task.get("user_role", "")
        user_id     = task.get("user_id", "unknown")
        user_dept   = task.get("user_department", "")
        session_id  = context.get("session_id", "")

        # ── If wizard session already active, continue it directly ─────────────
        if session_id and session_id in _PRESCRIPTION_SESSIONS:
            session = _PRESCRIPTION_SESSIONS[session_id]
            message = (context.get("message") or action).strip()
            return self._advance_wizard(session_id, session, message)

        # ── Use LLM to understand intent + extract entities + verify RBAC ──────
        parsed = parse_agent_action(
            action           = action,
            user_role        = user_role,
            user_department  = user_dept,
            agent_name       = "PrescriptionAgent",
            available_intents = [
                {"name": "generate", "description": "Create / generate / write a new prescription for a patient"},
                {"name": "view",     "description": "View / show / list existing prescriptions for a patient or by prescription ID"},
            ],
            rbac_rules = [
                {"intent": "generate", "allowed_roles": list(CAN_GENERATE)},
                {"intent": "view",     "allowed_roles": list(CAN_VIEW)},
            ],
        )

        intent      = parsed["intent"]
        entities    = parsed.get("entities", {})
        rbac_ok     = parsed.get("rbac_allowed", False)
        rbac_reason = parsed.get("rbac_reason", "")

        # RBAC denied
        if not rbac_ok:
            return self._error(f"Access denied: {rbac_reason}")

        if intent == "generate":
            return self._start_or_continue(context, user_id, user_role, entities)

        if intent == "view":
            return self._handle_view(entities, context)

        # Unknown intent — give a helpful hint
        return self._success(
            {"hint": "Say 'generate prescription for P-1001' or 'show prescriptions for P-1001'."},
            "I can help with prescriptions. Try: 'generate prescription for P-1001' or "
            "'show prescriptions for P-1001'."
        )

    # ── Wizard entry / continuation ───────────────────────────────────────────

    def _start_or_continue(self, context: dict, user_id: str, user_role: str, entities: dict) -> dict:
        """Start a new prescription wizard using LLM-extracted entities."""
        session_id = context.get("session_id")
        message    = (context.get("message") or "").strip()

        # Continue existing session if somehow we got here with one
        if session_id and session_id in _PRESCRIPTION_SESSIONS:
            session = _PRESCRIPTION_SESSIONS[session_id]
            return self._advance_wizard(session_id, session, message)

        # Use LLM-extracted entities
        patient_id   = entities.get("patient_id") or context.get("patient_id", "")
        encounter_id = entities.get("encounter_id") or context.get("encounter_id", "")

        if not patient_id:
            return self._error(
                "Please specify a patient ID. Example: 'generate prescription for P-1001'"
            )

        # Init session
        sid = str(uuid.uuid4())
        session = {
            "patient_id":   patient_id.upper(),
            "encounter_id": encounter_id.upper() if encounter_id else "",
            "doctor_id":    user_id,
            "stage":        STAGE_MEDICINE,
            "medicines":    [],
            "_current_med": {},
            "notes":        "",
            "created_at":   datetime.now(timezone.utc).isoformat(),
        }
        _PRESCRIPTION_SESSIONS[sid] = session
        return self._ask_medicine(sid, patient_id.upper(), is_first=True)

    def _advance_wizard(self, sid: str, session: dict, message: str) -> dict:
        stage = session.get("stage", STAGE_MEDICINE)
        msg   = message.lower().strip()

        # ── Cancel at any stage ────────────────────────────────────────────────
        if msg in ("cancel", "stop", "quit", "abort"):
            del _PRESCRIPTION_SESSIONS[sid]
            return self._success(
                {"status": "cancelled"},
                "Prescription cancelled. No record was created."
            )

        # ── Stage handlers ─────────────────────────────────────────────────────
        if stage == STAGE_MEDICINE:
            if msg in ("done", "finish", "no more", "that's all", "end"):
                if not session["medicines"]:
                    return self._conversation(
                        sid, STAGE_MEDICINE,
                        "You haven't added any medicines yet. "
                        "Please enter the first medicine name, or type 'cancel' to abort."
                    )
                # Move to notes
                session["stage"] = STAGE_NOTES
                _PRESCRIPTION_SESSIONS[sid] = session
                return self._conversation(
                    sid, STAGE_NOTES,
                    "Any special instructions or notes for the patient? "
                    "(e.g. 'Avoid alcohol', 'Monitor BP daily') — or type 'none' to skip:"
                )
            session["_current_med"] = {"name": message.strip()}
            session["stage"] = STAGE_DOSAGE
            _PRESCRIPTION_SESSIONS[sid] = session
            return self._conversation(
                sid, STAGE_DOSAGE,
                f"💊 *{message.strip()}* — What is the dosage?\n"
                f"  (e.g. 500mg, 10ml, 1 tablet, 2 drops)"
            )

        if stage == STAGE_DOSAGE:
            session["_current_med"]["dosage"] = message.strip()
            session["stage"] = STAGE_CYCLE
            _PRESCRIPTION_SESSIONS[sid] = session
            return self._conversation(
                sid, STAGE_CYCLE,
                "How often should it be taken?\n"
                "  Options: once / twice / thrice / four times / at bedtime / as needed\n"
                "  (or type the full instruction, e.g. 'every 8 hours')"
            )

        if stage == STAGE_CYCLE:
            session["_current_med"]["cycle"] = _normalize_cycle(message)
            session["stage"] = STAGE_DURATION
            _PRESCRIPTION_SESSIONS[sid] = session
            return self._conversation(
                sid, STAGE_DURATION,
                "For how many days?\n"
                "  (e.g. 5, 7, 10 — type the number of days)"
            )

        if stage == STAGE_DURATION:
            # Accept "5", "5 days", "one week" etc.
            duration_text = message.strip()
            if duration_text.isdigit():
                duration_text = f"{duration_text} days"
            session["_current_med"]["duration"] = duration_text
            session["stage"] = STAGE_WITH_FOOD
            _PRESCRIPTION_SESSIONS[sid] = session
            return self._conversation(
                sid, STAGE_WITH_FOOD,
                "Take with food? Options:\n"
                "  before / after / with meals / on empty stomach / any time"
            )

        if stage == STAGE_WITH_FOOD:
            session["_current_med"]["with_food"] = _normalize_food(message)
            # Finalize this medicine
            session["medicines"].append(session.pop("_current_med", {}))
            med_count = len(session["medicines"])
            session["stage"] = STAGE_MORE
            _PRESCRIPTION_SESSIONS[sid] = session
            return self._conversation(
                sid, STAGE_MORE,
                f"✅ Medicine {med_count} added.\n\n"
                f"Current list:\n{_format_medicines(session['medicines'])}\n\n"
                "Add another medicine? (type the medicine name) — or type 'done' to proceed:"
            )

        if stage == STAGE_MORE:
            # Re-use medicine stage logic
            if msg in ("done", "finish", "no", "no more", "that's all", "end", "n"):
                session["stage"] = STAGE_NOTES
                _PRESCRIPTION_SESSIONS[sid] = session
                return self._conversation(
                    sid, STAGE_NOTES,
                    "Any special instructions or notes for the patient?\n"
                    "(e.g. 'Avoid alcohol', 'Monitor BP daily') — or type 'none' to skip:"
                )
            # Treat input as new medicine name
            session["_current_med"] = {"name": message.strip()}
            session["stage"] = STAGE_DOSAGE
            _PRESCRIPTION_SESSIONS[sid] = session
            return self._conversation(
                sid, STAGE_DOSAGE,
                f"💊 *{message.strip()}* — What is the dosage?\n"
                f"  (e.g. 500mg, 10ml, 1 tablet)"
            )

        if stage == STAGE_NOTES:
            session["notes"] = "" if msg == "none" else message.strip()
            session["stage"] = STAGE_CONFIRM
            _PRESCRIPTION_SESSIONS[sid] = session
            pid = session["patient_id"]
            eid = session.get("encounter_id", "—")
            meds = _format_medicines(session["medicines"])
            notes_display = session["notes"] or "(none)"
            return self._conversation(
                sid, STAGE_CONFIRM,
                f"📋 *Prescription Summary*\n"
                f"  Patient    : {pid}\n"
                f"  Encounter  : {eid}\n"
                f"  Medicines  :\n{meds}\n"
                f"  Notes      : {notes_display}\n\n"
                "Type 'confirm' to generate the prescription, or 'cancel' to discard:"
            )

        if stage == STAGE_CONFIRM:
            if msg in ("confirm", "yes", "ok", "generate", "save", "done"):
                return self._finalize(sid, session)
            if msg in ("cancel", "no", "discard"):
                del _PRESCRIPTION_SESSIONS[sid]
                return self._success({"status": "cancelled"}, "Prescription discarded.")
            return self._conversation(
                sid, STAGE_CONFIRM,
                "Type 'confirm' to generate the prescription, or 'cancel' to discard."
            )

        return self._error(f"Unknown wizard stage: {stage}. Type 'cancel' to restart.")

    # ── Finalization ──────────────────────────────────────────────────────────

    def _finalize(self, sid: str, session: dict) -> dict:
        rx_id = _generate_rx_id()
        pid   = session["patient_id"]
        eid   = session.get("encounter_id", "")
        meds  = session["medicines"]
        notes = session["notes"]

        # Try to persist to Supabase (non-fatal if table doesn't exist yet)
        try:
            from app.services.supabase_client import get_supabase
            sb = get_supabase()
            sb.table("prescriptions").insert({
                "prescription_id": rx_id,
                "patient_id":      pid,
                "encounter_id":    eid or None,
                "doctor_id":       session.get("doctor_id"),
                "medicines":       meds,
                "notes":           notes,
                "status":          "active",
                "created_at":      datetime.now(timezone.utc).isoformat(),
            }).execute()
        except Exception as e:
            logger.warning(f"[PrescriptionAgent] Could not persist to DB (non-fatal): {e}")

        # Clean up session
        try:
            del _PRESCRIPTION_SESSIONS[sid]
        except Exception:
            pass

        meds_formatted = _format_medicines(meds)
        pdf_url = f"http://localhost:8000/api/prescriptions/{rx_id}/pdf"
        return self._success(
            {
                "prescription_id": rx_id,
                "patient_id":      pid,
                "encounter_id":    eid,
                "medicines":       meds,
                "notes":           notes,
                "pdf_url":         pdf_url,
            },
            f"✅ Prescription generated!\n\n"
            f"  ID         : {rx_id}\n"
            f"  Patient    : {pid}\n"
            f"  Medicines  :\n{meds_formatted}\n"
            f"  Notes      : {notes or '(none)'}\n\n"
            f"[📥 Download PDF]({pdf_url})"
        )

    # ── View ──────────────────────────────────────────────────────────────────

    def _handle_view(self, entities: dict, context: dict) -> dict:
        """View prescriptions using LLM-extracted entities."""
        pid = entities.get("patient_id") or context.get("patient_id")
        rid = entities.get("prescription_id") or context.get("prescription_id")

        try:
            from app.services.supabase_client import get_supabase
            sb = get_supabase()

            if rid:
                rows = sb.table("prescriptions").select("*").eq("prescription_id", rid).execute().data
            elif pid:
                rows = sb.table("prescriptions").select("*").eq("patient_id", pid).order("created_at", desc=True).limit(10).execute().data
            else:
                return self._error("Please specify a patient ID or prescription ID.")

            if not rows:
                return self._success({"prescriptions": []}, "No prescriptions found.")

            lines = []
            for rx in rows:
                lines.append(
                    f"RX: {rx['prescription_id']}  |  "
                    f"Patient: {rx['patient_id']}  |  "
                    f"Date: {rx['created_at'][:10]}  |  "
                    f"Medicines: {len(rx.get('medicines', []))}"
                )
            return self._success({"prescriptions": rows}, "\n".join(lines))

        except Exception as e:
            return self._error(f"Could not retrieve prescriptions: {e}")

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _ask_medicine(self, sid: str, patient_id: str, is_first: bool = False) -> dict:
        prompt = (
            f"Starting prescription for patient {patient_id}.\n\n"
            if is_first else ""
        )
        return self._conversation(
            sid, STAGE_MEDICINE,
            prompt + "Enter the first medicine name:\n"
            "(Type 'done' when you have added all medicines, 'cancel' to abort)"
        )

    def _conversation(self, sid: str, stage: str, question: str) -> dict:
        """Return a conversation-status response that keeps the wizard alive."""
        return {
            "status":     "conversation",
            "stage":      stage,
            "session_id": sid,
            "message":    question,
            "question":   question,
        }


# Singleton
prescription_agent = PrescriptionAgent()
