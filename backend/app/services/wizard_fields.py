"""
Wizard Form Definitions — metadata for form-based wizard input.

Each wizard agent has a set of fields the user can fill in at once
instead of going through the chat-based step-by-step flow.

IMPORTANT: Use only the departments/options each agent actually accepts,
not the full system enum (which includes config, hr, db, etc.)
"""

from app.core.auth.rbac import HospitalRole

# ── Role values (excluding system-only roles not relevant to staff creation) ──
STAFF_ROLES = [r.value for r in HospitalRole]

# ── Clinical departments only (what patients and staff operate in) ────────────
CLINICAL_DEPTS = ["icu", "er", "general", "surgery", "radiology", "lab", "pharmacy"]

# ── Admission departments (subset — only those the admission agent accepts) ───
ADMISSION_DEPTS = ["icu", "er", "general"]

# ── Encounter departments ─────────────────────────────────────────────────────
ENCOUNTER_DEPTS = ["icu", "er", "general", "surgery", "radiology", "lab"]

# ── Patient gender options ────────────────────────────────────────────────────
VALID_GENDERS = ["M", "F", "Other"]

# ── Blood types ───────────────────────────────────────────────────────────────
VALID_BLOOD_TYPES = ["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-", "Unknown"]

# ── Encounter types ───────────────────────────────────────────────────────────
ENCOUNTER_TYPES = ["inpatient", "outpatient", "emergency"]

# ── Acuity scale (matches admission_agent: 1-10) ─────────────────────────────
ACUITY_OPTIONS = ["1", "2", "3", "4", "5", "6", "7", "8", "9", "10"]
ACUITY_LABELS  = {
    "1": "1 — Minimal",
    "2": "2 — Minor",
    "3": "3 — Moderate",
    "4": "4 — Serious",
    "5": "5 — Significant",
    "6": "6 — Major",
    "7": "7 — Severe",
    "8": "8 — Critical",
    "9": "9 — Life-threatening",
    "10": "10 — Resuscitation",
}


WIZARD_DEFINITIONS: dict[str, dict] = {
    "hr": {
        "title": "Staff Onboarding",
        "description": "Create a new staff member account",
        "icon": "user-plus",
        "fields": [
            {
                "key": "full_name",
                "label": "Full Name",
                "type": "text",
                "required": True,
                "placeholder": "e.g. Dr. Rajath Kumar",
                "group": "Personal Info",
            },
            {
                "key": "contact_email",
                "label": "Personal Email",
                "type": "email",
                "required": True,
                "placeholder": "e.g. rajath@gmail.com — credentials sent here",
                "group": "Personal Info",
            },
            {
                "key": "role",
                "label": "Role",
                "type": "select",
                "required": True,
                "options": STAFF_ROLES,
                "group": "Assignment",
            },
            {
                "key": "department",
                "label": "Primary Department",
                "type": "select",
                "required": True,
                "options": CLINICAL_DEPTS,
                "group": "Assignment",
            },
            {
                "key": "allowed_departments",
                "label": "Allowed Departments",
                "type": "text",
                "required": False,
                "placeholder": "Comma-separated dept names, 'all', or 'same' (default)",
                "group": "Access Control",
            },
            {
                "key": "restricted_departments",
                "label": "Restricted Departments",
                "type": "text",
                "required": False,
                "placeholder": "Comma-separated dept names, or 'none' (default)",
                "group": "Access Control",
            },
            {
                "key": "custom_instructions",
                "label": "Custom AI Instructions",
                "type": "textarea",
                "required": False,
                "placeholder": "e.g. Do not discuss financial data",
                "group": "Access Control",
            },
        ],
    },

    "admission": {
        "title": "Patient Admission",
        "description": "Admit a new or existing patient",
        "icon": "bed-double",
        "fields": [
            {
                "key": "patient_type",
                "label": "Patient Type",
                "type": "select",
                "required": True,
                "options": ["new", "existing"],
                "group": "Patient",
            },
            {
                "key": "patient_id",
                "label": "Patient ID (existing only)",
                "type": "patient_id",
                "required": False,
                "placeholder": "Type patient name to search...",
                "group": "Patient",
            },
            {
                "key": "full_name",
                "label": "Full Name",
                "type": "text",
                "required": False,
                "placeholder": "e.g. John Doe (not needed for existing patients)",
                "group": "Patient",
            },
            {
                "key": "date_of_birth",
                "label": "Date of Birth",
                "type": "date",
                "required": False,
                "group": "Patient",
            },
            {
                "key": "gender",
                "label": "Gender",
                "type": "select",
                "required": False,
                "options": VALID_GENDERS,
                "group": "Patient",
            },
            {
                "key": "blood_type",
                "label": "Blood Group",
                "type": "select",
                "required": False,
                "options": VALID_BLOOD_TYPES,
                "group": "Patient",
            },
            {
                "key": "contact_number",
                "label": "Emergency Contact",
                "type": "tel",
                "required": False,
                "placeholder": "e.g. +91 9876543210 (or leave blank)",
                "group": "Patient",
            },
            {
                "key": "department",
                "label": "Admitting Department",
                "type": "select",
                "required": True,
                "options": ADMISSION_DEPTS,
                "group": "Admission",
            },
            {
                "key": "chief_complaint",
                "label": "Chief Complaint",
                "type": "textarea",
                "required": True,
                "placeholder": "Primary reason for admission",
                "group": "Admission",
            },
            {
                "key": "acuity_score",
                "label": "Acuity Score (1–10)",
                "type": "select",
                "required": True,
                "options": [f"{k} — {v.split('—')[1].strip()}" for k, v in ACUITY_LABELS.items()],
                "group": "Admission",
            },
            {
                "key": "notify_doctor_email",
                "label": "Notify Doctor via Email?",
                "type": "select",
                "required": False,
                "options": ["no", "yes"],
                "group": "Notification",
                "description": "If yes, an email alert will be sent to the department doctor. Recipient chosen in chat after submission.",
            },
        ],
    },

    "prescription": {
        "title": "Create Prescription",
        "description": "Generate a prescription for a patient",
        "icon": "pill",
        "fields": [
            {
                "key": "patient_id",
                "label": "Patient ID",
                "type": "patient_id",
                "required": True,
                "placeholder": "Type patient name to search...",
                "group": "Patient",
            },
            {
                "key": "medicines",
                "label": "Medicines",
                "type": "medicines",
                "required": True,
                "placeholder": "",
                "group": "Prescription",
            },
            {
                "key": "notes",
                "label": "Additional Notes",
                "type": "textarea",
                "required": False,
                "placeholder": "e.g. Follow up after 7 days. Avoid alcohol.",
                "group": "Prescription",
            },
        ],
    },

    "encounter": {
        "title": "Create Encounter",
        "description": "Create a clinical visit record",
        "icon": "stethoscope",
        "fields": [
            {
                "key": "patient_id",
                "label": "Patient ID",
                "type": "patient_id",
                "required": True,
                "placeholder": "Type patient name to search...",
                "group": "Patient",
            },
            {
                "key": "encounter_type",
                "label": "Encounter Type",
                "type": "select",
                "required": True,
                "options": ENCOUNTER_TYPES,
                "group": "Visit",
            },
            {
                "key": "chief_complaint",
                "label": "Chief Complaint",
                "type": "textarea",
                "required": True,
                "placeholder": "Primary reason for the visit",
                "group": "Visit",
            },
            {
                "key": "department",
                "label": "Department",
                "type": "select",
                "required": True,
                "options": ENCOUNTER_DEPTS,
                "group": "Visit",
            },
            {
                "key": "notes",
                "label": "Clinical Notes",
                "type": "textarea",
                "required": False,
                "placeholder": "Additional clinical observations (optional)",
                "group": "Visit",
            },
        ],
    },
}


def get_wizard_fields(department: str) -> dict | None:
    """Get wizard field definitions for a department, or None if not a wizard agent."""
    return WIZARD_DEFINITIONS.get(department)
