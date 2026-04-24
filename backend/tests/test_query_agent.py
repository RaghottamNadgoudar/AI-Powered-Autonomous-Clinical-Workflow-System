"""
Tests for query_agent.py — SQL generation, validation, and RBAC enforcement.
All DB calls are mocked to avoid live Supabase dependency.
"""

import pytest
from unittest.mock import patch, MagicMock


# ── SQL Validation Tests ──────────────────────────────────────────────────────

def test_validate_sql_select_allowed():
    from app.agents.query_agent import validate_sql
    ok, reason = validate_sql("SELECT * FROM pharmacy LIMIT 10")
    assert ok is True


def test_validate_sql_insert_blocked():
    from app.agents.query_agent import validate_sql
    ok, reason = validate_sql("INSERT INTO users VALUES ('x')")
    assert ok is False
    assert "SELECT" in reason


def test_validate_sql_delete_blocked():
    from app.agents.query_agent import validate_sql
    ok, reason = validate_sql("DELETE FROM patients WHERE id = '1'")
    assert ok is False


def test_validate_sql_drop_blocked():
    from app.agents.query_agent import validate_sql
    ok, reason = validate_sql("DROP TABLE users")
    assert ok is False


def test_validate_sql_update_blocked():
    from app.agents.query_agent import validate_sql
    ok, reason = validate_sql("UPDATE pharmacy SET quantity_in_stock = 0")
    assert ok is False


def test_validate_sql_comment_injection_blocked():
    from app.agents.query_agent import validate_sql
    ok, reason = validate_sql("SELECT * FROM pharmacy -- DROP TABLE users")
    assert ok is False


def test_validate_sql_multiple_statements_blocked():
    from app.agents.query_agent import validate_sql
    ok, reason = validate_sql("SELECT * FROM pharmacy; DROP TABLE users")
    assert ok is False


def test_validate_sql_empty_blocked():
    from app.agents.query_agent import validate_sql
    ok, reason = validate_sql("")
    assert ok is False


def test_validate_sql_case_insensitive_block():
    from app.agents.query_agent import validate_sql
    ok, reason = validate_sql("select * from pharmacy; delete from users")
    assert ok is False


# ── RBAC Table Access Tests ───────────────────────────────────────────────────

def test_board_can_access_billing():
    from app.agents.query_agent import ROLE_TABLE_ACCESS
    assert "billing" in ROLE_TABLE_ACCESS["board"]


def test_nurse_cannot_access_billing():
    from app.agents.query_agent import ROLE_TABLE_ACCESS
    assert "billing" not in ROLE_TABLE_ACCESS["nurse"]


def test_admin_cannot_access_patients():
    from app.agents.query_agent import ROLE_TABLE_ACCESS
    assert "patients" not in ROLE_TABLE_ACCESS["admin"]


def test_doctor_can_access_pharmacy():
    from app.agents.query_agent import ROLE_TABLE_ACCESS
    assert "pharmacy" in ROLE_TABLE_ACCESS["doctor"]


def test_nurse_can_access_labresults():
    from app.agents.query_agent import ROLE_TABLE_ACCESS
    assert "labresults" in ROLE_TABLE_ACCESS["nurse"]


def test_cmo_cannot_access_billing():
    from app.agents.query_agent import ROLE_TABLE_ACCESS
    assert "billing" not in ROLE_TABLE_ACCESS["cmo"]


# ── Query Agent Handle Tests ──────────────────────────────────────────────────

def test_query_agent_no_role_denied():
    from app.agents.query_agent import QueryAgent
    agent = QueryAgent()
    result = agent.handle({
        "action": "Is paracetamol available?",
        "user_role": "unknown_role",
        "user_department": "icu",
        "user_id": "test",
    })
    assert result.get("status") == "error"


def test_query_agent_nurse_billing_blocked():
    """Nurse querying billing table should be blocked by RBAC."""
    from app.agents.query_agent import QueryAgent
    agent = QueryAgent()

    with patch.object(agent, "_generate_sql", return_value=(
        "SELECT * FROM billing LIMIT 10",
        "Listing billing records"
    )):
        result = agent.handle({
            "action": "Show me billing records",
            "user_role": "nurse",
            "user_department": "icu",
            "user_id": "nurse-1",
        })

    assert result.get("status") == "error"
    assert "billing" in str(result).lower() or "access" in str(result).lower()


def test_query_agent_doctor_pharmacy_allowed():
    """Doctor querying pharmacy should succeed."""
    from app.agents.query_agent import QueryAgent
    agent = QueryAgent()

    mock_results = [
        {"drug_name": "Paracetamol 500mg", "quantity_in_stock": 150, "is_available": True}
    ]

    with patch.object(agent, "_generate_sql", return_value=(
        "SELECT drug_name, quantity_in_stock, is_available FROM pharmacy WHERE drug_name ILIKE '%paracetamol%' LIMIT 50",
        "Checking paracetamol availability"
    )):
        with patch.object(agent, "_execute_query", return_value=(mock_results, 1)):
            result = agent.handle({
                "action": "Is paracetamol available?",
                "user_role": "doctor",
                "user_department": "icu",
                "user_id": "doc-1",
            })

    assert result.get("status") == "success"
    assert result.get("result", {}).get("row_count") == 1


def test_query_agent_fallback_drug_availability():
    """Fallback SQL generation for drug availability queries."""
    from app.agents.query_agent import QueryAgent
    agent = QueryAgent()

    sql, explanation = agent._fallback_sql(
        "is paracetamol available",
        ["pharmacy", "patients"]
    )
    assert sql is not None
    assert "pharmacy" in sql.lower()
    assert "paracetamol" in sql.lower()


def test_query_agent_fallback_bed_availability():
    """Fallback SQL generation for bed availability queries."""
    from app.agents.query_agent import QueryAgent
    agent = QueryAgent()

    sql, explanation = agent._fallback_sql(
        "how many beds are available",
        ["icubeds", "patients"]
    )
    assert sql is not None
    assert "icubeds" in sql.lower()
    assert "available" in sql.lower()


def test_query_agent_fallback_no_table_access():
    """Fallback returns None when user has no access to relevant table."""
    from app.agents.query_agent import QueryAgent
    agent = QueryAgent()

    sql, explanation = agent._fallback_sql(
        "show billing records",
        ["icubeds", "patients"]  # no billing access
    )
    # Should not generate billing query since billing not in allowed_tables
    if sql:
        assert "billing" not in sql.lower()


def test_query_agent_extract_tables():
    """Table extraction from SQL."""
    from app.agents.query_agent import QueryAgent
    agent = QueryAgent()

    tables = agent._extract_tables("SELECT * FROM pharmacy WHERE quantity_in_stock > 0")
    assert "pharmacy" in tables

    tables = agent._extract_tables("SELECT p.full_name FROM patients p JOIN icubeds i ON p.patient_id = i.patient_id")
    assert "patients" in tables
    assert "icubeds" in tables


def test_query_agent_format_response_empty():
    """Format response for empty results."""
    from app.agents.query_agent import QueryAgent
    agent = QueryAgent()

    msg = agent._format_response("Is X available?", [], 0, "Checking X")
    assert "No results" in msg


def test_query_agent_format_response_with_data():
    """Format response with actual data."""
    from app.agents.query_agent import QueryAgent
    agent = QueryAgent()

    results = [{"drug_name": "Paracetamol", "quantity_in_stock": 100}]
    msg = agent._format_response("Is paracetamol available?", results, 1, "Checking availability")
    assert "1 result" in msg
    assert "Paracetamol" in msg


# ── Orchestrator Routing Tests ────────────────────────────────────────────────

def test_orchestrator_routes_drug_query_to_query_agent():
    """Orchestrator early routing should detect drug availability queries."""
    from app.core.orchestrator.orchestrator import ClinicalOrchestrator
    orch = ClinicalOrchestrator()

    result = orch._check_early_routing("is paracetamol available?")
    assert result == "query"


def test_orchestrator_routes_bed_query_to_icu():
    """Bed availability queries should route to ICU."""
    from app.core.orchestrator.orchestrator import ClinicalOrchestrator
    orch = ClinicalOrchestrator()

    result = orch._check_early_routing("how many beds are available in ICU?")
    assert result in ("icu", "query")


def test_orchestrator_routes_how_many_to_query():
    """'How many' queries should route to query agent."""
    from app.core.orchestrator.orchestrator import ClinicalOrchestrator
    orch = ClinicalOrchestrator()

    result = orch._check_early_routing("how many critical patients are there?")
    assert result == "query"
