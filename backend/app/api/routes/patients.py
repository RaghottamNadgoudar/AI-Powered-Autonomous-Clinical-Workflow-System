"""
Patient API routes — serves real patient data from Supabase.

Endpoints:
  GET /api/patients              — List patients with optional filters
  GET /api/patients/{id}         — Full patient profile
  GET /api/patients/{id}/history — Complete history (encounters, prescriptions, admissions)
"""

from fastapi import APIRouter, Query
from typing import Optional
import logging

from app.services.supabase_client import get_supabase

router = APIRouter()
logger = logging.getLogger(__name__)


def _safe_query(table: str, select: str = "*", filters: dict = None,
                order_by: str = None, limit: int = None) -> list[dict]:
    try:
        sb = get_supabase()
        q = sb.table(table).select(select)
        if filters:
            for col, val in filters.items():
                q = q.eq(col, val)
        if order_by:
            desc = order_by.startswith("-")
            col = order_by.lstrip("-")
            q = q.order(col, desc=desc)
        if limit:
            q = q.limit(limit)
        return q.execute().data or []
    except Exception as e:
        logger.warning(f"Patient API query failed for '{table}': {e}")
        return []


@router.get("/search", tags=["Patients"])
def search_patients(
    q: str = Query("", description="Patient name prefix to search"),
    limit: int = Query(10, ge=1, le=30),
):
    """
    Fast patient name autocomplete — returns id + name + status.
    Used by frontend dropdowns in forms and chat.
    """
    if not q or len(q.strip()) < 1:
        return {"results": []}
    try:
        sb = get_supabase()
        # ilike = case-insensitive LIKE
        rows = (
            sb.table("patients")
            .select("patient_id, full_name, status, date_of_birth, gender")
            .ilike("full_name", f"%{q.strip()}%")
            .limit(limit)
            .execute()
            .data or []
        )
        results = [
            {
                "id":     r["patient_id"],
                "name":   r["full_name"],
                "label":  f"{r['full_name']} ({r['patient_id']})",
                "status": r.get("status", ""),
                "dob":    r.get("date_of_birth", ""),
                "gender": r.get("gender", ""),
            }
            for r in rows
        ]
        return {"results": results}
    except Exception as e:
        logger.warning(f"Patient search failed: {e}")
        return {"results": []}


@router.get("/", tags=["Patients"])

def list_patients(
    status: Optional[str] = Query(None, description="Filter by status (active, discharged, etc.)"),
    department: Optional[str] = Query(None, description="Filter by department"),
    doctor_id: Optional[str] = Query(None, description="Filter by attending doctor"),
    search: Optional[str] = Query(None, description="Search by name, patient_id, or notes"),
    limit: int = Query(100, ge=1, le=500),
):
    """
    List patients from the real patients table.
    Joins with admissions to get current department/bed/status.
    """
    sb = get_supabase()

    # Fetch patients
    try:
        q = sb.table("patients").select("*").order("created_at", desc=True).limit(limit)
        if status:
            q = q.eq("status", status)
        patients = q.execute().data or []
    except Exception as e:
        logger.error(f"Failed to fetch patients: {e}")
        patients = []

    if not patients:
        return {"patients": [], "total": 0, "stats": _empty_stats()}

    patient_ids = [p["patient_id"] for p in patients]

    # Fetch active admissions for these patients
    admissions = []
    try:
        admissions = sb.table("admissions").select("*").in_("patient_id", patient_ids).execute().data or []
    except Exception:
        pass

    # Build admission lookup — latest admission per patient
    admission_map: dict[str, dict] = {}
    for a in sorted(admissions, key=lambda x: x.get("admission_datetime", ""), reverse=True):
        pid = a["patient_id"]
        if pid not in admission_map:
            admission_map[pid] = a

    # Fetch encounter counts per patient
    encounter_counts: dict[str, int] = {}
    try:
        encounters = sb.table("encounters").select("patient_id").in_("patient_id", patient_ids).execute().data or []
        for e in encounters:
            pid = e["patient_id"]
            encounter_counts[pid] = encounter_counts.get(pid, 0) + 1
    except Exception:
        pass

    # Fetch prescription counts per patient
    rx_counts: dict[str, int] = {}
    try:
        rxs = sb.table("prescriptions").select("patient_id").in_("patient_id", patient_ids).execute().data or []
        for r in rxs:
            pid = r["patient_id"]
            rx_counts[pid] = rx_counts.get(pid, 0) + 1
    except Exception:
        pass

    # Enrich patients with admission data
    enriched = []
    for p in patients:
        pid = p["patient_id"]
        adm = admission_map.get(pid, {})
        entry = {
            **p,
            "department": adm.get("department", "general"),
            "bed_id": adm.get("bed_id"),
            "room": adm.get("bed_id", "—"),
            "admission_status": adm.get("admission_status", "none"),
            "admission_date": adm.get("admission_datetime"),
            "attending_doctor": adm.get("attending_doctor"),
            "attending_nurse": adm.get("attending_nurse"),
            "chief_complaint": adm.get("chief_complaint", ""),
            "acuity_score": adm.get("acuity_score"),
            "encounter_count": encounter_counts.get(pid, 0),
            "prescription_count": rx_counts.get(pid, 0),
        }
        enriched.append(entry)

    # Apply additional filters
    if department:
        enriched = [p for p in enriched if p.get("department", "").lower() == department.lower()]
    if doctor_id:
        enriched = [p for p in enriched if (p.get("attending_doctor") or "").lower() == doctor_id.lower()]
    if search:
        s = search.lower()
        enriched = [p for p in enriched if (
            s in (p.get("patient_id") or "").lower() or
            s in (p.get("full_name") or "").lower() or
            s in (p.get("chief_complaint") or "").lower() or
            s in (p.get("medical_notes") or "").lower()
        )]

    # Compute stats — pull doctors from users table (not admissions, which may have nulls)
    doctors_list: list[dict] = []
    try:
        doc_rows = sb.table("users").select("id, full_name, department").eq("role", "doctor").eq("is_active", True).execute().data or []
        doctors_list = [{"id": r["id"], "name": r["full_name"], "department": r.get("department", "")} for r in doc_rows]
    except Exception as e:
        logger.warning(f"Could not fetch doctors: {e}")

    stats = {
        "total": len(enriched),
        "active": sum(1 for p in enriched if p.get("status") == "active"),
        "discharged": sum(1 for p in enriched if p.get("status") == "discharged"),
        "admitted": sum(1 for p in enriched if p.get("admission_status") == "active"),
        "departments": sorted(list(set(p.get("department", "general") for p in enriched))),
        # doctors: list of {id, name} objects for the dropdown
        "doctors": doctors_list,
    }

    return {"patients": enriched, "total": len(enriched), "stats": stats}


def _empty_stats():
    return {"total": 0, "active": 0, "discharged": 0, "admitted": 0, "departments": [], "doctors": []}


@router.get("/{patient_id}", tags=["Patients"])
def get_patient(patient_id: str):
    """Full patient profile with latest admission info."""
    sb = get_supabase()

    patients = _safe_query("patients", "*", {"patient_id": patient_id})
    if not patients:
        return {"error": "Patient not found"}
    patient = patients[0]

    # Latest admission
    admissions = _safe_query("admissions", "*", {"patient_id": patient_id}, order_by="-admission_datetime", limit=1)
    admission = admissions[0] if admissions else {}

    return {
        "patient": {
            **patient,
            "department": admission.get("department", "general"),
            "bed_id": admission.get("bed_id"),
            "admission_status": admission.get("admission_status", "none"),
            "admission_date": admission.get("admission_datetime"),
            "attending_doctor": admission.get("attending_doctor"),
            "attending_nurse": admission.get("attending_nurse"),
            "chief_complaint": admission.get("chief_complaint", ""),
            "acuity_score": admission.get("acuity_score"),
        }
    }


@router.get("/{patient_id}/history", tags=["Patients"])
def get_patient_history(patient_id: str):
    """
    Complete patient history: encounters, admissions, prescriptions.
    Returns everything a doctor needs to see at a glance.
    """
    sb = get_supabase()

    # Patient basics
    patients = _safe_query("patients", "*", {"patient_id": patient_id})
    patient = patients[0] if patients else {}

    # All admissions
    admissions = _safe_query("admissions", "*", {"patient_id": patient_id}, order_by="-admission_datetime")

    # All encounters
    encounters = _safe_query("encounters", "*", {"patient_id": patient_id}, order_by="-encounter_date")

    # All prescriptions
    prescriptions = _safe_query("prescriptions", "*", {"patient_id": patient_id}, order_by="-created_at")

    # Build a unified timeline
    timeline = []

    for a in admissions:
        timeline.append({
            "type": "admission",
            "date": a.get("admission_datetime"),
            "title": f"Admitted to {(a.get('department') or 'unknown').upper()}",
            "subtitle": a.get("chief_complaint", ""),
            "status": a.get("admission_status", ""),
            "details": {
                "bed": a.get("bed_id"),
                "doctor": a.get("attending_doctor"),
                "nurse": a.get("attending_nurse"),
                "acuity": a.get("acuity_score"),
                "discharge": a.get("discharge_datetime"),
            },
        })

    for e in encounters:
        timeline.append({
            "type": "encounter",
            "date": e.get("encounter_date"),
            "title": f"{(e.get('encounter_type') or 'visit').title()} — {(e.get('facility_department') or 'general').upper()}",
            "subtitle": e.get("chief_complaint", ""),
            "status": e.get("status", ""),
            "details": {
                "provider": e.get("provider_name"),
                "diagnosis_codes": e.get("diagnosis_codes", []),
                "notes": e.get("notes"),
            },
        })

    for rx in prescriptions:
        meds = rx.get("medicines", []) or []
        med_names = ", ".join(m.get("name", "?") for m in meds[:4])
        if len(meds) > 4:
            med_names += f" +{len(meds)-4} more"
        timeline.append({
            "type": "prescription",
            "date": rx.get("created_at"),
            "title": f"Prescription {rx.get('prescription_id', '')}",
            "subtitle": med_names,
            "status": rx.get("status", "active"),
            "details": {
                "medicines": meds,
                "notes": rx.get("notes"),
                "doctor_id": rx.get("doctor_id"),
                "prescription_id": rx.get("prescription_id"),
            },
        })

    # Sort timeline by date, newest first
    timeline.sort(key=lambda t: t.get("date") or "", reverse=True)

    return {
        "patient": patient,
        "admissions": admissions,
        "encounters": encounters,
        "prescriptions": prescriptions,
        "timeline": timeline,
        "summary": {
            "total_admissions": len(admissions),
            "total_encounters": len(encounters),
            "total_prescriptions": len(prescriptions),
            "active_admission": next((a for a in admissions if a.get("admission_status") == "active"), None),
        },
    }
