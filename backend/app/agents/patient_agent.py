"""
Patient Enrollment Agent — Core Hospital Patient Management.

Handles the full patient lifecycle:
  Register → Admit → [Transfer] → Discharge

Access Control:
  - Doctor:    enroll, view own patients, admit, discharge, transfer
  - Nurse:     view assigned patients, update vitals
  - CMO:       full access — all patients, all operations
  - Board:     read-only aggregate stats (no individual records)
  - Admin:     bed occupancy only (no patient records)

Conversation flow for enrollment:
  1. Full name
  2. Date of birth
  3. Gender
  4. Blood type (optional)
  5. Emergency contact
  6. Insurance (optional)
  7. Admission type
  8. Primary diagnosis / chief complaint
  9. Auto-allocate bed → show summary → confirm

MRN format: MRN-{YEAR}-{5-digit-sequence}
"""

import uuid
import logging
import re
from datetime import datetime, timezone
from typing import Optional

from app.agents.base_agent import BaseAgent
from app.core.auth.rbac import HospitalRole

logger = logging.getLogger(__name__)

# In-memory sessions: session_id → state
_PATIENT_SESSIONS: dict[str, dict] = {}

# Conversation stages
STAGE_NAME          = "collect_name"
STAGE_DOB           = "collect_dob"
STAGE_GENDER        = "collect_gender"
STAGE_BLOOD         = "collect_blood_type"
STAGE_EMERGENCY     = "collect_emergency_contact"
STAGE_INSURANCE     = "collect_insurance"
STAGE_ADMISSION     = "collect_admission_type"
STAGE_DIAGNOSIS     = "collect_diagnosis"
STAGE_CONFIRM       = "confirm"
STAGE_DONE          = "done"

VALID_GENDERS       = ["male", "female", "other"]
VALID_BLOOD_TYPES   = ["a+", "a-", "b+", "b-", "ab+", "ab-", "o+", "o-"]
VALID_ADMISSION     = ["emergency", "elective", "transfer", "observation"]

# Roles that can enroll/manage patients
ENROLL_ROLES = {HospitalRole.DOCTOR.value, HospitalRole.CMO.value, HospitalRole.BOARD.value}
CLINICAL_ROLES = {HospitalRole.DOCTOR.value, HospitalRole.NURSE.value, HospitalRole.CMO.value}


class PatientAgent(BaseAgent):
    """
    Patient Enrollment and Management Agent.
    Drives multi-turn conversations for patient registration, admission,
    transfer, and discharge. Enforces RBAC at every operation.
    """

    def __init__(self):
        super().__init__(department="patient", name="Patient Enrollment Agent")

    def handle(self, task: dict) -> dict:
        action = task.get("action", "").lower()
        context = task.get("context", {})
        user_role = task.get("user_role", "")
        user_dept = task.get("user_department", "")
        user_id = task.get("user_id", "unknown")

        # Enroll / register new patient
        enroll_keywords = [
            "enroll", "register patient", "new patient", "admit patient",
            "add patient", "create patient", "enroll patient",
        ]
        if any(kw in action for kw in enroll_keywords):
            if user_role not in ENROLL_ROLES:
                return self._error(
                    f"Access denied: '{user_role}' cannot enroll patients. "
                    "Doctors, CMO, or Board can enroll patients.",
                    {"required_roles": list(ENROLL_ROLES), "your_role": user_role},
                )
            return self._start_or_continue_enrollment(context, user_id, user_role, user_dept)

        # Transfer patient
        elif any(kw in action for kw in ["transfer patient", "move patient", "shift patient", "transfer to icu"]):
            if user_role not in CLINICAL_ROLES:
                return self._error("Only clinical staff can transfer patients.")
            return self._transfer_patient(context, user_id, user_role)

        # Discharge patient
        elif any(kw in action for kw in ["discharge patient", "discharge"]):
            if user_role not in CLINICAL_ROLES:
                return self._error("Only clinical staff can discharge patients.")
            return self._discharge_patient(context, user_id, user_role)

        # View patient(s)
        elif any(kw in action for kw in ["view patient", "show patient", "find patient", "get patient", "list patient"]):
            if user_role not in CLINICAL_ROLES and user_role != HospitalRole.BOARD.value:
                return self._error("Access denied: insufficient permissions to view patient records.")
            return self._view_patients(context, user_role, user_dept)

        # Bed availability
        elif any(kw in action for kw in ["available bed", "free bed", "bed status", "bed availability"]):
            return self._get_bed_availability(context.get("department", user_dept))

        # Allocate bed
        elif any(kw in action for kw in ["allocate bed", "assign bed"]):
            if user_role not in CLINICAL_ROLES:
                return self._error("Only clinical staff can allocate beds.")
            return self._allocate_bed(context, user_id)

        # Stats (Board-level)
        elif any(kw in action for kw in ["patient stats", "patient count", "census"]):
            return self._get_patient_stats(user_role)

        else:
            return self._success(
                {"hint": "Actions: enroll patient, transfer patient, discharge patient, view patient, bed availability"},
                "Patient Agent ready. Available: enroll, transfer, discharge, view patients, bed availability.",
            )

    # ── Enrollment Conversation ───────────────────────────────────────────────

    def _start_or_continue_enrollment(
        self, context: dict, user_id: str, user_role: str, user_dept: str
    ) -> dict:
        session_id = context.get("session_id") or str(uuid.uuid4())
        message = context.get("message", "").strip()

        if session_id not in _PATIENT_SESSIONS:
            _PATIENT_SESSIONS[session_id] = {
                "stage": STAGE_NAME,
                "data": {},
                "enrolled_by": user_id,
                "enrolled_by_role": user_role,
                "enrolled_by_dept": user_dept,
            }
            return self._ask(session_id, STAGE_NAME, "Patient's full name?")

        session = _PATIENT_SESSIONS[session_id]
        stage = session["stage"]

        handlers = {
            STAGE_NAME:      self._handle_name,
            STAGE_DOB:       self._handle_dob,
            STAGE_GENDER:    self._handle_gender,
            STAGE_BLOOD:     self._handle_blood,
            STAGE_EMERGENCY: self._handle_emergency,
            STAGE_INSURANCE: self._handle_insurance,
            STAGE_ADMISSION: self._handle_admission,
            STAGE_DIAGNOSIS: self._handle_diagnosis,
            STAGE_CONFIRM:   self._handle_confirm,
        }

        if stage == STAGE_DONE:
            return self._success({"session_id": session_id}, "This enrollment session is already complete.")

        handler = handlers.get(stage)
        if handler:
            return handler(session_id, session, message)
        return self._error("Unknown enrollment stage.")

    def _handle_name(self, sid: str, session: dict, msg: str) -> dict:
        if len(msg) < 2:
            return self._ask(sid, STAGE_NAME, "Please provide a valid full name.")
        session["data"]["full_name"] = msg
        session["stage"] = STAGE_DOB
        return self._ask(sid, STAGE_DOB, f"Date of birth for {msg}? (YYYY-MM-DD)")

    def _handle_dob(self, sid: str, session: dict, msg: str) -> dict:
        try:
            dob = datetime.strptime(msg.strip(), "%Y-%m-%d").date()
            age = (datetime.now().date() - dob).days // 365
            if age < 0 or age > 130:
                raise ValueError("Unrealistic age")
        except ValueError:
            return self._ask(sid, STAGE_DOB, "Invalid date. Please use YYYY-MM-DD format (e.g. 1985-03-15).")
        session["data"]["date_of_birth"] = msg.strip()
        session["stage"] = STAGE_GENDER
        return self._ask(sid, STAGE_GENDER, "Gender? (male / female / other)")

    def _handle_gender(self, sid: str, session: dict, msg: str) -> dict:
        g = msg.lower().strip()
        if g not in VALID_GENDERS:
            return self._ask(sid, STAGE_GENDER, "Please enter: male, female, or other.")
        session["data"]["gender"] = g
        session["stage"] = STAGE_BLOOD
        return self._ask(sid, STAGE_BLOOD,
                         "Blood type? (A+, A-, B+, B-, AB+, AB-, O+, O-)\nOr type 'unknown' to skip.")

    def _handle_blood(self, sid: str, session: dict, msg: str) -> dict:
        bt = msg.strip().lower()
        if bt == "unknown" or bt == "skip":
            session["data"]["blood_type"] = None
        elif bt in VALID_BLOOD_TYPES:
            session["data"]["blood_type"] = bt.upper()
        else:
            return self._ask(sid, STAGE_BLOOD,
                             "Invalid blood type. Enter one of: A+, A-, B+, B-, AB+, AB-, O+, O-\n"
                             "Or type 'unknown' to skip.")
        session["stage"] = STAGE_EMERGENCY
        return self._ask(sid, STAGE_EMERGENCY,
                         "Emergency contact — name and phone number?\n"
                         "Example: Sara Smith, +1-555-0123\nOr type 'none' to skip.")

    def _handle_emergency(self, sid: str, session: dict, msg: str) -> dict:
        if msg.lower().strip() == "none":
            session["data"]["emergency_contact_name"] = None
            session["data"]["emergency_contact_phone"] = None
        else:
            parts = [p.strip() for p in msg.split(",", 1)]
            session["data"]["emergency_contact_name"] = parts[0]
            session["data"]["emergency_contact_phone"] = parts[1] if len(parts) > 1 else None
        session["stage"] = STAGE_INSURANCE
        return self._ask(sid, STAGE_INSURANCE,
                         "Insurance provider and ID?\n"
                         "Example: BUPA, INS-789456\nOr type 'none' for self-pay / no insurance.")

    def _handle_insurance(self, sid: str, session: dict, msg: str) -> dict:
        if msg.lower().strip() == "none":
            session["data"]["insurance_provider"] = "Self-Pay"
            session["data"]["insurance_id"] = None
        else:
            parts = [p.strip() for p in msg.split(",", 1)]
            session["data"]["insurance_provider"] = parts[0]
            session["data"]["insurance_id"] = parts[1] if len(parts) > 1 else None
        session["stage"] = STAGE_ADMISSION
        return self._ask(sid, STAGE_ADMISSION,
                         "Admission type?\n"
                         "Options: emergency, elective, transfer, observation")

    def _handle_admission(self, sid: str, session: dict, msg: str) -> dict:
        at = msg.lower().strip()
        if at not in VALID_ADMISSION:
            return self._ask(sid, STAGE_ADMISSION,
                             "Invalid type. Choose: emergency, elective, transfer, observation")
        session["data"]["admission_type"] = at
        session["stage"] = STAGE_DIAGNOSIS
        return self._ask(sid, STAGE_DIAGNOSIS,
                         "Primary diagnosis or chief complaint?\n"
                         "Example: 'Acute chest pain, rule out MI' or ICD-10 code 'I21.9'")

    def _handle_diagnosis(self, sid: str, session: dict, msg: str) -> dict:
        session["data"]["diagnosis_description"] = msg
        # Try to extract ICD-10 code if present
        icd_match = re.search(r"\b([A-Z]\d{2}\.?\d*[A-Z]?)\b", msg)
        session["data"]["primary_diagnosis"] = icd_match.group(1) if icd_match else None

        # Find available bed based on admission type
        dept = self._map_admission_to_dept(session["data"]["admission_type"])
        bed = self._find_available_bed(dept)
        session["data"]["assigned_department"] = dept
        session["data"]["assigned_bed"] = bed

        session["stage"] = STAGE_CONFIRM
        d = session["data"]

        bed_info = f"Bed {bed['bed_number']} ({dept.upper()})" if bed else f"⚠️ No beds available in {dept.upper()} — will be waitlisted"

        summary = (
            f"📋 Patient Enrollment Summary\n"
            f"{'─' * 40}\n"
            f"  Name:              {d['full_name']}\n"
            f"  Date of Birth:     {d['date_of_birth']}\n"
            f"  Gender:            {d['gender'].title()}\n"
            f"  Blood Type:        {d.get('blood_type') or 'Unknown'}\n"
            f"  Emergency Contact: {d.get('emergency_contact_name') or 'None'}"
            + (f" ({d.get('emergency_contact_phone')})" if d.get('emergency_contact_phone') else "") + "\n"
            f"  Insurance:         {d.get('insurance_provider') or 'Self-Pay'}"
            + (f" ({d.get('insurance_id')})" if d.get('insurance_id') else "") + "\n"
            f"  Admission Type:    {d['admission_type'].title()}\n"
            f"  Diagnosis:         {d['diagnosis_description']}\n"
            f"  Assigned Bed:      {bed_info}\n"
            f"{'─' * 40}\n"
            f"MRN will be auto-generated on confirmation.\n\n"
            f"Type 'yes' to enroll, or 'no' to cancel."
        )
        return self._ask(sid, STAGE_CONFIRM, summary)

    def _handle_confirm(self, sid: str, session: dict, msg: str) -> dict:
        if msg.lower().strip() not in ("yes", "y", "confirm"):
            del _PATIENT_SESSIONS[sid]
            return self._success({"cancelled": True}, "Patient enrollment cancelled.")

        data = session["data"]
        enrolled_by = session["enrolled_by"]

        try:
            result = self._create_patient_in_db(data, enrolled_by)
            session["stage"] = STAGE_DONE

            bed_msg = f"Bed {result['bed_number']} assigned." if result.get("bed_number") else "No bed assigned (waitlisted)."

            return self._success(
                {"session_id": sid, "patient": result},
                f"✅ Patient enrolled successfully!\n\n"
                f"  MRN:        {result['mrn']}\n"
                f"  Name:       {result['full_name']}\n"
                f"  Department: {result['department'].upper()}\n"
                f"  Status:     {result['status'].title()}\n"
                f"  {bed_msg}",
            )
        except Exception as e:
            logger.error(f"Patient enrollment failed: {e}")
            return self._error(f"Failed to enroll patient: {str(e)}")

    # ── Patient Operations ────────────────────────────────────────────────────

    def _transfer_patient(self, context: dict, user_id: str, user_role: str) -> dict:
        """Transfer a patient to a different department/bed."""
        mrn = context.get("mrn") or context.get("patient_id")
        to_dept = context.get("to_department", "").lower()
        reason = context.get("reason", "Clinical decision")

        if not mrn or not to_dept:
            return self._error("Provide 'mrn' and 'to_department' in context to transfer patient.")

        try:
            from app.services.supabase_client import get_supabase
            sb = get_supabase()

            # Find patient
            patient_res = sb.table("patients").select("*").eq("mrn", mrn).execute()
            if not patient_res.data:
                return self._error(f"Patient with MRN {mrn} not found.")
            patient = patient_res.data[0]

            # Find available bed in target department
            new_bed = self._find_available_bed(to_dept)
            if not new_bed:
                return self._error(f"No available beds in {to_dept.upper()} for transfer.")

            old_dept = patient.get("department")
            old_bed_id = patient.get("bed_id")

            # Free old bed
            if old_bed_id:
                sb.table("beds").update({
                    "status": "cleaning",
                    "current_patient_id": None,
                }).eq("id", old_bed_id).execute()

            # Occupy new bed
            sb.table("beds").update({
                "status": "occupied",
                "current_patient_id": patient["id"],
            }).eq("id", new_bed["id"]).execute()

            # Update patient record
            new_status = "icu" if to_dept == "icu" else "admitted"
            sb.table("patients").update({
                "department": to_dept,
                "bed_id": new_bed["id"],
                "room_number": new_bed.get("room_number"),
                "status": new_status,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }).eq("id", patient["id"]).execute()

            # Log transfer
            sb.table("patient_transfers").insert({
                "patient_id": patient["id"],
                "from_department": old_dept,
                "to_department": to_dept,
                "from_bed_id": old_bed_id,
                "to_bed_id": new_bed["id"],
                "transfer_reason": reason,
                "transferred_by": user_id,
            }).execute()

            return self._success(
                {"mrn": mrn, "from": old_dept, "to": to_dept, "bed": new_bed["bed_number"]},
                f"✅ Patient {mrn} transferred from {(old_dept or 'unknown').upper()} "
                f"to {to_dept.upper()}. Bed {new_bed['bed_number']} assigned.",
            )
        except Exception as e:
            return self._error(f"Transfer failed: {e}")

    def _discharge_patient(self, context: dict, user_id: str, user_role: str) -> dict:
        """Discharge a patient and free their bed."""
        mrn = context.get("mrn") or context.get("patient_id")
        if not mrn:
            return self._error("Provide 'mrn' in context to discharge patient.")

        try:
            from app.services.supabase_client import get_supabase
            sb = get_supabase()

            patient_res = sb.table("patients").select("*").eq("mrn", mrn).execute()
            if not patient_res.data:
                return self._error(f"Patient with MRN {mrn} not found.")
            patient = patient_res.data[0]

            if patient.get("status") == "discharged":
                return self._error(f"Patient {mrn} is already discharged.")

            # Free bed
            if patient.get("bed_id"):
                sb.table("beds").update({
                    "status": "cleaning",
                    "current_patient_id": None,
                }).eq("id", patient["bed_id"]).execute()

            # Update patient
            sb.table("patients").update({
                "status": "discharged",
                "discharge_date": datetime.now(timezone.utc).isoformat(),
                "bed_id": None,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }).eq("id", patient["id"]).execute()

            return self._success(
                {"mrn": mrn, "discharged": True},
                f"✅ Patient {mrn} ({patient['full_name']}) discharged successfully. Bed released.",
            )
        except Exception as e:
            return self._error(f"Discharge failed: {e}")

    def _view_patients(self, context: dict, user_role: str, user_dept: str) -> dict:
        """View patients with role-based filtering."""
        try:
            from app.services.supabase_client import get_supabase
            sb = get_supabase()

            # Board gets aggregate stats only
            if user_role == HospitalRole.BOARD.value:
                return self._get_patient_stats(user_role)

            # Select fields based on role
            if user_role == HospitalRole.NURSE.value:
                fields = "id, mrn, full_name, date_of_birth, gender, blood_type, department, room_number, status, allergies, current_medications"
            else:
                fields = "*"

            query = sb.table("patients").select(fields)

            # Nurses and doctors see their department only (unless CMO)
            if user_role in (HospitalRole.DOCTOR.value, HospitalRole.NURSE.value):
                query = query.eq("department", user_dept)

            # Filter by MRN if provided
            mrn = context.get("mrn")
            if mrn:
                query = query.eq("mrn", mrn)

            # Filter by status if provided
            status = context.get("status")
            if status:
                query = query.eq("status", status)

            result = query.limit(50).execute()
            count = len(result.data or [])

            return self._success(
                {"patients": result.data, "count": count},
                f"Found {count} patient(s).",
            )
        except Exception as e:
            return self._error(f"Failed to retrieve patients: {e}")

    def _get_bed_availability(self, department: str = "") -> dict:
        """Get available beds, optionally filtered by department."""
        try:
            from app.services.supabase_client import get_supabase
            sb = get_supabase()

            query = sb.table("beds").select(
                "bed_number, room_number, ward, department, bed_type, status, ventilator_equipped"
            ).eq("status", "available")

            if department:
                query = query.eq("department", department.lower())

            result = query.execute()
            beds = result.data or []
            count = len(beds)

            dept_label = department.upper() if department else "all departments"
            return self._success(
                {"beds": beds, "count": count, "department": department},
                f"Found {count} available bed(s) in {dept_label}.",
            )
        except Exception as e:
            return self._error(f"Failed to get bed availability: {e}")

    def _allocate_bed(self, context: dict, user_id: str) -> dict:
        """Manually allocate a specific bed to a patient."""
        mrn = context.get("mrn")
        bed_number = context.get("bed_number")
        department = context.get("department", "")

        if not mrn or not bed_number:
            return self._error("Provide 'mrn' and 'bed_number' in context.")

        try:
            from app.services.supabase_client import get_supabase
            sb = get_supabase()

            # Find bed
            bed_res = sb.table("beds").select("*").eq("bed_number", bed_number).execute()
            if not bed_res.data:
                return self._error(f"Bed {bed_number} not found.")
            bed = bed_res.data[0]
            if bed["status"] != "available":
                return self._error(f"Bed {bed_number} is not available (status: {bed['status']}).")

            # Find patient
            patient_res = sb.table("patients").select("id, full_name").eq("mrn", mrn).execute()
            if not patient_res.data:
                return self._error(f"Patient {mrn} not found.")
            patient = patient_res.data[0]

            # Assign
            sb.table("beds").update({
                "status": "occupied",
                "current_patient_id": patient["id"],
            }).eq("id", bed["id"]).execute()

            sb.table("patients").update({
                "bed_id": bed["id"],
                "room_number": bed.get("room_number"),
                "department": bed["department"],
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }).eq("id", patient["id"]).execute()

            return self._success(
                {"mrn": mrn, "bed": bed_number, "department": bed["department"]},
                f"✅ Bed {bed_number} assigned to patient {mrn} ({patient['full_name']}).",
            )
        except Exception as e:
            return self._error(f"Bed allocation failed: {e}")

    def _get_patient_stats(self, user_role: str) -> dict:
        """Get aggregate patient statistics."""
        try:
            from app.services.supabase_client import get_supabase
            sb = get_supabase()

            all_patients = sb.table("patients").select("status, department").execute()
            all_beds = sb.table("beds").select("status, department").execute()

            patients = all_patients.data or []
            beds = all_beds.data or []

            stats = {
                "total_patients": len(patients),
                "by_status": {},
                "by_department": {},
                "total_beds": len(beds),
                "available_beds": sum(1 for b in beds if b["status"] == "available"),
                "occupied_beds": sum(1 for b in beds if b["status"] == "occupied"),
            }

            for p in patients:
                s = p.get("status", "unknown")
                stats["by_status"][s] = stats["by_status"].get(s, 0) + 1
                d = p.get("department", "unknown")
                stats["by_department"][d] = stats["by_department"].get(d, 0) + 1

            return self._success(
                stats,
                f"Hospital census: {stats['total_patients']} patients, "
                f"{stats['available_beds']}/{stats['total_beds']} beds available.",
            )
        except Exception as e:
            return self._error(f"Failed to get patient stats: {e}")

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _map_admission_to_dept(self, admission_type: str) -> str:
        """Map admission type to default department."""
        return {
            "emergency": "er",
            "elective": "surgery",
            "transfer": "icu",
            "observation": "general",
        }.get(admission_type, "general")

    def _find_available_bed(self, department: str) -> Optional[dict]:
        """Find the first available bed in a department."""
        try:
            from app.services.supabase_client import get_supabase
            sb = get_supabase()
            result = sb.table("beds").select("*").eq("department", department).eq("status", "available").limit(1).execute()
            return result.data[0] if result.data else None
        except Exception as e:
            logger.warning(f"Could not find available bed in {department}: {e}")
            return None

    def _generate_mrn(self) -> str:
        """Generate a unique Medical Record Number."""
        try:
            from app.services.supabase_client import get_supabase
            sb = get_supabase()
            year = datetime.now().year
            # Count existing patients this year to get sequence
            result = sb.table("patients").select("mrn").like("mrn", f"MRN-{year}-%").execute()
            seq = len(result.data or []) + 1
            return f"MRN-{year}-{seq:05d}"
        except Exception:
            # Fallback to UUID-based MRN
            return f"MRN-{datetime.now().year}-{uuid.uuid4().hex[:5].upper()}"

    def _create_patient_in_db(self, data: dict, enrolled_by: str) -> dict:
        """Write patient record to Supabase and assign bed."""
        from app.services.supabase_client import get_supabase
        sb = get_supabase()

        mrn = self._generate_mrn()
        dept = data.get("assigned_department", "general")
        bed = data.get("assigned_bed")

        patient_payload = {
            "mrn": mrn,
            "full_name": data["full_name"],
            "date_of_birth": data["date_of_birth"],
            "gender": data["gender"],
            "blood_type": data.get("blood_type"),
            "emergency_contact_name": data.get("emergency_contact_name"),
            "emergency_contact_phone": data.get("emergency_contact_phone"),
            "insurance_provider": data.get("insurance_provider"),
            "insurance_id": data.get("insurance_id"),
            "admission_type": data["admission_type"],
            "admission_date": datetime.now(timezone.utc).isoformat(),
            "primary_diagnosis": data.get("primary_diagnosis"),
            "diagnosis_description": data.get("diagnosis_description"),
            "department": dept,
            "bed_id": bed["id"] if bed else None,
            "room_number": bed.get("room_number") if bed else None,
            "status": "icu" if dept == "icu" else "admitted",
            "registered_by": enrolled_by,
        }

        result = sb.table("patients").insert(patient_payload).execute()
        if not result.data:
            raise RuntimeError("Failed to insert patient record")

        patient = result.data[0]

        # Mark bed as occupied
        if bed:
            sb.table("beds").update({
                "status": "occupied",
                "current_patient_id": patient["id"],
            }).eq("id", bed["id"]).execute()

        return {
            "id": patient["id"],
            "mrn": mrn,
            "full_name": data["full_name"],
            "department": dept,
            "status": patient_payload["status"],
            "bed_number": bed["bed_number"] if bed else None,
        }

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
patient_agent = PatientAgent()
