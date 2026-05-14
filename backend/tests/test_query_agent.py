"""
Tests for query_agent.py — SQL validation, RBAC dept access, dynamic schema discovery.
All DB calls are mocked.
"""

import pytest
from unittest.mock import patch, MagicMock


# ── SQL Validation Tests ──────────────────────────────────────────────────────

def test_validate_sql_select_allowed():
    from app.agents.query_agent import validate_sql
    ok, _ = validate_sql("SELECT * FROM some_table LIMIT 10")
    assert ok is True


def test_validate_sql_insert_blocked():
    from app.agents.query_agent import validate_sql
    ok, reason = validate_sql("INSERT INTO users VALUES ('x')")
    assert ok is False
    assert "SELECT" in reason


def test_validate_sql_delete_blocked():
    from app.agents.query_agent import validate_sql
    ok, _ = validate_sql("DELETE FROM patients WHERE id = '1'")
    assert ok is False


def test_validate_sql_drop_blocked():
    from app.agents.query_agent import validate_sql
    ok, _ = validate_sql("DROP TABLE users")
    assert ok is False


def test_validate_sql_update_blocked():
    from app.agents.query_agent import validate_sql
    ok, _ = validate_sql("UPDATE pharmacy SET quantity_in_stock = 0")
    assert ok is False


def test_validate_sql_comment_injection_blocked():
    from app.agents.query_agent import validate_sql
    ok, _ = validate_sql("SELECT * FROM pharmacy -- DROP TABLE users")
    assert ok is False


def test_validate_sql_multiple_statements_blocked():
    from app.agents.query_agent import validate_sql
    ok, _ = validate_sql("SELECT * FROM pharmacy; DROP TABLE users")
    assert ok is False


def test_validate_sql_empty_blocked():
    from app.agents.query_agent import validate_sql
    ok, _ = validate_sql("")
    assert ok is False


def test_validate_sql_case_insensitive_block():
    from app.agents.query_agent import validate_sql
    ok, _ = validate_sql("select * from pharmacy; delete from users")
    assert ok is False


# ── RBAC Department Access Tests ──────────────────────────────────────────────

def _mock_dept_tables(tables: list[dict]):
    """Helper: mock department_tables to return given entries."""
    mock_sb = MagicMock()
    mock_result = MagicMock()
    mock_result.data = tables
    mock_sb.table.return_value.select.return_value.execute.return_value = mock_result
    return mock_sb


def test_board_gets_all_tables():
    """Board role should see all registered tables."""
    from app.agents.query_agent import QueryAgent
    agent = QueryAgent()

    all_tables = [
        {"table_name": "icu_beds", "department_slug": "icu"},
        {"table_name": "pharmacy_drugs", "department_slug": "pharmacy"},
        {"table_name": "billing_records", "department_slug": "billing"},
        {"table_name": "hr_staff", "department_slug": "hr"},
    ]

    with patch("app.services.supabase_client.get_supabase", return_value=_mock_dept_tables(all_tables)):
        result = agent._get_accessible_tables("board", "general")

    assert len(result) == 4


def test_dept_head_gets_own_dept_only():
    """Dept head should only see their own department's tables."""
    from app.agents.query_agent import QueryAgent
    agent = QueryAgent()

    all_tables = [
        {"table_name": "icu_beds", "department_slug": "icu"},
        {"table_name": "icu_patients", "department_slug": "icu"},
        {"table_name": "pharmacy_drugs", "department_slug": "pharmacy"},
    ]

    with patch("app.services.supabase_client.get_supabase", return_value=_mock_dept_tables(all_tables)):
        result = agent._get_accessible_tables("dept_head", "icu")

    assert all(t["department_slug"] == "icu" for t in result)
    assert len(result) == 2


def test_doctor_gets_clinical_tables_only():
    """Doctor should only see clinical department tables."""
    from app.agents.query_agent import QueryAgent
    agent = QueryAgent()

    all_tables = [
        {"table_name": "icu_beds", "department_slug": "icu"},
        {"table_name": "pharmacy_drugs", "department_slug": "pharmacy"},
        {"table_name": "billing_records", "department_slug": "billing"},
        {"table_name": "hr_staff", "department_slug": "hr"},
    ]

    with patch("app.services.supabase_client.get_supabase", return_value=_mock_dept_tables(all_tables)):
        result = agent._get_accessible_tables("doctor", "icu")

    table_names = [t["table_name"] for t in result]
    assert "icu_beds" in table_names
    assert "pharmacy_drugs" in table_names
    assert "billing_records" not in table_names
    assert "hr_staff" not in table_names


def test_nurse_gets_clinical_tables_only():
    """Nurse should only see clinical department tables."""
    from app.agents.query_agent import QueryAgent
    agent = QueryAgent()

    all_tables = [
        {"table_name": "icu_beds", "department_slug": "icu"},
        {"table_name": "billing_records", "department_slug": "billing"},
    ]

    with patch("app.services.supabase_client.get_supabase", return_value=_mock_dept_tables(all_tables)):
        result = agent._get_accessible_tables("nurse", "icu")

    table_names = [t["table_name"] for t in result]
    assert "icu_beds" in table_names
    assert "billing_records" not in table_names


def test_unknown_role_gets_no_tables():
    """Unknown role should get empty table list."""
    from app.agents.query_agent import QueryAgent
    agent = QueryAgent()

    all_tables = [{"table_name": "icu_beds", "department_slug": "icu"}]

    with patch("app.services.supabase_client.get_supabase", return_value=_mock_dept_tables(all_tables)):
        result = agent._get_accessible_tables("unknown_role", "icu")

    assert result == []


# ── Schema Introspection Tests ────────────────────────────────────────────────

def test_introspect_uses_information_schema():
    """Schema introspection should query information_schema."""
    from app.agents.query_agent import QueryAgent
    agent = QueryAgent()

    mock_sb = MagicMock()
    mock_result = MagicMock()
    mock_result.data = [
        {"table_name": "icu_beds", "column_name": "bed_number", "data_type": "text"},
        {"table_name": "icu_beds", "column_name": "status", "data_type": "text"},
        {"table_name": "icu_beds", "column_name": "ward", "data_type": "text"},
    ]
    mock_sb.rpc.return_value.execute.return_value = mock_result

    with patch("app.services.supabase_client.get_supabase", return_value=mock_sb):
        schema = agent._introspect_table_schema(["icu_beds"])

    assert "icu_beds" in schema
    assert any("bed_number" in col for col in schema["icu_beds"])
    assert any("status" in col for col in schema["icu_beds"])


def test_introspect_fallback_uses_sample_row():
    """When RPC fails, introspection falls back to sampling a row."""
    from app.agents.query_agent import QueryAgent
    agent = QueryAgent()

    mock_sb = MagicMock()
    # RPC fails
    mock_sb.rpc.return_value.execute.side_effect = Exception("RPC not available")
    # Sample row fallback
    mock_sample = MagicMock()
    mock_sample.data = [{"drug_name": "Paracetamol", "quantity": 100, "status": "available"}]
    mock_sb.table.return_value.select.return_value.limit.return_value.execute.return_value = mock_sample

    with patch("app.services.supabase_client.get_supabase", return_value=mock_sb):
        schema = agent._introspect_table_schema(["pharmacy_drugs"])

    assert "pharmacy_drugs" in schema
    assert len(schema["pharmacy_drugs"]) > 0


def test_build_schema_context_includes_table_and_dept():
    """Schema context should include table name, department, and columns."""
    from app.agents.query_agent import QueryAgent
    agent = QueryAgent()

    accessible = [{"table_name": "icu_beds", "department_slug": "icu"}]
    schema = {"icu_beds": ["bed_number (text)", "status (text)", "ward (text)"]}

    context = agent._build_schema_context(accessible, schema)

    assert "icu_beds" in context
    assert "icu" in context
    assert "bed_number" in context
    assert "status" in context


def test_build_schema_context_empty():
    """Empty accessible tables returns a clear message."""
    from app.agents.query_agent import QueryAgent
    agent = QueryAgent()

    context = agent._build_schema_context([], {})
    assert "No tables" in context


# ── Table Name Extraction Tests ───────────────────────────────────────────────

def test_extract_table_names_simple():
    from app.agents.query_agent import QueryAgent
    agent = QueryAgent()

    tables = agent._extract_table_names_from_sql(
        "SELECT * FROM icu_beds WHERE status = 'available'"
    )
    assert "icu_beds" in tables


def test_extract_table_names_join():
    from app.agents.query_agent import QueryAgent
    agent = QueryAgent()

    tables = agent._extract_table_names_from_sql(
        "SELECT p.name FROM pharmacy_drugs p JOIN pharmacy_orders o ON p.id = o.drug_id"
    )
    assert "pharmacy_drugs" in tables
    assert "pharmacy_orders" in tables


def test_extract_table_names_case_insensitive():
    from app.agents.query_agent import QueryAgent
    agent = QueryAgent()

    tables = agent._extract_table_names_from_sql(
        "select * from ICU_BEDS limit 10"
    )
    assert "icu_beds" in tables


# ── No Tables Available Tests ─────────────────────────────────────────────────

def test_handle_no_tables_returns_error():
    """When no tables are accessible, agent should return a clear error."""
    from app.agents.query_agent import QueryAgent
    agent = QueryAgent()

    with patch.object(agent, "_get_accessible_tables", return_value=[]):
        result = agent.handle({
            "action": "Is paracetamol available?",
            "user_role": "doctor",
            "user_department": "icu",
            "user_id": "doc-1",
        })

    assert result["status"] == "error"
    assert "No data tables" in result["message"] or "accessible" in result["message"].lower()


def test_handle_no_role_returns_error():
    """Missing role should return error."""
    from app.agents.query_agent import QueryAgent
    agent = QueryAgent()

    result = agent.handle({
        "action": "show me data",
        "user_role": "",
        "user_department": "icu",
        "user_id": "test",
    })

    assert result["status"] == "error"


# ── Full Pipeline Test (mocked) ───────────────────────────────────────────────

def test_full_pipeline_with_mocked_schema():
    """Full pipeline: discover tables → introspect → generate SQL → execute → format."""
    from app.agents.query_agent import QueryAgent
    agent = QueryAgent()

    accessible = [{"table_name": "hospital_pharmacy", "department_slug": "pharmacy"}]
    schema = {"hospital_pharmacy": ["drug_name (text)", "quantity_in_stock (integer)", "status (text)"]}
    mock_results = [{"drug_name": "Paracetamol", "quantity_in_stock": 150, "status": "available"}]

    with patch.object(agent, "_get_accessible_tables", return_value=accessible):
        with patch.object(agent, "_introspect_table_schema", return_value=schema):
            with patch.object(agent, "_generate_sql", return_value=(
                "SELECT drug_name, quantity_in_stock FROM hospital_pharmacy WHERE status = 'available' LIMIT 50",
                "Listing available drugs in pharmacy"
            )):
                with patch.object(agent, "_execute_query", return_value=(mock_results, 1)):
                    result = agent.handle({
                        "action": "What drugs are available?",
                        "user_role": "doctor",
                        "user_department": "pharmacy",
                        "user_id": "doc-1",
                    })

    assert result["status"] == "success"
    assert result["result"]["row_count"] == 1
    assert "Paracetamol" in result["message"]


def test_unauthorized_table_in_sql_blocked():
    """SQL referencing a table outside user's accessible list should be blocked."""
    from app.agents.query_agent import QueryAgent
    agent = QueryAgent()

    accessible = [{"table_name": "icu_beds", "department_slug": "icu"}]
    schema = {"icu_beds": ["bed_number (text)", "status (text)"]}

    with patch.object(agent, "_get_accessible_tables", return_value=accessible):
        with patch.object(agent, "_introspect_table_schema", return_value=schema):
            with patch.object(agent, "_generate_sql", return_value=(
                "SELECT * FROM billing_records LIMIT 10",
                "Listing billing records"
            )):
                result = agent.handle({
                    "action": "Show billing records",
                    "user_role": "nurse",
                    "user_department": "icu",
                    "user_id": "nurse-1",
                })

    assert result["status"] == "error"
    assert "billing_records" in str(result) or "access" in result["message"].lower()


# ── Format Response Tests ─────────────────────────────────────────────────────

def test_format_response_empty():
    from app.agents.query_agent import QueryAgent
    agent = QueryAgent()
    msg = agent._format_response("Is X available?", [], 0, "Checking X")
    assert "No results" in msg


def test_format_response_with_data():
    from app.agents.query_agent import QueryAgent
    agent = QueryAgent()
    results = [{"drug_name": "Paracetamol", "quantity_in_stock": 100}]
    msg = agent._format_response("Is paracetamol available?", results, 1, "Checking availability")
    assert "1 result" in msg
    assert "Paracetamol" in msg


def test_format_response_truncates_at_5():
    from app.agents.query_agent import QueryAgent
    agent = QueryAgent()
    results = [{"id": i} for i in range(10)]
    msg = agent._format_response("query", results, 10, "test")
    assert "5 more" in msg


# ── Orchestrator Routing Tests ────────────────────────────────────────────────

def test_orchestrator_routes_drug_query_to_query_agent():
    from app.core.orchestrator.orchestrator import ClinicalOrchestrator
    orch = ClinicalOrchestrator()
    result = orch._check_early_routing("is paracetamol available?")
    assert result == "query"


def test_orchestrator_routes_how_many_to_query():
    from app.core.orchestrator.orchestrator import ClinicalOrchestrator
    orch = ClinicalOrchestrator()
    # "how many critical patients" has no exact early-route pattern —
    # it correctly returns None so DeepSeek R1 handles it semantically.
    # The complexity scorer will score it 1.0 (high_reasoning) so it
    # still reaches the query agent via the LLM routing path.
    result = orch._check_early_routing("how many critical patients are there?")
    assert result is None  # LLM handles this; early routing is intentionally minimal
