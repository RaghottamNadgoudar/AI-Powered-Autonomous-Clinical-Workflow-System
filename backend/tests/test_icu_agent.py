"""
Tests for the ICU Agent — bed management, ventilator allocation, escalation.
"""

import pytest
from app.agents.icu_agent import ICUAgent, ICU_BEDS, VENTILATORS, ICU_ESCALATION_THRESHOLD


@pytest.fixture
def agent():
    """Fresh ICU agent for each test."""
    return ICUAgent()


# ── Status Tests ──────────────────────────────────────────────────────────────

def test_icu_status_returns_bed_counts(agent):
    """Status must include occupied, available, and total bed counts."""
    result = agent.handle({"action": "get icu status", "priority": "low", "context": {}})
    beds = result["result"]["beds"]
    assert "total" in beds
    assert "occupied" in beds
    assert "available" in beds
    assert beds["total"] == 20  # We seeded 20 beds


def test_icu_status_includes_ventilators(agent):
    """Status must include ventilator counts."""
    result = agent.handle({"action": "capacity overview", "priority": "low", "context": {}})
    assert "ventilators" in result["result"]


def test_icu_utilization_is_percentage(agent):
    """Utilization must be between 0 and 100."""
    result = agent.handle({"action": "status", "priority": "low", "context": {}})
    pct = result["result"]["beds"]["utilization_pct"]
    assert 0 <= pct <= 100


def test_escalation_flag_set_when_over_threshold(agent):
    """If utilization >= 85%, critical_threshold_reached must be True."""
    # Force all beds to occupied
    for bed in ICU_BEDS:
        bed["status"] = "occupied"
        bed["patient_id"] = "PT-FORCED"

    result = agent.handle({"action": "status", "priority": "low", "context": {}})
    assert result["result"]["beds"]["utilization_pct"] == 100.0
    assert result["result"]["critical_threshold_reached"] is True
    assert result["status"] == "alert"  # Must return alert status


# ── Bed Management Tests ──────────────────────────────────────────────────────

def test_bed_allocation_returns_bed_id(agent):
    """Allocating a bed should return the assigned bed ID."""
    # Ensure at least one bed is available
    ICU_BEDS[0]["status"] = "available"
    ICU_BEDS[0]["patient_id"] = None

    result = agent.handle({
        "action": "allocate bed for patient",
        "priority": "high",
        "context": {"patient_id": "PT-TEST-01", "acuity_score": 8},
    })
    assert result["status"] == "success"
    assert "bed_assigned" in result["result"]
    assert result["result"]["patient_id"] == "PT-TEST-01"


def test_bed_allocation_marks_bed_occupied(agent):
    """After allocation, the bed should be marked as occupied."""
    ICU_BEDS[1]["status"] = "available"
    ICU_BEDS[1]["patient_id"] = None
    bed_id = ICU_BEDS[1]["id"]

    agent.handle({
        "action": "admit patient",
        "priority": "high",
        "context": {"patient_id": "PT-TEST-02"},
    })
    assert ICU_BEDS[1]["status"] == "occupied"


def test_no_beds_returns_transfer_candidates(agent):
    """When no beds available, should return transfer candidates instead."""
    # Fill all beds
    for i, bed in enumerate(ICU_BEDS):
        bed["status"] = "occupied"
        bed["patient_id"] = f"PT-FULL-{i}"
        bed["acuity_score"] = 3  # Low acuity = transferable
        bed["hours_admitted"] = 48

    result = agent.handle({
        "action": "allocate bed",
        "priority": "critical",
        "context": {},
    })
    assert result["status"] == "alert"
    assert "transfer_candidates" in result["result"]


# ── Ventilator Tests ──────────────────────────────────────────────────────────

def test_ventilator_allocation_assigns_unit(agent):
    """Allocating a ventilator should return its ID."""
    VENTILATORS[0]["status"] = "available"
    VENTILATORS[0]["patient_id"] = None

    result = agent.handle({
        "action": "assign ventilator to patient",
        "priority": "critical",
        "context": {"patient_id": "PT-VENT-01"},
    })
    assert result["status"] == "success"
    assert "ventilator_assigned" in result["result"]


def test_no_ventilators_triggers_alert(agent):
    """If all ventilators are in use, must return alert status."""
    for v in VENTILATORS:
        v["status"] = "in_use"
        v["patient_id"] = "PT-BUSY"

    result = agent.handle({
        "action": "assign ventilator",
        "priority": "critical",
        "context": {},
    })
    assert result["status"] == "alert"
    assert any("ventilator" in a.lower() for a in result["alerts"])


# ── Acuity Tests ──────────────────────────────────────────────────────────────

def test_acuity_score_to_risk_critical():
    agent = ICUAgent()
    assert agent._acuity_to_risk(9) == "critical"
    assert agent._acuity_to_risk(8) == "critical"


def test_acuity_score_to_risk_high():
    agent = ICUAgent()
    assert agent._acuity_to_risk(7) == "high"
    assert agent._acuity_to_risk(6) == "high"


def test_acuity_score_to_risk_low():
    agent = ICUAgent()
    assert agent._acuity_to_risk(2) == "low"


def test_acuity_score_none_returns_unknown():
    agent = ICUAgent()
    assert agent._acuity_to_risk(None) == "unknown"


# ── Escalation Tests ──────────────────────────────────────────────────────────

def test_escalation_handler_returns_recommended_actions(agent):
    """Escalation must return a list of recommended actions for the CMO."""
    result = agent.handle({
        "action": "escalate critical situation",
        "priority": "critical",
        "context": {},
    })
    assert result["status"] == "alert"
    assert "recommended_actions" in result["result"]
    assert len(result["result"]["recommended_actions"]) > 0


def test_agent_status_tracks_tasks_handled(agent):
    """Task counter should increment on each handled task."""
    initial = agent._tasks_handled
    agent.handle({"action": "status", "priority": "low", "context": {}})
    assert agent._tasks_handled == initial + 1
