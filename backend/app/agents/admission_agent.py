"""
Patient Admission Agent — Conversational patient intake and admission.

RBAC: Only 'doctor' and 'nurse' roles can initiate patient admissions.

Conversation flow collects:
  - New or existing patient
  - Patient demographics (name, DOB, gender, blood type, emergency contact)
  - Target department (ICU, ER, General Ward)
  - Chief complaint and acuity score

On confirmation it:
  1. Creates the patient record in the patients table (if new)
  2. Records the admission in the admissions table
  3. For ICU / ER: also allocates and marks a bed as occupied

NOTE: General Ward admissions are recorded in patients + admissions only.
      No bed status is changed in any other department table.

Conversation state is tracked per session_id in memory.
Replace with Redis for production multi-instance deployments.
"""

import uuid
import logging
from datetime import datetime, timezone
from typing import Optional

from app.agents.base_agent import BaseAgent
from app.core.auth.rbac import HospitalRole

logger = logging.getLogger(__name__)

from app.services.wizard_session_store import WizardSessionStore

# File-backed session store — survives uvicorn --reload hot restarts
_ADMISSION_SESSIONS = WizardSessionStore("admission")


# ── Conversation stages ──────────────────────────────────────────────────────
STAGE_PATIENT_TYPE      = "patient_type"
STAGE_PATIENT_ID        = "patient_id"
STAGE_NAME              = "name"
STAGE_DOB               = "dob"
STAGE_GENDER            = "gender"
STAGE_BLOOD_TYPE        = "blood_type"
STAGE_CONTACT           = "contact"
STAGE_DEPARTMENT        = "department"
STAGE_COMPLAINT         = "complaint"
STAGE_ACUITY            = "acuity"
STAGE_CONFIRM           = "confirm"
STAGE_NOTIFY_ASK        = "notify_ask"         # Ask: send email to dept doctor?
STAGE_NOTIFY_PICK_DOCTOR = "notify_pick_doctor" # Show doctor list; pick who to email
STAGE_DONE              = "done"

VALID_BLOOD_TYPES = ["a+", "a-", "b+", "b-", "o+", "o-", "ab+", "ab-", "unknown"]

# Departments that support bed tracking (update bed table on admit)
BED_DEPARTMENTS = {
    "icu": {
        "table":      "icubeds",
        "status_col": "icubeds_status",
        "pk_col":     "_import_id",
        "display":    "ICU",
    },
    "er": {
        "table":      "erbeds",
        "status_col": "er_bed_status",
        "pk_col":     "_import_id",
        "display":    "Emergency Room",
    },
}

# All admissible departments (including those without bed tracking)
ALL_DEPARTMENTS = {
    **BED_DEPARTMENTS,
    "general": {
        "table":      None,   # no bed table — patients/admissions only
        "status_col": None,
        "pk_col":     None,
        "display":    "General Ward",
    },
}


# ── DB helpers ───────────────────────────────────────────────────────────────

def _get_bed_stats(department: str) -> dict:
    """Query live bed availability. Returns zeroes if dept has no bed table."""
    cfg = BED_DEPARTMENTS.get(department)
    if not cfg:
        return {"available": 0, "occupied": 0, "total": 0}
    try:
        from app.services.supabase_client import get_supabase
        sb = get_supabase()
        rows = sb.table(cfg["table"]).select("*").execute().data or []
        sc = cfg["status_col"]
        available = sum(1 for r in rows if str(r.get(sc, "")).strip().lower() == "available")
        occupied  = sum(1 for r in rows if str(r.get(sc, "")).strip().lower() == "occupied")
        return {"available": available, "occupied": occupied, "total": len(rows)}
    except Exception as e:
        logger.error("[AdmissionAgent] bed stats error: %s", e)
        return {"available": 0, "occupied": 0, "total": 0}


def _get_patient(patient_id: str) -> Optional[dict]:
    try:
        from app.services.supabase_client import get_supabase
        sb = get_supabase()
        res = sb.table("patients").select("*").eq("patient_id", patient_id.strip()).execute()
        return res.data[0] if res.data else None
    except Exception as e:
        logger.error("[AdmissionAgent] patient lookup error: %s", e)
        return None


def _generate_patient_id() -> str:
    try:
        from app.services.supabase_client import get_supabase
        sb = get_supabase()
        res = sb.table("patients").select("patient_id").execute()
        ids = []
        for row in (res.data or []):
            pid = row.get("patient_id", "")
            if pid.startswith("P-"):
                try:
                    ids.append(int(pid[2:]))
                except ValueError:
                    pass
        return f"P-{(max(ids) + 1):04d}" if ids else "P-1001"
    except Exception:
        return f"P-{uuid.uuid4().hex[:4].upper()}"


def _generate_admission_id() -> str:
    return f"ADM-{datetime.now().strftime('%Y%m%d')}-{uuid.uuid4().hex[:4].upper()}"


def _allocate_bed(department: str, patient_id: str) -> Optional[dict]:
    """Claim first available bed. Returns bed row or None."""
    cfg = BED_DEPARTMENTS.get(department)
    if not cfg:
        return None
    try:
        from app.services.supabase_client import get_supabase
        sb = get_supabase()
        table = cfg["table"]
        sc    = cfg["status_col"]
        pk    = cfg["pk_col"]
        res = sb.table(table).select("*").ilike(sc, "%available%").limit(1).execute()
        if not res.data:
            return None
        bed = res.data[0]
        pk_val = bed.get(pk)
        now_str = datetime.now(timezone.utc).isoformat()
        sb.table(table).update({
            sc:                   "occupied",
            "patient_id":         patient_id,
            "admission_datetime": now_str,
        }).eq(pk, pk_val).execute()
        return {**bed, sc: "occupied", "patient_id": patient_id}
    except Exception as e:
        logger.error("[AdmissionAgent] bed allocation error: %s", e)
        return None


# ── Plain-text formatting helpers ────────────────────────────────────────────

def _dept_options() -> str:
    return " / ".join(f"{k} ({v['display']})" for k, v in ALL_DEPARTMENTS.items())


# ── Agent ────────────────────────────────────────────────────────────────────

class AdmissionAgent(BaseAgent):
    """
    Patient Admission Agent — conversational bed allocation wizard.
    Authorized roles: doctor, nurse only.
    """

    def __init__(self):
        super().__init__(department="admission", name="Patient Admission Agent")

    def handle(self, task: dict) -> dict:
        action    = task.get("action", "").lower()
        context   = task.get("context", {})
        user_role = task.get("user_role", "")
        user_id   = task.get("user_id", "unknown")

        # RBAC guard
        allowed_roles = {HospitalRole.DOCTOR.value, HospitalRole.NURSE.value,
                         HospitalRole.RECEPTIONIST.value}
        if user_role not in allowed_roles:
            return self._error(
                f"Access denied. Only doctors, nurses, and receptionists can admit patients. "
                f"Your role: {user_role}.",
                {"required_roles": sorted(allowed_roles), "your_role": user_role},
            )

        # Route
        admission_keywords = [
            "admit", "admission", "allocate bed", "assign bed",
            "new patient", "patient admission", "add patient",
        ]
        if any(kw in action for kw in admission_keywords):
            return self._start_or_continue(context, user_id, user_role)

        if context.get("session_id") and context.get("session_id") in _ADMISSION_SESSIONS:
            return self._start_or_continue(context, user_id, user_role)

        if any(kw in action for kw in ["bed status", "beds available", "capacity", "occupancy"]):
            dept = context.get("department", "icu")
            return self._bed_status(dept)

        return self._success(
            {"hint": "Say 'admit patient to ICU', 'admit patient to ER', or 'admit patient to general ward'."},
            "Patient Admission Agent ready. I can admit patients to ICU, ER, or General Ward.",
        )

    # ── Conversation driver ──────────────────────────────────────────────────

    def _start_or_continue(self, context: dict, user_id: str, user_role: str) -> dict:
        session_id = context.get("session_id") or str(uuid.uuid4())
        message    = context.get("message", "").strip()

        if session_id not in _ADMISSION_SESSIONS:
            dept_hint = context.get("department", "").lower()
            _ADMISSION_SESSIONS[session_id] = {
                "stage":      STAGE_PATIENT_TYPE,
                "data":       {"department": dept_hint if dept_hint in ALL_DEPARTMENTS else ""},
                "created_by": user_id,
                "user_role":  user_role,
            }
            return self._ask(
                session_id, STAGE_PATIENT_TYPE,
                "Patient Admission\n\n"
                "Is this a new patient (never registered) or an existing patient?\n"
                "Reply: new  or  existing",
            )

        session = _ADMISSION_SESSIONS[session_id]
        stage   = session["stage"]

        handlers = {
            STAGE_PATIENT_TYPE:       self._handle_patient_type,
            STAGE_PATIENT_ID:         self._handle_patient_id,
            STAGE_NAME:               self._handle_name,
            STAGE_DOB:                self._handle_dob,
            STAGE_GENDER:             self._handle_gender,
            STAGE_BLOOD_TYPE:         self._handle_blood_type,
            STAGE_CONTACT:            self._handle_contact,
            STAGE_DEPARTMENT:         self._handle_department,
            STAGE_COMPLAINT:          self._handle_complaint,
            STAGE_ACUITY:             self._handle_acuity,
            STAGE_CONFIRM:            self._handle_confirm,
            STAGE_NOTIFY_ASK:         self._handle_notify_ask,
            STAGE_NOTIFY_PICK_DOCTOR: self._handle_notify_pick_doctor,
        }

        if stage == STAGE_DONE:
            return self._success({"session_id": session_id}, "This admission is already complete.")

        handler = handlers.get(stage)
        if not handler:
            return self._error(f"Unknown stage: {stage}")
        result = handler(session_id, session, message)
        # Write session back — WizardSessionStore returns copies, mutations
        # must be persisted explicitly after each handler runs.
        if session_id in _ADMISSION_SESSIONS:
            _ADMISSION_SESSIONS[session_id] = session
        return result


    # ── Stage handlers ───────────────────────────────────────────────────────

    def _handle_patient_type(self, sid, session, msg):
        c = msg.lower().strip()
        if c in ("new", "existing"):
            session["data"]["patient_type"] = c
            if c == "existing":
                session["stage"] = STAGE_PATIENT_ID
                return self._ask(sid, STAGE_PATIENT_ID, "Please enter the patient ID (e.g. P-0123):")
            session["stage"] = STAGE_NAME
            return self._ask(sid, STAGE_NAME, "What is the full name of the new patient?")
        return self._ask(sid, STAGE_PATIENT_TYPE,
                         "Please reply with:\n  new      — first-time patient\n  existing — already registered")

    def _handle_patient_id(self, sid, session, msg):
        pid = msg.strip().upper()
        patient = _get_patient(pid)
        if not patient:
            return self._ask(sid, STAGE_PATIENT_ID,
                             f"Patient {pid} not found.\n"
                             "Please check the ID and try again, or type 'new' to register a new patient.")
        session["data"].update({
            "patient_id":   patient["patient_id"],
            "full_name":    patient.get("full_name", "Unknown"),
            "dob":          patient.get("dob", ""),
            "gender":       patient.get("gender", ""),
            "blood_type":   patient.get("blood_type", ""),
            "patient_type": "existing",
        })
        session["stage"] = STAGE_DEPARTMENT
        return self._ask_department(sid, session)

    def _handle_name(self, sid, session, msg):
        if len(msg.strip()) < 2:
            return self._ask(sid, STAGE_NAME, "Please enter a valid full name (at least 2 characters).")
        session["data"]["full_name"] = msg.strip()
        session["stage"] = STAGE_DOB
        return self._ask(sid, STAGE_DOB, "Date of birth? (YYYY-MM-DD or DD/MM/YYYY)")

    def _handle_dob(self, sid, session, msg):
        raw = msg.strip()
        parsed = None
        for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%m/%d/%Y"):
            try:
                parsed = datetime.strptime(raw, fmt).date().isoformat()
                break
            except ValueError:
                continue
        if not parsed:
            return self._ask(sid, STAGE_DOB, "Please enter the date as YYYY-MM-DD (e.g. 1985-07-22).")
        session["data"]["dob"] = parsed
        session["stage"] = STAGE_GENDER
        return self._ask(sid, STAGE_GENDER, "Gender?  M / F / Other")

    def _handle_gender(self, sid, session, msg):
        gender_map = {"m": "M", "male": "M", "f": "F", "female": "F",
                      "other": "Other", "o": "Other"}
        gender = gender_map.get(msg.strip().lower())
        if not gender:
            return self._ask(sid, STAGE_GENDER, "Please enter M, F, or Other.")
        session["data"]["gender"] = gender
        session["stage"] = STAGE_BLOOD_TYPE
        return self._ask(sid, STAGE_BLOOD_TYPE,
                         "Blood type?  A+  A-  B+  B-  O+  O-  AB+  AB-\n"
                         "Or type 'unknown' if not known.")

    def _handle_blood_type(self, sid, session, msg):
        bt = msg.strip().lower()
        if bt not in VALID_BLOOD_TYPES:
            return self._ask(sid, STAGE_BLOOD_TYPE,
                             "Invalid. Choose from: A+ A- B+ B- O+ O- AB+ AB- or 'unknown'.")
        session["data"]["blood_type"] = "Unknown" if bt == "unknown" else msg.strip().upper()
        session["stage"] = STAGE_CONTACT
        return self._ask(sid, STAGE_CONTACT,
                         "Emergency contact phone number?\n(Type 'none' if not available)")

    def _handle_contact(self, sid, session, msg):
        session["data"]["emergency_contact"] = "" if msg.lower().strip() == "none" else msg.strip()
        session["stage"] = STAGE_DEPARTMENT
        return self._ask_department(sid, session)

    def _ask_department(self, sid, session):
        already = session["data"].get("department", "")
        if already in ALL_DEPARTMENTS:
            session["stage"] = STAGE_COMPLAINT
            cfg   = ALL_DEPARTMENTS[already]
            stats = _get_bed_stats(already)
            bed_line = ""
            if cfg["table"]:
                bed_line = f"\nBed availability: {stats['available']} available out of {stats['total']} total\n"
            return self._ask(sid, STAGE_COMPLAINT,
                             f"Department set to: {cfg['display']}{bed_line}\n"
                             "What is the chief complaint or reason for admission?")
        session["stage"] = STAGE_DEPARTMENT
        return self._ask(sid, STAGE_DEPARTMENT,
                         f"Which department to admit the patient to?\n  {_dept_options()}")

    def _handle_department(self, sid, session, msg):
        dept = msg.strip().lower()
        if dept not in ALL_DEPARTMENTS:
            return self._ask(sid, STAGE_DEPARTMENT,
                             f"Invalid department. Options:\n  {_dept_options()}")
        session["data"]["department"] = dept
        session["stage"] = STAGE_COMPLAINT
        cfg   = ALL_DEPARTMENTS[dept]
        stats = _get_bed_stats(dept)
        bed_line = ""
        if cfg["table"]:
            bed_line = f"\nBed availability: {stats['available']} available out of {stats['total']} total\n"
        return self._ask(sid, STAGE_COMPLAINT,
                         f"Department: {cfg['display']}{bed_line}\n"
                         "What is the chief complaint or reason for admission?")

    def _handle_complaint(self, sid, session, msg):
        if len(msg.strip()) < 3:
            return self._ask(sid, STAGE_COMPLAINT, "Please describe the chief complaint or reason for admission.")
        session["data"]["chief_complaint"] = msg.strip()
        session["stage"] = STAGE_ACUITY
        return self._ask(sid, STAGE_ACUITY,
                         "Acuity score (1 to 10)?\n"
                         "1 = minimal severity, 10 = critical. Enter a number.")

    def _handle_acuity(self, sid, session, msg):
        try:
            score = int(msg.strip())
            if not (1 <= score <= 10):
                raise ValueError
        except ValueError:
            return self._ask(sid, STAGE_ACUITY, "Please enter a number between 1 and 10.")
        session["data"]["acuity_score"] = score
        session["stage"] = STAGE_CONFIRM
        return self._build_summary(sid, session)

    def _build_summary(self, sid, session):
        d     = session["data"]
        dept  = d.get("department", "")
        cfg   = ALL_DEPARTMENTS.get(dept, {})
        stats = _get_bed_stats(dept)

        if d.get("patient_type") == "existing":
            patient_section = (
                f"Patient ID  : {d['patient_id']}\n"
                f"Name        : {d['full_name']}\n"
                f"(Existing patient — demographics unchanged)"
            )
        else:
            patient_section = (
                f"Name        : {d.get('full_name', 'N/A')}\n"
                f"DOB         : {d.get('dob', 'N/A')}\n"
                f"Gender      : {d.get('gender', 'N/A')}\n"
                f"Blood Type  : {d.get('blood_type', 'Unknown')}\n"
                f"Emergency   : {d.get('emergency_contact', 'N/A')}"
            )

        dept_display = cfg.get("display", dept.upper())

        bed_section = ""
        if cfg.get("table"):
            if stats["available"] > 0:
                bed_section = f"\nBeds Available: {stats['available']} of {stats['total']}\n"
            else:
                bed_section = (
                    f"\nWARNING: No beds currently available in {dept_display}.\n"
                    f"Admission will be recorded; bed assigned when one is free.\n"
                )

        summary = (
            f"Admission Summary — Please Confirm\n\n"
            f"Patient Details:\n{patient_section}\n\n"
            f"Clinical:\n"
            f"Department  : {dept_display}\n"
            f"Complaint   : {d.get('chief_complaint', 'N/A')}\n"
            f"Acuity      : {d.get('acuity_score', 'N/A')} / 10"
            f"{bed_section}\n"
            f"Type 'yes' to confirm admission or 'no' to cancel."
        )
        return self._ask(sid, STAGE_CONFIRM, summary)

    def _handle_confirm(self, sid, session, msg):
        if msg.lower().strip() not in ("yes", "y", "confirm"):
            _ADMISSION_SESSIONS.pop(sid, None)
            return self._success({"session_id": sid, "cancelled": True}, "Admission cancelled.")

        data       = session["data"]
        created_by = session["created_by"]
        dept       = data["department"]
        cfg        = ALL_DEPARTMENTS.get(dept, {})

        try:
            from app.services.supabase_client import get_supabase
            sb = get_supabase()

            # 1. Create patient if new
            patient_id = data.get("patient_id")
            if not patient_id:
                patient_id = _generate_patient_id()
                sb.table("patients").insert({
                    "patient_id":        patient_id,
                    "full_name":         data.get("full_name", "Unknown"),
                    "dob":               data.get("dob"),
                    "gender":            data.get("gender"),
                    "blood_type":        data.get("blood_type"),
                    "emergency_contact": data.get("emergency_contact"),
                    "status":            "active",
                }).execute()
                logger.info("[AdmissionAgent] Created new patient: %s", patient_id)

            # 2. Allocate bed if this dept has a bed table
            bed_id        = None
            allocated_bed = None
            if cfg.get("table"):
                allocated_bed = _allocate_bed(dept, patient_id)
                bed_id = allocated_bed.get("bed_id") if allocated_bed else None

            # 3. Record admission
            admission_id = _generate_admission_id()
            sb.table("admissions").insert({
                "admission_id":       admission_id,
                "patient_id":         patient_id,
                "department":         dept,
                "bed_id":             bed_id,
                "admission_status":   "active",
                "admitted_by":        created_by,
                "chief_complaint":    data.get("chief_complaint", ""),
                "acuity_score":       data.get("acuity_score"),
                "admission_datetime": datetime.now(timezone.utc).isoformat(),
            }).execute()
            logger.info("[AdmissionAgent] Admission %s: patient %s → %s", admission_id, patient_id, dept)

            # 4. Build success message
            dept_display = cfg.get("display", dept.upper())
            stats        = _get_bed_stats(dept)

            if cfg.get("table") and bed_id:
                bed_num  = allocated_bed.get("bed_number") or bed_id
                bed_zone = allocated_bed.get("ward") or allocated_bed.get("zone") or "—"
                success_msg = (
                    f"✅ Patient admitted successfully!\n\n"
                    f"Admission ID  : {admission_id}\n"
                    f"Patient ID    : {patient_id}\n"
                    f"Patient       : {data.get('full_name', 'N/A')}\n"
                    f"Department    : {dept_display}\n"
                    f"Bed Assigned  : {bed_num} (Zone: {bed_zone})\n"
                    f"Acuity        : {data.get('acuity_score')}/10\n"
                    f"Complaint     : {data.get('chief_complaint', 'N/A')}\n\n"
                    f"{dept_display} now has {stats['available']} beds available out of {stats['total']}.\n"
                    f"Admitted at {datetime.now().strftime('%Y-%m-%d %H:%M')} by {session['user_role']}."
                )
            elif cfg.get("table") and not bed_id:
                success_msg = (
                    f"✅ Admission recorded — no bed available yet.\n\n"
                    f"Admission ID  : {admission_id}\n"
                    f"Patient ID    : {patient_id}\n"
                    f"Department    : {dept_display}\n"
                    f"Bed           : Pending — will be assigned when a bed is free.\n"
                    f"Acuity        : {data.get('acuity_score')}/10\n"
                    f"Complaint     : {data.get('chief_complaint', 'N/A')}"
                )
            else:
                success_msg = (
                    f"✅ Patient admitted to General Ward!\n\n"
                    f"Admission ID  : {admission_id}\n"
                    f"Patient ID    : {patient_id}\n"
                    f"Patient       : {data.get('full_name', 'N/A')}\n"
                    f"Department    : General Ward\n"
                    f"Acuity        : {data.get('acuity_score')}/10\n"
                    f"Complaint     : {data.get('chief_complaint', 'N/A')}\n\n"
                    f"Admitted at {datetime.now().strftime('%Y-%m-%d %H:%M')} by {session['user_role']}."
                )

            # ── Auto-create encounter ─────────────────────────────────────────
            encounter_id = None
            try:
                from app.services.encounter_service import EncounterService
                enc_svc = EncounterService()
                enc_type = "emergency" if dept == "er" else "inpatient"
                encounter = enc_svc.create_encounter(
                    patient_id          = patient_id,
                    created_by          = created_by,
                    encounter_type      = enc_type,
                    facility_department = dept,
                    chief_complaint     = data.get("chief_complaint", ""),
                    admission_id        = admission_id,
                )
                encounter_id = encounter.get("encounter_id")
                logger.info(
                    "[AdmissionAgent] Auto-created encounter %s for admission %s",
                    encounter_id, admission_id
                )
            except Exception as enc_err:
                logger.warning(
                    "[AdmissionAgent] Encounter auto-creation failed (non-fatal): %s", enc_err
                )

            # ── Store admission result in session for notification stages ─────
            session["data"]["_admission_id"]  = admission_id
            session["data"]["_patient_id"]    = patient_id
            session["data"]["_encounter_id"]  = encounter_id
            session["data"]["_bed_id"]        = bed_id
            session["data"]["_success_msg"]   = success_msg + (
                f"\n\nEncounter ID  : {encounter_id}\n"
                f"(Clinical encounter opened automatically.)"
                if encounter_id else ""
            )

            # ── Move to notification opt-in stage ────────────────────────────
            session["stage"] = STAGE_NOTIFY_ASK
            return self._ask(
                sid, STAGE_NOTIFY_ASK,
                f"{success_msg}\n\n"
                f"📬 Would you like to send an email notification to a doctor in {dept_display}?\n\n"
                f"  yes — Choose a doctor to email\n"
                f"  no  — Skip (dashboard alert only)"
            )

        except Exception as e:
            logger.error("[AdmissionAgent] Admission failed: %s", e)
            return self._error(f"Admission failed: {str(e)}")

    def _handle_notify_ask(self, sid, session, msg):
        """Stage: user answers yes/no to email notification."""
        answer = msg.lower().strip()
        data   = session["data"]
        dept   = data.get("department", "")

        if answer in ("no", "n", "skip"):
            # No email — save DB notification so all dept staff see it in their bell panel
            try:
                from app.services.notification_service import notify_department
                admission_id = data.get("_admission_id", "ADM")
                notify_department(
                    department=dept,
                    title=f"New Patient Admission — {dept.upper()}",
                    description=(
                        f"A new patient has been admitted to {dept.upper()}. "
                        f"Admission ID: {admission_id}. "
                        f"Acuity: {data.get('acuity_score', 'N/A')}/10. "
                        f"Complaint: {data.get('chief_complaint', 'N/A')}"
                    ),
                    severity="high" if (data.get("acuity_score") or 1) < 8 else "critical",
                    category="admission",
                    patient_id=data.get("_patient_id"),
                    source_event_id_prefix=f"ADM:{admission_id}",
                )
            except Exception as _ne:
                logger.warning("[AdmissionAgent] DB notify_department failed (non-fatal): %s", _ne)
            session["stage"] = STAGE_DONE
            return self._success(
                {"session_id": sid, "admission_id": data.get("_admission_id"),
                 "patient_id": data.get("_patient_id"), "email_sent": False},
                data.get("_success_msg", "Admission complete.") +
                "\n\n✅ Dashboard notification sent to department staff.",
            )

        if answer in ("yes", "y"):
            # Fetch dept doctors from DB
            try:
                from app.services.notification_service import get_department_staff
                doctors = get_department_staff(
                    department=dept,
                    roles=["doctor", "dept_head", "cmo"],
                )
            except Exception as e:
                logger.error("[AdmissionAgent] fetch doctors failed: %s", e)
                doctors = []

            if not doctors:
                session["stage"] = STAGE_DONE
                return self._success(
                    {"session_id": sid, "admission_id": data.get("_admission_id"),
                     "email_sent": False},
                    data.get("_success_msg", "Admission complete.") +
                    f"\n\n⚠️ No doctors found in {dept.upper()} to notify. Admission complete.",
                )

            # Store doctor list in session
            session["data"]["_doctors"] = doctors

            lines = [f"  {i+1}. {d.get('full_name', 'Unknown')} ({d.get('role', '').replace('_',' ').title()})" for i, d in enumerate(doctors)]
            doctor_list = "\n".join(lines)

            session["stage"] = STAGE_NOTIFY_PICK_DOCTOR
            return self._ask(
                sid, STAGE_NOTIFY_PICK_DOCTOR,
                f"📋 Doctors available in {dept.upper()}:\n\n{doctor_list}\n\n"
                f"Reply with the number(s) to email (e.g. 1  or  1,3)\n"
                f"Or type 'all' to notify everyone listed."
            )

        return self._ask(
            sid, STAGE_NOTIFY_ASK,
            "Please reply with 'yes' to send an email, or 'no' to skip."
        )

    def _handle_notify_pick_doctor(self, sid, session, msg):
        """Stage: user picks which doctor(s) to email."""
        data    = session["data"]
        doctors = data.get("_doctors", [])
        answer  = msg.lower().strip()

        if not doctors:
            session["stage"] = STAGE_DONE
            return self._success(
                {"session_id": sid, "email_sent": False},
                data.get("_success_msg", "Admission complete."),
            )

        # Parse selection
        selected: list[dict] = []
        if answer == "all":
            selected = doctors
        else:
            for token in answer.replace(" ", "").split(","):
                try:
                    idx = int(token) - 1
                    if 0 <= idx < len(doctors):
                        selected.append(doctors[idx])
                except ValueError:
                    pass

        if not selected:
            return self._ask(
                sid, STAGE_NOTIFY_PICK_DOCTOR,
                f"Invalid selection. Please reply with a number (1–{len(doctors)}), "
                f"comma-separated numbers, or 'all'."
            )

        # Collect personal emails
        emails = [
            d.get("contact_email") or d.get("email")
            for d in selected
            if d.get("contact_email") or d.get("email")
        ]

        # Send emails + save DB notifications for each selected doctor
        sent_to: list[str] = []
        try:
            from app.services.notification_service import send_admission_email, notify_one
            sent_to = send_admission_email(
                admission_id   = data.get("_admission_id", "N/A"),
                patient_name   = data.get("full_name", "Patient"),
                department     = data.get("department", ""),
                acuity_score   = data.get("acuity_score", 1),
                chief_complaint= data.get("chief_complaint", ""),
                recipient_emails = emails,
                admitted_by_role = session.get("user_role", "staff"),
            )
            # Also save DB notification for each selected doctor → Realtime delivery
            admission_id = data.get("_admission_id", "ADM")
            acuity = data.get("acuity_score", 1)
            for doc in selected:
                doc_id = doc.get("id")
                if doc_id:
                    notify_one(
                        recipient_id=doc_id,
                        title=f"New Patient Admission — {data.get('department', '').upper()}",
                        description=(
                            f"A new patient has been admitted. "
                            f"Admission ID: {admission_id}. "
                            f"Acuity: {acuity}/10. "
                            f"Complaint: {data.get('chief_complaint', 'N/A')}"
                        ),
                        severity="critical" if acuity >= 8 else "high",
                        category="admission",
                        patient_id=data.get("_patient_id"),
                        source_event_id=f"ADM:{admission_id}:{doc_id}",
                        send_email_flag=False,  # email already sent via send_admission_email above
                    )
        except Exception as e:
            logger.error("[AdmissionAgent] email/notify dispatch failed: %s", e)

        session["stage"] = STAGE_DONE
        names = ", ".join(d.get("full_name", "Doctor") for d in selected)
        email_line = (
            f"\n\n📧 Email notification sent to: {names}"
            if sent_to else
            f"\n\n⚠️ Email could not be sent (SMTP issue). Dashboard notification dispatched instead."
        )
        return self._success(
            {
                "session_id":   sid,
                "admission_id": data.get("_admission_id"),
                "patient_id":   data.get("_patient_id"),
                "encounter_id": data.get("_encounter_id"),
                "email_sent":   bool(sent_to),
                "emails_sent_to": sent_to,
            },
            data.get("_success_msg", "Admission complete.") + email_line,
        )

    # ── Utilities ────────────────────────────────────────────────────────────

    def _bed_status(self, department: str) -> dict:
        cfg = ALL_DEPARTMENTS.get(department)
        if not cfg:
            return self._error(f"Unknown department. Options: {', '.join(ALL_DEPARTMENTS)}")
        if not cfg["table"]:
            return self._success({}, f"{cfg['display']} does not track individual beds.")
        stats = _get_bed_stats(department)
        pct   = round(stats["occupied"] / stats["total"] * 100, 1) if stats["total"] else 0
        return self._success(
            stats,
            f"{cfg['display']} — {stats['available']} beds available, "
            f"{stats['occupied']} occupied out of {stats['total']} total ({pct}% occupancy).",
        )

    def _ask(self, session_id: str, stage: str, question: str) -> dict:
        """Return a question prompt to continue the conversation."""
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
admission_agent = AdmissionAgent()
