"""
Tests for patient_agent.py — enrollment conversation, RBAC, bed allocation.
All DB calls are mocked.
"""

import pytest
import uuid
from unittest.mock import patch, MagicMock


# ── Enrollment Conversation Tests ─────────────────────────────────────────────

def test_enrollment_starts_with_name_question():
    from app.agents.patient_agent import PatientAgent, _PATIENT_SESSIONS
    agent = PatientAgent()
    sid = str(uuid.uuid4())

    result = agent.handle({
        "action": "enroll patient",
        "user_role": "doctor",
        "user_department": "icu",
        "user_id": "doc-1",
        "context": {"session_id": sid, "message": ""},
    })

    assert result["status"] == "conversation"
    assert result["stage"] == "collect_name"
    assert "name" in result["message"].lower()


def test_enrollment_name_advances_to_dob():
    from app.agents.patient_agent import PatientAgent, _PATIENT_SESSIONS, STAGE_DOB
    agent = PatientAgent()
    sid = str(uuid.uuid4())

    _PATIENT_SESSIONS[sid] = {"stage": "collect_name", "data": {}, "enrolled_by": "doc-1",
                               "enrolled_by_role": "doctor", "enrolled_by_dept": "icu"}

    result = agent.handle({
        "action": "enroll patient",
        "user_role": "doctor",
        "user_department": "icu",
        "user_id": "doc-1",
        "context": {"session_id": sid, "message": "Ahmed Al-Rashid"},
    })

    assert result["stage"] == STAGE_DOB
    assert "Ahmed Al-Rashid" in result["message"]


def test_enrollment_invalid_dob_rejected():
    from app.agents.patient_agent import PatientAgent, _PATIENT_SESSIONS, STAGE_DOB
    agent = PatientAgent()
    sid = str(uuid.uuid4())

    _PATIENT_SESSIONS[sid] = {"stage": STAGE_DOB, "data": {"full_name": "Ahmed"},
                               "enrolled_by": "doc-1", "enrolled_by_role": "doctor", "enrolled_by_dept": "icu"}

    result = agent.handle({
        "action": "enroll patient",
        "user_role": "doctor",
        "user_department": "icu",
        "user_id": "doc-1",
        "context": {"session_id": sid, "message": "not-a-date"},
    })

    assert result["stage"] == STAGE_DOB  # stays on same stage


def test_enrollment_valid_dob_advances():
    from app.agents.patient_agent import PatientAgent, _PATIENT_SESSIONS, STAGE_GENDER
    agent = PatientAgent()
    sid = str(uuid.uuid4())

    _PATIENT_SESSIONS[sid] = {"stage": "collect_dob", "data": {"full_name": "Ahmed"},
                               "enrolled_by": "doc-1", "enrolled_by_role": "doctor", "enrolled_by_dept": "icu"}

    result = agent.handle({
        "action": "enroll patient",
        "user_role": "doctor",
        "user_department": "icu",
        "user_id": "doc-1",
        "context": {"session_id": sid, "message": "1985-03-15"},
    })

    assert result["stage"] == STAGE_GENDER


def test_enrollment_invalid_gender_rejected():
    from app.agents.patient_agent import PatientAgent, _PATIENT_SESSIONS, STAGE_GENDER
    agent = PatientAgent()
    sid = str(uuid.uuid4())

    _PATIENT_SESSIONS[sid] = {"stage": STAGE_GENDER,
                               "data": {"full_name": "Ahmed", "date_of_birth": "1985-03-15"},
                               "enrolled_by": "doc-1", "enrolled_by_role": "doctor", "enrolled_by_dept": "icu"}

    result = agent.handle({
        "action": "enroll patient",
        "user_role": "doctor",
        "user_department": "icu",
        "user_id": "doc-1",
        "context": {"session_id": sid, "message": "unknown_gender"},
    })

    assert result["stage"] == STAGE_GENDER


def test_enrollment_blood_type_skip():
    from app.agents.patient_agent import PatientAgent, _PATIENT_SESSIONS, STAGE_EMERGENCY
    agent = PatientAgent()
    sid = str(uuid.uuid4())

    _PATIENT_SESSIONS[sid] = {
        "stage": "collect_blood_type",
        "data": {"full_name": "Ahmed", "date_of_birth": "1985-03-15", "gender": "male"},
        "enrolled_by": "doc-1", "enrolled_by_role": "doctor", "enrolled_by_dept": "icu"
    }

    result = agent.handle({
        "action": "enroll patient",
        "user_role": "doctor",
        "user_department": "icu",
        "user_id": "doc-1",
        "context": {"session_id": sid, "message": "unknown"},
    })

    assert result["stage"] == STAGE_EMERGENCY
    assert _PATIENT_SESSIONS[sid]["data"]["blood_type"] is None


def test_enrollment_cancel():
    from app.agents.patient_agent import PatientAgent, _PATIENT_SESSIONS, STAGE_CONFIRM
    agent = PatientAgent()
    sid = str(uuid.uuid4())

    _PATIENT_SESSIONS[sid] = {
        "stage": STAGE_CONFIRM,
        "data": {
            "full_name": "Ahmed", "date_of_birth": "1985-03-15", "gender": "male",
            "blood_type": "O+", "admission_type": "emergency",
            "diagnosis_description": "Chest pain",
            "assigned_department": "er", "assigned_bed": None,
        },
        "enrolled_by": "doc-1", "enrolled_by_role": "doctor", "enrolled_by_dept": "icu"
    }

    result = agent.handle({
        "action": "enroll patient",
        "user_role": "doctor",
        "user_department": "icu",
        "user_id": "doc-1",
        "context": {"session_id": sid, "message": "no"},
    })

    assert result["status"] == "success"
    assert result["result"].get("cancelled") is True
    assert sid not in _PATIENT_SESSIONS


# ── RBAC Tests ────────────────────────────────────────────────────────────────

def test_nurse_cannot_enroll_patient():
    from app.agents.patient_agent import PatientAgent
    agent = PatientAgent()

    result = agent.handle({
        "action": "enroll patient",
        "user_role": "nurse",
        "user_department": "icu",
        "user_id": "nurse-1",
        "context": {},
    })

    assert result["status"] == "error"
    assert "access denied" in result["message"].lower()


def test_admin_cannot_enroll_patient():
    from app.agents.patient_agent import PatientAgent
    agent = PatientAgent()

    result = agent.handle({
        "action": "enroll patient",
        "user_role": "admin",
        "user_department": "admin",
        "user_id": "admin-1",
        "context": {},
    })

    assert result["status"] == "error"


def test_doctor_can_start_enrollment():
    from app.agents.patient_agent import PatientAgent
    agent = PatientAgent()

    result = agent.handle({
        "action": "enroll patient",
        "user_role": "doctor",
        "user_department": "icu",
        "user_id": "doc-1",
        "context": {},
    })

    assert result["status"] == "conversation"


def test_cmo_can_start_enrollment():
    from app.agents.patient_agent import PatientAgent
    agent = PatientAgent()

    result = agent.handle({
        "action": "enroll patient",
        "user_role": "cmo",
        "user_department": "general",
        "user_id": "cmo-1",
        "context": {},
    })

    assert result["status"] == "conversation"


# ── Bed Availability Tests ────────────────────────────────────────────────────

def test_get_bed_availability_mocked():
    from app.agents.patient_agent import PatientAgent
    agent = PatientAgent()

    mock_beds = [
        {"bed_number": "ICU-001", "department": "icu", "status": "available", "ventilator_equipped": True},
        {"bed_number": "ICU-002", "department": "icu", "status": "available", "ventilator_equipped": False},
    ]

    with patch("app.agents.patient_agent.PatientAgent._find_available_bed") as mock_find:
        mock_find.return_value = mock_beds[0]

        with patch("app.services.supabase_client.get_supabase") as mock_sb:
            mock_client = MagicMock()
            mock_sb.return_value = mock_client
            mock_client.table.return_value.select.return_value.eq.return_value.eq.return_value.execute.return_value.data = mock_beds

            result = agent.handle({
                "action": "bed availability",
                "user_role": "doctor",
                "user_department": "icu",
                "user_id": "doc-1",
                "context": {"department": "icu"},
            })

    assert result["status"] == "success"


# ── Admission Type Mapping Tests ──────────────────────────────────────────────

def test_emergency_maps_to_er():
    from app.agents.patient_agent import PatientAgent
    agent = PatientAgent()
    assert agent._map_admission_to_dept("emergency") == "er"


def test_elective_maps_to_surgery():
    from app.agents.patient_agent import PatientAgent
    agent = PatientAgent()
    assert agent._map_admission_to_dept("elective") == "surgery"


def test_transfer_maps_to_icu():
    from app.agents.patient_agent import PatientAgent
    agent = PatientAgent()
    assert agent._map_admission_to_dept("transfer") == "icu"


def test_observation_maps_to_general():
    from app.agents.patient_agent import PatientAgent
    agent = PatientAgent()
    assert agent._map_admission_to_dept("observation") == "general"


# ── MRN Generation Tests ──────────────────────────────────────────────────────

def test_mrn_format():
    from app.agents.patient_agent import PatientAgent
    from datetime import datetime
    agent = PatientAgent()

    with patch("app.services.supabase_client.get_supabase") as mock_sb:
        mock_client = MagicMock()
        mock_sb.return_value = mock_client
        mock_client.table.return_value.select.return_value.like.return_value.execute.return_value.data = []

        mrn = agent._generate_mrn()

    year = datetime.now().year
    assert mrn.startswith(f"MRN-{year}-")
    parts = mrn.split("-")
    assert len(parts) == 3
    assert parts[2].isdigit()


# ── Orchestrator Routing Tests ────────────────────────────────────────────────

def test_orchestrator_routes_enroll_to_patient():
    from app.core.orchestrator.orchestrator import ClinicalOrchestrator
    orch = ClinicalOrchestrator()
    assert orch._check_early_routing("enroll new patient") == "patient"


def test_orchestrator_routes_transfer_to_patient():
    from app.core.orchestrator.orchestrator import ClinicalOrchestrator
    orch = ClinicalOrchestrator()
    assert orch._check_early_routing("transfer patient to ICU") == "patient"


def test_orchestrator_routes_discharge_to_patient():
    from app.core.orchestrator.orchestrator import ClinicalOrchestrator
    orch = ClinicalOrchestrator()
    assert orch._check_early_routing("discharge patient MRN-2026-00001") == "patient"
