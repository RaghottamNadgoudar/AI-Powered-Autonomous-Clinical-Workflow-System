"""
Comprehensive tests for improved intent classification and routing.
Tests the orchestrator's ability to correctly route queries to departments.
"""

import pytest
from app.core.orchestrator.orchestrator import ClinicalOrchestrator


@pytest.fixture
def orchestrator():
    """Create orchestrator instance for testing."""
    return ClinicalOrchestrator()


# ── Data Query Tests (should route to "query") ────────────────────────────────

def test_drug_availability_routes_to_query(orchestrator):
    """Drug availability queries should route to query department."""
    assert orchestrator._check_early_routing("Is paracetamol available?") == "query"
    assert orchestrator._check_early_routing("Do we have ibuprofen in stock?") == "query"
    assert orchestrator._check_early_routing("Check morphine availability") == "query"


def test_count_queries_route_to_query(orchestrator):
    """Count/how many queries should route to query department."""
    assert orchestrator._check_early_routing("How many ICU beds are free?") == "query"
    assert orchestrator._check_early_routing("How many critical patients?") == "query"
    assert orchestrator._check_early_routing("Show me all lab results") == "query"


def test_status_queries_route_to_query(orchestrator):
    """Status check queries should route to query department."""
    assert orchestrator._check_early_routing("What is the ER wait time?") == "query"
    assert orchestrator._check_early_routing("Check bed availability") == "query"
    assert orchestrator._check_early_routing("Show critical lab results") == "query"


def test_list_queries_route_to_query(orchestrator):
    """List/show queries should route to query department."""
    assert orchestrator._check_early_routing("List all patients") == "query"
    assert orchestrator._check_early_routing("Show me billing report") == "query"
    assert orchestrator._check_early_routing("Find patient records") == "query"


# ── HR Tests (should route to "hr") ───────────────────────────────────────────

def test_create_staff_routes_to_hr(orchestrator):
    """Creating staff should route to HR department."""
    assert orchestrator._check_early_routing("Create doctor Saif") == "hr"
    assert orchestrator._check_early_routing("Add a new nurse") == "hr"
    assert orchestrator._check_early_routing("Hire Dr. Smith") == "hr"


def test_staff_count_routes_to_hr(orchestrator):
    """Staff count queries should route to HR department."""
    assert orchestrator._check_early_routing("How many doctors are there?") == "hr"
    assert orchestrator._check_early_routing("How many nurses available?") == "hr"
    assert orchestrator._check_early_routing("Number of staff in ICU") == "hr"


def test_onboard_staff_routes_to_hr(orchestrator):
    """Onboarding staff should route to HR department."""
    assert orchestrator._check_early_routing("Onboard new doctor") == "hr"
    assert orchestrator._check_early_routing("Register staff member") == "hr"


# ── Patient Management Tests (should route to "patient") ──────────────────────

def test_enroll_patient_routes_to_patient(orchestrator):
    """Patient enrollment should route to patient department."""
    assert orchestrator._check_early_routing("Enroll new patient") == "patient"
    assert orchestrator._check_early_routing("Register patient John Doe") == "patient"
    assert orchestrator._check_early_routing("Admit patient") == "patient"


def test_transfer_patient_routes_to_patient(orchestrator):
    """Patient transfer should route to patient department."""
    assert orchestrator._check_early_routing("Transfer patient to ICU") == "patient"
    assert orchestrator._check_early_routing("Move patient to ER") == "patient"
    assert orchestrator._check_early_routing("Shift patient to ICU") == "patient"


def test_discharge_patient_routes_to_patient(orchestrator):
    """Patient discharge should route to patient department."""
    assert orchestrator._check_early_routing("Discharge patient") == "patient"


def test_bed_allocation_routes_to_patient(orchestrator):
    """Bed allocation should route to patient department."""
    assert orchestrator._check_early_routing("Allocate bed to patient") == "patient"
    assert orchestrator._check_early_routing("Assign bed in ICU") == "patient"


# ── Config Tests (should route to "config") ───────────────────────────────────

def test_create_role_routes_to_config(orchestrator):
    """Creating custom roles should route to config department."""
    assert orchestrator._check_early_routing("Create a physician assistant role") == "config"
    assert orchestrator._check_early_routing("Define new role") == "config"
    assert orchestrator._check_early_routing("Add custom role") == "config"


# ── ICU Tests (should route to "icu") ─────────────────────────────────────────

def test_bed_queries_route_to_icu(orchestrator):
    """Bed-related queries should route to ICU department."""
    result = orchestrator._check_early_routing("ICU bed status")
    assert result == "icu"
    
    result = orchestrator._check_early_routing("How many beds in ICU?")
    assert result == "icu"


def test_ventilator_queries_route_to_icu(orchestrator):
    """Ventilator queries should route to ICU department."""
    result = orchestrator._check_early_routing("Ventilator availability")
    assert result == "icu"


# ── Edge Cases and Ambiguous Queries ──────────────────────────────────────────

def test_ambiguous_bed_query_routes_correctly(orchestrator):
    """Ambiguous bed queries should route based on context."""
    # "How many beds" is a count query → should go to query
    result = orchestrator._check_early_routing("How many beds available?")
    # Could be query or icu, but early routing should catch it
    assert result in ["query", "icu"]


def test_staff_availability_routes_to_hr(orchestrator):
    """Staff availability should route to HR, not query."""
    assert orchestrator._check_early_routing("How many doctors available?") == "hr"
    assert orchestrator._check_early_routing("Available nurses count") == "hr"


def test_patient_with_bed_routes_to_patient(orchestrator):
    """Patient + bed context should route to patient department."""
    assert orchestrator._check_early_routing("Allocate bed to patient") == "patient"
    assert orchestrator._check_early_routing("Assign patient to bed") == "patient"


def test_create_patient_routes_to_patient(orchestrator):
    """Creating/adding patients should route to patient department."""
    assert orchestrator._check_early_routing("Create patient record") == "patient"
    assert orchestrator._check_early_routing("Add new patient") == "patient"


# ── DB Agent Tests (should route to "db") ─────────────────────────────────────

def test_create_agent_routes_to_db(orchestrator):
    """Creating database agents should route to db department."""
    assert orchestrator._check_early_routing("Create new agent") == "db"
    assert orchestrator._check_early_routing("Spawn database agent") == "db"


# ── Negative Tests (should return None for complex queries) ───────────────────

def test_complex_clinical_query_returns_none(orchestrator):
    """Complex clinical queries should not match early routing."""
    result = orchestrator._check_early_routing("Analyze patient deterioration risk")
    assert result is None


def test_multi_department_query_returns_none(orchestrator):
    """Multi-department queries should not match early routing."""
    result = orchestrator._check_early_routing("Coordinate surgery and ICU for patient")
    assert result is None


# ── Routing Consistency Tests ─────────────────────────────────────────────────

def test_similar_queries_route_consistently(orchestrator):
    """Similar queries should route to the same department."""
    queries = [
        "Is paracetamol available?",
        "Check paracetamol availability",
        "Do we have paracetamol?",
        "Paracetamol in stock?",
    ]
    results = [orchestrator._check_early_routing(q) for q in queries]
    assert all(r == "query" for r in results)


def test_staff_creation_routes_consistently(orchestrator):
    """All staff creation queries should route to HR."""
    queries = [
        "Create doctor John",
        "Add nurse Mary",
        "Hire staff member",
        "Onboard new doctor",
        "Register nurse",
    ]
    results = [orchestrator._check_early_routing(q) for q in queries]
    assert all(r == "hr" for r in results)


# ── Case Sensitivity Tests ────────────────────────────────────────────────────

def test_routing_is_case_insensitive(orchestrator):
    """Routing should work regardless of case."""
    assert orchestrator._check_early_routing("CREATE DOCTOR SAIF") == "hr"
    assert orchestrator._check_early_routing("enroll patient") == "patient"
    assert orchestrator._check_early_routing("IS PARACETAMOL AVAILABLE?") == "query"


# ── Keyword Boundary Tests ────────────────────────────────────────────────────

def test_partial_keyword_match_handled_correctly(orchestrator):
    """Partial keyword matches should be handled correctly."""
    # "doctor" in "doctoral" shouldn't trigger HR routing
    result = orchestrator._check_early_routing("Show doctoral thesis")
    # Should not match HR patterns
    assert result != "hr"


# ── Priority and Context Tests ────────────────────────────────────────────────

def test_urgent_queries_detected(orchestrator):
    """Urgent/critical queries should be detected."""
    # These should still route correctly even with urgency keywords
    assert orchestrator._check_early_routing("URGENT: Is paracetamol available?") == "query"
    assert orchestrator._check_early_routing("Emergency: Transfer patient to ICU") == "patient"


# ── Integration with Full Orchestrator ────────────────────────────────────────

@pytest.mark.asyncio
async def test_orchestrator_uses_early_routing_for_simple_queries(orchestrator):
    """Orchestrator should use early routing for simple queries."""
    from app.models.user import TokenPayload
    from app.core.auth.rbac import HospitalRole, Department
    
    user = TokenPayload(
        sub="test-user",
        email="test@hospital.com",
        full_name="Test User",
        role=HospitalRole.DOCTOR,
        department=Department.ICU,
    )
    
    # Mock the dispatch to avoid actual agent calls
    from unittest.mock import patch
    with patch("app.core.orchestrator.orchestrator.dispatch") as mock_dispatch:
        mock_dispatch.return_value = {"status": "success", "message": "Mocked response"}
        
        # This should use early routing and skip LLM classification
        result = await orchestrator._dispatch_direct("query", "Is paracetamol available?", user, None)
        
        assert result["path"] == "early_route"
        assert result["department_dispatched"] == "query"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
