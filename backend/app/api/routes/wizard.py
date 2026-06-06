"""
Wizard Form Submission API — accepts all wizard fields at once from the frontend form.

Instead of going through the multi-turn chat wizard step-by-step,
the user can fill a form with all required fields and submit in one shot.
This endpoint drives the wizard to completion automatically.
"""

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from typing import Any
import logging

from app.api.routes.auth import get_current_user
from app.models.user import TokenPayload
from app.services.wizard_fields import get_wizard_fields

router = APIRouter()
logger = logging.getLogger(__name__)


class WizardFormRequest(BaseModel):
    department: str
    fields: dict[str, Any]  # key → value for all form fields


@router.post("/submit", tags=["Wizard"])
def submit_wizard_form(req: WizardFormRequest, current_user: TokenPayload = Depends(get_current_user)):
    """
    Accept all wizard fields at once and run the complete wizard flow automatically.
    Returns the same result as if the user had filled each chat step manually.
    """
    dept = req.department
    fields = req.fields

    wizard_def = get_wizard_fields(dept)
    if not wizard_def:
        return {"status": "error", "message": f"No wizard defined for department '{dept}'"}

    try:
        if dept == "hr":
            return _run_hr_wizard(fields, current_user)
        elif dept == "admission":
            return _run_admission_wizard(fields, current_user)
        elif dept == "prescription":
            return _run_prescription_wizard(fields, current_user)
        elif dept == "encounter":
            return _run_encounter_wizard(fields, current_user)
        else:
            return {"status": "error", "message": f"Form submission not yet implemented for '{dept}'"}
    except Exception as e:
        logger.error(f"Wizard form submission failed for {dept}: {e}")
        return {"status": "error", "message": str(e)}


# ── HR Wizard ──────────────────────────────────────────────────────────────────

def _run_hr_wizard(fields: dict, user: TokenPayload) -> dict:
    """Run the HR wizard to completion with pre-filled form data."""
    from app.agents.hr_agent import hr_agent, _generate_login_email, _get_hospital_domain
    from app.core.auth.rbac import HospitalRole, Department

    valid_roles = [r.value for r in HospitalRole]
    valid_depts = [d.value for d in Department]

    full_name  = fields.get("full_name", "").strip()
    contact_email = fields.get("contact_email", "").strip()
    role       = fields.get("role", "").strip().lower()
    department = fields.get("department", "").strip().lower()
    allowed_raw    = fields.get("allowed_departments", "same").strip()
    restricted_raw = fields.get("restricted_departments", "none").strip()
    custom_instructions = fields.get("custom_instructions", "").strip()

    if not full_name or not contact_email or not role or not department:
        return {"status": "error", "message": "full_name, contact_email, role and department are required."}

    if role not in valid_roles:
        return {"status": "error", "message": f"Invalid role '{role}'. Choose from: {', '.join(valid_roles)}"}
    if department not in valid_depts:
        return {"status": "error", "message": f"Invalid department '{department}'. Choose from: {', '.join(valid_depts)}"}

    # Parse allowed/restricted departments
    if allowed_raw == "all":
        allowed_departments = valid_depts[:]
    elif allowed_raw in ("same", ""):
        allowed_departments = [department]
    else:
        allowed_departments = [d.strip() for d in allowed_raw.split(",") if d.strip() in valid_depts]

    if restricted_raw in ("none", ""):
        restricted_departments = []
    else:
        restricted_departments = [d.strip() for d in restricted_raw.split(",") if d.strip() in valid_depts]

    domain = _get_hospital_domain()
    login_email = _generate_login_email(full_name, domain)

    data = {
        "full_name": full_name,
        "contact_email": contact_email,
        "login_email": login_email,
        "role": role,
        "role_type": "standard",
        "custom_role_id": None,
        "department": department,
        "allowed_departments": allowed_departments,
        "restricted_departments": restricted_departments,
        "custom_instructions": custom_instructions,
    }

    result = hr_agent._create_staff_in_db(data, user.sub)
    email_status = "✅ Credentials sent via email" if result.get("email_sent") else "⚠️ Email sending failed"

    return {
        "status": "success",
        "department": "hr",
        "message": (
            f"✅ Staff member created via form!\n\n"
            f"  • Name:        {result['full_name']}\n"
            f"  • Login Email: {result['login_email']}\n"
            f"  • Role:        {result['role']}\n"
            f"  • Department:  {result['department']}\n"
            f"  • Employee ID: {result['employee_id']}\n\n"
            f"📧 {email_status}"
        ),
        "result": result,
    }


# ── Admission Wizard ───────────────────────────────────────────────────────────

def _run_admission_wizard(fields: dict, user: TokenPayload) -> dict:
    """Drive the Admission wizard to completion with pre-filled form data."""
    import uuid
    from app.agents.admission_agent import (
        admission_agent,
        _ADMISSION_SESSIONS,
        STAGE_PATIENT_TYPE, STAGE_PATIENT_ID, STAGE_NAME, STAGE_DOB,
        STAGE_GENDER, STAGE_BLOOD_TYPE, STAGE_CONTACT, STAGE_DEPARTMENT,
        STAGE_COMPLAINT, STAGE_ACUITY, STAGE_CONFIRM,
        STAGE_NOTIFY_ASK, STAGE_NOTIFY_PICK_DOCTOR, STAGE_DONE,
    )

    patient_type = fields.get("patient_type", "new").strip().lower()

    # Kick off a fresh wizard session — agent uses provided session_id OR generates one
    session_id = str(uuid.uuid4())
    task = {
        "action": "admit patient",
        "context": {"session_id": session_id},
        "user_role": user.role.value,
        "user_id": user.sub,
        "user_department": user.department.value,
    }
    first = admission_agent.handle(task)
    # Use the actual session_id from the agent (may differ if agent regenerated)
    session_id = first.get("session_id") or session_id

    # Map each wizard stage to the form field value
    # Acuity field comes as "3 — Moderate" from the dropdown — extract number only
    raw_acuity = fields.get("acuity_score", "3")
    acuity_score = str(raw_acuity).split("—")[0].strip() if "—" in str(raw_acuity) else str(raw_acuity).strip()

    # Determine email notification preference from the wizard form field
    notify_email = fields.get("notify_doctor_email", "no").strip().lower()

    stage_answers = {
        STAGE_PATIENT_TYPE:       patient_type,
        STAGE_PATIENT_ID:         fields.get("patient_id", "").strip(),
        STAGE_NAME:               fields.get("full_name", "").strip(),
        STAGE_DOB:                fields.get("date_of_birth", "").strip(),
        STAGE_GENDER:             fields.get("gender", "").strip(),
        STAGE_BLOOD_TYPE:         fields.get("blood_type", "").strip(),
        STAGE_CONTACT:            fields.get("contact_number", "none").strip(),
        STAGE_DEPARTMENT:         fields.get("department", "").strip().lower(),
        STAGE_COMPLAINT:          fields.get("chief_complaint", "").strip(),
        STAGE_ACUITY:             acuity_score,
        STAGE_CONFIRM:            "yes",
        # Notification stages — auto-answer based on form field
        STAGE_NOTIFY_ASK:         "yes" if notify_email == "yes" else "no",
        STAGE_NOTIFY_PICK_DOCTOR: "all",   # if yes, notify all doctors in dept
    }

    last_result = first
    for _ in range(20):  # safety cap
        if session_id not in _ADMISSION_SESSIONS:
            break
        stage = _ADMISSION_SESSIONS[session_id].get("stage", STAGE_DONE)
        if stage == STAGE_DONE:
            break
        answer = stage_answers.get(stage, "")
        ctx = {"session_id": session_id, "message": answer}
        task["context"] = ctx
        task["action"] = "continue_admission"
        last_result = admission_agent.handle(task)
        if last_result.get("status") in ("success", "error"):
            break

    return {
        "status": (last_result or {}).get("status", "success"),
        "department": "admission",
        "message": (last_result or {}).get("message", "Admission completed."),
        "result": last_result,
    }


# ── Prescription Wizard ────────────────────────────────────────────────────────

def _run_prescription_wizard(fields: dict, user: TokenPayload) -> dict:
    """Run the Prescription wizard to completion with pre-filled form data."""
    import json
    import uuid
    from app.agents.prescription_agent import (
        prescription_agent,
        _PRESCRIPTION_SESSIONS,
        STAGE_MEDICINE, STAGE_DOSAGE, STAGE_CYCLE, STAGE_DURATION,
        STAGE_WITH_FOOD, STAGE_MORE, STAGE_NOTES, STAGE_CONFIRM, STAGE_DONE,
        _normalize_cycle, _normalize_food,
    )

    patient_id   = fields.get("patient_id", "").strip()
    medicines_raw = fields.get("medicines", "[]")
    notes        = fields.get("notes", "").strip() or "none"

    if not patient_id:
        return {"status": "error", "message": "patient_id is required for prescriptions."}

    try:
        medicines = json.loads(medicines_raw) if isinstance(medicines_raw, str) else medicines_raw
    except Exception:
        return {"status": "error", "message": "medicines must be valid JSON array, e.g. [{\"name\":\"Amoxicillin\",\"dosage\":\"500mg\",\"cycle\":\"twice\",\"duration\":\"7 days\",\"with_food\":\"after\"}]"}

    if not medicines or not isinstance(medicines, list):
        return {"status": "error", "message": "At least one medicine is required."}

    # Start the wizard — prescription agent creates its OWN uuid, ignores context session_id
    task = {
        "action": f"generate prescription for {patient_id}",
        "context": {},   # no session_id — agent creates fresh one
        "user_role": user.role.value,
        "user_id": user.sub,
        "user_department": user.department.value,
    }
    first_response = prescription_agent.handle(task)
    # Capture the actual session_id the agent generated
    sid = first_response.get("session_id")
    if not sid:
        return {"status": "error", "message": "Prescription wizard did not start a session. Check patient ID."}

    # Build the answer sequence: medicine-name → dosage → cycle → duration → with_food → more(yes/no)
    answer_queue: list[str] = []
    for i, med in enumerate(medicines):
        answer_queue.append(str(med.get("name", "")))              # STAGE_MEDICINE
        answer_queue.append(str(med.get("dosage", "1 tablet")))   # STAGE_DOSAGE
        answer_queue.append(str(med.get("cycle", "twice")))       # STAGE_CYCLE
        answer_queue.append(str(med.get("duration", "7 days")))   # STAGE_DURATION
        with_food_val = med.get("with_food", "after")
        if isinstance(with_food_val, bool):
            with_food_val = "after" if with_food_val else "any time"
        answer_queue.append(str(with_food_val))                   # STAGE_WITH_FOOD
        # After each medicine STAGE_MORE appears — say yes for all but last
        if i < len(medicines) - 1:
            answer_queue.append(medicines[i + 1].get("name", "done"))  # next medicine name goes here
        else:
            answer_queue.append("done")                           # STAGE_MORE: finish
    answer_queue.append(notes)                                    # STAGE_NOTES
    answer_queue.append("confirm")                                # STAGE_CONFIRM

    last_result = first_response
    queue_idx = 0

    for _ in range(len(answer_queue) + 5):
        if sid not in _PRESCRIPTION_SESSIONS:
            break
        stage = _PRESCRIPTION_SESSIONS[sid].get("stage", STAGE_DONE)
        if stage == STAGE_DONE:
            break
        if queue_idx >= len(answer_queue):
            break

        answer = answer_queue[queue_idx]
        queue_idx += 1

        ctx = {"session_id": sid, "message": answer}
        feed_task = {
            "action": "generate prescription",
            "context": ctx,
            "user_role": user.role.value,
            "user_id": user.sub,
            "user_department": user.department.value,
        }
        last_result = prescription_agent.handle(feed_task)
        if last_result.get("status") in ("success", "error"):
            break

    return {
        "status": (last_result or {}).get("status", "success"),
        "department": "prescription",
        "message": (last_result or {}).get("message", "Prescription created."),
        "result": last_result,
    }


# ── Encounter Wizard ───────────────────────────────────────────────────────────

def _run_encounter_wizard(fields: dict, user: TokenPayload) -> dict:
    """Run the Encounter wizard to completion with pre-filled form data."""
    import uuid
    from app.agents.encounter_agent import (
        encounter_agent,
        _ENCOUNTER_SESSIONS,
        STAGE_PATIENT_ID, STAGE_ENC_TYPE, STAGE_DEPARTMENT, STAGE_PROVIDER,
        STAGE_COMPLAINT, STAGE_DIAGNOSES, STAGE_CONFIRM, STAGE_DONE,
    )

    patient_id      = fields.get("patient_id", "").strip()
    encounter_type  = fields.get("encounter_type", "outpatient").strip().lower()
    chief_complaint = fields.get("chief_complaint", "").strip()
    department      = fields.get("department", user.department.value).strip().lower()
    notes           = fields.get("notes", "none").strip() or "none"

    if not patient_id or not chief_complaint:
        return {"status": "error", "message": "patient_id and chief_complaint are required."}

    # Start a fresh encounter wizard
    sid = str(uuid.uuid4())
    task = {
        "action": f"create encounter for {patient_id}",
        "context": {"session_id": sid},
        "user_role": user.role.value,
        "user_id": user.sub,
        "user_department": user.department.value,
    }
    first = encounter_agent.handle(task)
    # Capture actual session_id (encounter agent uses context one if provided)
    sid = first.get("session_id") or sid

    stage_answers = {
        STAGE_PATIENT_ID:  patient_id,
        STAGE_ENC_TYPE:    encounter_type,
        STAGE_DEPARTMENT:  department,
        STAGE_PROVIDER:    "none",
        STAGE_COMPLAINT:   chief_complaint,
        STAGE_DIAGNOSES:   "none",
        STAGE_CONFIRM:     "yes",
    }

    last_result = first
    for _ in range(15):
        if sid not in _ENCOUNTER_SESSIONS:
            break
        stage = _ENCOUNTER_SESSIONS[sid].get("stage", STAGE_DONE)
        if stage == STAGE_DONE:
            break
        answer = stage_answers.get(stage, "")
        ctx = {"session_id": sid, "message": answer}
        task["context"] = ctx
        task["action"] = "encounter"
        last_result = encounter_agent.handle(task)
        if last_result.get("status") in ("success", "error"):
            break

    return {
        "status": (last_result or {}).get("status", "success"),
        "department": "encounter",
        "message": (last_result or {}).get("message", "Encounter created."),
        "result": last_result,
    }
