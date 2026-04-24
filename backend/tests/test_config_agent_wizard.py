"""
Unit Tests for Config Agent Custom Role Wizard Flow

Tests covering:
- Session initialization and stage progression
- Input validation at each stage
- Full wizard walkthrough (happy path)
- Cancellation flow
- DB write on confirmation
"""

import pytest
from unittest.mock import MagicMock, patch


# ── Helpers ────────────────────────────────────────────────────────────────────

def make_agent():
    """Create a ConfigAgent with Supabase mocked out."""
    with patch("app.services.supabase_client.get_supabase", return_value=MagicMock()):
        from app.agents.config_agent import ConfigAgent
        return ConfigAgent()


def wizard_step(agent, session_id: str, message: str) -> dict:
    """Send a message to the wizard for an existing session."""
    return agent.handle_create_custom_role(
        context={"session_id": session_id, "message": message},
        user_id="board-user-id",
    )


def start_wizard(agent) -> tuple[str, dict]:
    """Start a new wizard session and return (session_id, response)."""
    resp = agent.handle_create_custom_role(
        context={"session_id": None, "message": ""},
        user_id="board-user-id",
    )
    return resp["session_id"], resp


# ── Session Initialization ─────────────────────────────────────────────────────

class TestWizardInitialization:
    def test_new_session_returns_conversation_status(self):
        agent = make_agent()
        sid, resp = start_wizard(agent)
        assert resp["status"] == "conversation"

    def test_new_session_starts_at_role_name_stage(self):
        agent = make_agent()
        sid, resp = start_wizard(agent)
        assert resp["stage"] == "collect_role_name"

    def test_new_session_has_session_id(self):
        agent = make_agent()
        sid, resp = start_wizard(agent)
        assert sid is not None
        assert len(sid) > 0

    def test_new_session_asks_for_role_name(self):
        agent = make_agent()
        sid, resp = start_wizard(agent)
        assert "name" in resp["message"].lower()


# ── Stage: Role Name ───────────────────────────────────────────────────────────

class TestRoleNameStage:
    def test_valid_name_advances_to_category(self):
        agent = make_agent()
        sid, _ = start_wizard(agent)
        resp = wizard_step(agent, sid, "Physician Assistant")
        assert resp["stage"] == "collect_role_category"

    def test_short_name_stays_on_same_stage(self):
        agent = make_agent()
        sid, _ = start_wizard(agent)
        resp = wizard_step(agent, sid, "X")
        assert resp["stage"] == "collect_role_name"

    def test_name_stored_in_session(self):
        agent = make_agent()
        sid, _ = start_wizard(agent)
        wizard_step(agent, sid, "Physician Assistant")
        from app.agents.hr_agent import _HR_SESSIONS
        assert _HR_SESSIONS[sid]["data"]["role_name"] == "Physician Assistant"

    def test_slug_generated_from_name(self):
        agent = make_agent()
        sid, _ = start_wizard(agent)
        wizard_step(agent, sid, "Physician Assistant")
        from app.agents.hr_agent import _HR_SESSIONS
        assert _HR_SESSIONS[sid]["data"]["role_slug"] == "physician_assistant"


# ── Stage: Role Category ───────────────────────────────────────────────────────

class TestRoleCategoryStage:
    def _advance_to_category(self, agent):
        sid, _ = start_wizard(agent)
        wizard_step(agent, sid, "Physician Assistant")
        return sid

    def test_valid_category_clinical_advances(self):
        agent = make_agent()
        sid = self._advance_to_category(agent)
        resp = wizard_step(agent, sid, "clinical")
        assert resp["stage"] == "collect_role_description"

    def test_valid_category_administrative_advances(self):
        agent = make_agent()
        sid = self._advance_to_category(agent)
        resp = wizard_step(agent, sid, "administrative")
        assert resp["stage"] == "collect_role_description"

    def test_invalid_category_stays_on_stage(self):
        agent = make_agent()
        sid = self._advance_to_category(agent)
        resp = wizard_step(agent, sid, "medical")
        assert resp["stage"] == "collect_role_category"

    def test_category_case_insensitive(self):
        agent = make_agent()
        sid = self._advance_to_category(agent)
        resp = wizard_step(agent, sid, "CLINICAL")
        assert resp["stage"] == "collect_role_description"


# ── Stage: Primary Department ──────────────────────────────────────────────────

class TestPrimaryDeptStage:
    def _advance_to_dept(self, agent):
        sid, _ = start_wizard(agent)
        wizard_step(agent, sid, "Physician Assistant")
        wizard_step(agent, sid, "clinical")
        wizard_step(agent, sid, "Assists physicians in clinical settings")
        return sid

    def test_valid_dept_advances(self):
        agent = make_agent()
        sid = self._advance_to_dept(agent)
        resp = wizard_step(agent, sid, "icu")
        assert resp["stage"] == "collect_multi_dept"

    def test_invalid_dept_stays_on_stage(self):
        agent = make_agent()
        sid = self._advance_to_dept(agent)
        resp = wizard_step(agent, sid, "cafeteria")
        assert resp["stage"] == "collect_primary_dept"

    def test_all_valid_departments_accepted(self):
        valid_depts = ["icu", "er", "surgery", "pharmacy", "radiology", "lab", "hr", "finance", "admin", "general"]
        for dept in valid_depts:
            agent = make_agent()
            sid = self._advance_to_dept(agent)
            resp = wizard_step(agent, sid, dept)
            assert resp["stage"] == "collect_multi_dept", f"Failed for dept: {dept}"


# ── Stage: Multi-Department ────────────────────────────────────────────────────

class TestMultiDeptStage:
    def _advance_to_multi(self, agent):
        sid, _ = start_wizard(agent)
        wizard_step(agent, sid, "Physician Assistant")
        wizard_step(agent, sid, "clinical")
        wizard_step(agent, sid, "Assists physicians")
        wizard_step(agent, sid, "icu")
        return sid

    def test_no_advances_to_clinical_access(self):
        agent = make_agent()
        sid = self._advance_to_multi(agent)
        resp = wizard_step(agent, sid, "no")
        assert resp["stage"] == "collect_clinical_access"

    def test_yes_asks_for_department_list(self):
        agent = make_agent()
        sid = self._advance_to_multi(agent)
        resp = wizard_step(agent, sid, "yes")
        assert "departments" in resp["message"].lower() or "access" in resp["message"].lower()

    def test_dept_list_advances_to_clinical_access(self):
        agent = make_agent()
        sid = self._advance_to_multi(agent)
        wizard_step(agent, sid, "yes")
        resp = wizard_step(agent, sid, "icu, er, surgery")
        assert resp["stage"] == "collect_clinical_access"

    def test_no_sets_single_department(self):
        agent = make_agent()
        sid = self._advance_to_multi(agent)
        wizard_step(agent, sid, "no")
        from app.agents.hr_agent import _HR_SESSIONS
        assert _HR_SESSIONS[sid]["data"]["accessible_departments"] == ["icu"]


# ── Full Happy Path ────────────────────────────────────────────────────────────

class TestFullWizardHappyPath:
    def _run_full_wizard(self, agent, confirm: str = "yes") -> tuple[str, dict]:
        """Walk through all stages and return (session_id, final_response)."""
        sid, _ = start_wizard(agent)
        wizard_step(agent, sid, "Physician Assistant")   # name
        wizard_step(agent, sid, "clinical")              # category
        wizard_step(agent, sid, "Assists physicians")    # description
        wizard_step(agent, sid, "icu")                   # primary dept
        wizard_step(agent, sid, "no")                    # single dept
        wizard_step(agent, sid, "own_department")        # clinical access
        wizard_step(agent, sid, "own_department")        # hr access
        resp = wizard_step(agent, sid, "none")           # finance access → confirm stage
        return sid, resp

    def test_finance_stage_advances_to_confirm(self):
        agent = make_agent()
        sid, resp = self._run_full_wizard(agent)
        assert resp["stage"] == "confirm_custom_role"

    def test_confirm_stage_shows_summary(self):
        agent = make_agent()
        sid, resp = self._run_full_wizard(agent)
        assert "Physician Assistant" in resp["message"]
        assert "clinical" in resp["message"]

    def test_confirm_yes_calls_db(self):
        agent = make_agent()
        sid, _ = self._run_full_wizard(agent)

        mock_sb = MagicMock()
        mock_result = MagicMock()
        mock_result.data = [{
            "id": "new-role-uuid",
            "role_name": "Physician Assistant",
            "role_slug": "physician_assistant",
            "role_category": "clinical",
            "description": "Assists physicians",
        }]
        mock_sb.table.return_value.insert.return_value.execute.return_value = mock_result

        with patch("app.services.supabase_client.get_supabase", return_value=mock_sb):
            resp = wizard_step(agent, sid, "yes")

        assert resp["status"] == "success"
        assert "physician_assistant" in resp["message"].lower() or "physician assistant" in resp["message"].lower()

    def test_confirm_no_cancels_wizard(self):
        agent = make_agent()
        sid, _ = self._run_full_wizard(agent)
        resp = wizard_step(agent, sid, "no")
        assert resp["status"] == "success"
        assert resp["result"].get("cancelled") is True

    def test_session_cleaned_up_after_confirm(self):
        agent = make_agent()
        sid, _ = self._run_full_wizard(agent)

        mock_sb = MagicMock()
        mock_result = MagicMock()
        mock_result.data = [{
            "id": "new-role-uuid",
            "role_name": "Physician Assistant",
            "role_slug": "physician_assistant",
            "role_category": "clinical",
            "description": "Assists physicians",
        }]
        mock_sb.table.return_value.insert.return_value.execute.return_value = mock_result

        with patch("app.services.supabase_client.get_supabase", return_value=mock_sb):
            wizard_step(agent, sid, "yes")

        from app.agents.hr_agent import _HR_SESSIONS
        assert sid not in _HR_SESSIONS

    def test_session_cleaned_up_after_cancel(self):
        agent = make_agent()
        sid, _ = self._run_full_wizard(agent)
        wizard_step(agent, sid, "no")
        from app.agents.hr_agent import _HR_SESSIONS
        assert sid not in _HR_SESSIONS
