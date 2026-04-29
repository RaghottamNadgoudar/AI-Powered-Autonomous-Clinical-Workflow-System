"""
Tests for specific record lookup routing (ER00003, MRN-123, etc.)
"""

import pytest
from app.core.orchestrator.orchestrator import ClinicalOrchestrator


@pytest.fixture
def orchestrator():
    """Create orchestrator instance for testing."""
    return ClinicalOrchestrator()


def test_er_visit_lookup_routes_to_query(orchestrator):
    """ER visit lookups should route to query department."""
    assert orchestrator._check_early_routing("Which physician attended ER00003") == "query"
    assert orchestrator._check_early_routing("Who treated ER00001") == "query"
    assert orchestrator._check_early_routing("Show me ER00005") == "query"


def test_mrn_lookup_routes_to_query(orchestrator):
    """MRN lookups should route to query department."""
    assert orchestrator._check_early_routing("Find patient MRN-2026-00001") == "query"
    assert orchestrator._check_early_routing("Show MRN-123") == "query"


def test_icu_visit_lookup_routes_to_query(orchestrator):
    """ICU visit lookups should route to query department."""
    assert orchestrator._check_early_routing("Which doctor attended ICU00001") == "query"
    assert orchestrator._check_early_routing("Show ICU00005") == "query"


def test_bed_number_lookup_routes_to_query(orchestrator):
    """Bed number lookups should route to query department."""
    assert orchestrator._check_early_routing("Who is in bed001") == "query"
    assert orchestrator._check_early_routing("Show room123") == "query"


def test_generic_physician_query_routes_to_query(orchestrator):
    """Generic physician queries with IDs should route to query."""
    assert orchestrator._check_early_routing("Which physician attended patient001") == "query"
    assert orchestrator._check_early_routing("Who treated visit123") == "query"


def test_non_record_queries_dont_match(orchestrator):
    """Non-record queries should not match the pattern."""
    # These should not match the specific record pattern
    result = orchestrator._check_early_routing("How many doctors are there")
    assert result == "hr"  # Should match HR pattern instead
    
    result = orchestrator._check_early_routing("Show me all patients")
    assert result == "query"  # Should match generic query pattern


def test_case_insensitive_matching(orchestrator):
    """Record lookup should be case insensitive."""
    assert orchestrator._check_early_routing("WHICH PHYSICIAN ATTENDED ER00003") == "query"
    assert orchestrator._check_early_routing("which physician attended er00003") == "query"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
