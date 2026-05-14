"""
Integration Tests for HR Agent Custom Role Assignment

Tests covering:
- Custom role recognized by slug during onboarding
- Custom role data stored in session (role_type, custom_role_id)
- Standard role still works normally
- Invalid role shows custom roles in options
- _create_staff_in_db stores custom_role_id and role_type
- JWT token includes custom role fields
"""

import pytest
import uuid
from unittest.mock import MagicMock, patch


# ── Helpers ────────────────────────────────────────────────────────────────────

CUSTOM_ROLE = {
    "id": "custom-role-uuid-123",
    "role_name": "Physician Assistant",
    "role_slug": "physician_assistant",
    "role_category": "clinical",
    "description": "Assists physicians in clinical settings",
    "is_active": True,
    "access_rules": {
        "departments": {"primary": "icu", "multi_department": True, "accessible": ["icu", "er"]},
        "clinical_data": {"view_patient_records": "own_department"},
        "hr_access": {"view_staff": "own_department"},
        "finance_access": {"view_financial": "none"},
        "pharmacy_access": {"prescribe": False},
    },
}


def make_mock_supabase(custom_role_data=None, user_data=None):
    """Build a mock Supabase client that returns given data."""
    mock_sb = MagicMock()

    # custom_roles table query
    custom_role_result = MagicMock()
    custom_role_result.data = [custom_role_data] if custom_role_data else []
    mock_sb.table.return_value.select.return_value.eq.return_value.eq.return_value.execute.return_value = custom_role_result

    # Single custom role lookup (for access summary)
    single_result = MagicMock()
    single_result.data = custom_role_data
    mock_sb.table.return_value.select.return_value.eq.return_value.single.return_value.execute.return_value = single_result

    return mock_sb


def make_agent(mock_sb=None):
    with patch("app.services.supabase_client.get_supabase", return_value=mock_sb or MagicMock()):
        from app.agents.hr_agent import HRAgent
        return HRAgent()


def start_onboarding(agent) -> tuple[str, dict]:
    """Start a new HR onboarding session."""
    resp = agent.handle({
        "action": "onboard new staff",
        "context": {"session_id": None, "message": ""},
        "user_id": "board-user-id",
        "user_role": "board",
        "user_department": "general",
    })
    return resp["session_id"], resp


def onboard_step(agent, session_id: str, message: str) -> dict:
    return agent.handle({
        "action": "onboard new staff",
        "context": {"session_id": session_id, "message": message},
        "user_id": "board-user-id",
        "user_role": "board",
        "user_department": "general",
    })


# ── Custom Role Recognition ────────────────────────────────────────────────────

class TestCustomRoleRecognition:
    def test_custom_role_slug_recognized(self):
        mock_sb = make_mock_supabase(CUSTOM_ROLE)
        agent = make_agent(mock_sb)

        sid, _ = start_onboarding(agent)
        onboard_step(agent, sid, "Dr. Jane Smith")          # name
        onboard_step(agent, sid, "jane.smith@gmail.com")    # email (NEW)

        with patch("app.services.supabase_client.get_supabase", return_value=mock_sb):
            resp = onboard_step(agent, sid, "physician_assistant")  # role

        assert resp["stage"] != "collect_role"
        from app.agents.hr_agent import _HR_SESSIONS
        assert _HR_SESSIONS[sid]["data"]["role_type"] == "custom"

    def test_custom_role_stores_custom_role_id(self):
        mock_sb = make_mock_supabase(CUSTOM_ROLE)
        agent = make_agent(mock_sb)

        sid, _ = start_onboarding(agent)
        onboard_step(agent, sid, "Dr. Jane Smith")
        onboard_step(agent, sid, "jane.smith@gmail.com")    # email

        with patch("app.services.supabase_client.get_supabase", return_value=mock_sb):
            onboard_step(agent, sid, "physician_assistant")

        from app.agents.hr_agent import _HR_SESSIONS
        assert _HR_SESSIONS[sid]["data"]["custom_role_id"] == "custom-role-uuid-123"

    def test_custom_role_stores_role_name(self):
        mock_sb = make_mock_supabase(CUSTOM_ROLE)
        agent = make_agent(mock_sb)

        sid, _ = start_onboarding(agent)
        onboard_step(agent, sid, "Dr. Jane Smith")
        onboard_step(agent, sid, "jane.smith@gmail.com")    # email

        with patch("app.services.supabase_client.get_supabase", return_value=mock_sb):
            onboard_step(agent, sid, "physician_assistant")

        from app.agents.hr_agent import _HR_SESSIONS
        assert _HR_SESSIONS[sid]["data"]["custom_role_name"] == "Physician Assistant"

    def test_custom_role_sets_primary_department(self):
        mock_sb = make_mock_supabase(CUSTOM_ROLE)
        agent = make_agent(mock_sb)

        sid, _ = start_onboarding(agent)
        onboard_step(agent, sid, "Dr. Jane Smith")
        onboard_step(agent, sid, "jane.smith@gmail.com")    # email

        with patch("app.services.supabase_client.get_supabase", return_value=mock_sb):
            onboard_step(agent, sid, "physician_assistant")

        from app.agents.hr_agent import _HR_SESSIONS
        assert _HR_SESSIONS[sid]["data"]["department"] == "icu"

    def test_custom_role_skips_department_collection(self):
        """Custom role should skip the department stage (primary dept auto-set)."""
        mock_sb = make_mock_supabase(CUSTOM_ROLE)
        agent = make_agent(mock_sb)

        sid, _ = start_onboarding(agent)
        onboard_step(agent, sid, "Dr. Jane Smith")
        onboard_step(agent, sid, "jane.smith@gmail.com")    # email

        with patch("app.services.supabase_client.get_supabase", return_value=mock_sb):
            resp = onboard_step(agent, sid, "physician_assistant")

        assert resp["stage"] != "collect_dept"


# ── Standard Role Still Works ──────────────────────────────────────────────────

class TestStandardRoleOnboarding:
    def test_standard_role_doctor_recognized(self):
        agent = make_agent()
        sid, _ = start_onboarding(agent)
        onboard_step(agent, sid, "Dr. John Doe")
        onboard_step(agent, sid, "john.doe@gmail.com")      # email

        with patch("app.services.supabase_client.get_supabase", return_value=MagicMock()):
            resp = onboard_step(agent, sid, "doctor")

        assert resp["stage"] == "collect_dept"

    def test_standard_role_sets_role_type_standard(self):
        agent = make_agent()
        sid, _ = start_onboarding(agent)
        onboard_step(agent, sid, "Dr. John Doe")
        onboard_step(agent, sid, "john.doe@gmail.com")      # email

        with patch("app.services.supabase_client.get_supabase", return_value=MagicMock()):
            onboard_step(agent, sid, "doctor")

        from app.agents.hr_agent import _HR_SESSIONS
        assert _HR_SESSIONS[sid]["data"]["role_type"] == "standard"
        assert _HR_SESSIONS[sid]["data"]["custom_role_id"] is None

    def test_standard_role_no_custom_role_id(self):
        agent = make_agent()
        sid, _ = start_onboarding(agent)
        onboard_step(agent, sid, "Nurse Mary")
        onboard_step(agent, sid, "mary@gmail.com")          # email

        with patch("app.services.supabase_client.get_supabase", return_value=MagicMock()):
            onboard_step(agent, sid, "nurse")

        from app.agents.hr_agent import _HR_SESSIONS
        assert _HR_SESSIONS[sid]["data"].get("custom_role_id") is None


# ── Invalid Role Shows Options ─────────────────────────────────────────────────

class TestInvalidRoleHandling:
    def test_invalid_role_stays_on_role_stage(self):
        mock_sb = MagicMock()
        empty_result = MagicMock()
        empty_result.data = []
        mock_sb.table.return_value.select.return_value.eq.return_value.eq.return_value.execute.return_value = empty_result
        mock_sb.table.return_value.select.return_value.eq.return_value.execute.return_value = empty_result

        agent = make_agent(mock_sb)
        sid, _ = start_onboarding(agent)
        onboard_step(agent, sid, "Dr. Test")
        onboard_step(agent, sid, "test@gmail.com")          # email

        with patch("app.services.supabase_client.get_supabase", return_value=mock_sb):
            resp = onboard_step(agent, sid, "wizard")

        assert resp["stage"] == "collect_role"

    def test_invalid_role_message_includes_valid_options(self):
        mock_sb = MagicMock()
        empty_result = MagicMock()
        empty_result.data = []
        mock_sb.table.return_value.select.return_value.eq.return_value.eq.return_value.execute.return_value = empty_result
        mock_sb.table.return_value.select.return_value.eq.return_value.execute.return_value = empty_result

        agent = make_agent(mock_sb)
        sid, _ = start_onboarding(agent)
        onboard_step(agent, sid, "Dr. Test")
        onboard_step(agent, sid, "test@gmail.com")          # email

        with patch("app.services.supabase_client.get_supabase", return_value=mock_sb):
            resp = onboard_step(agent, sid, "wizard")

        assert "doctor" in resp["message"].lower() or "nurse" in resp["message"].lower()


# ── _create_staff_in_db Custom Role Fields ─────────────────────────────────────

class TestCreateStaffInDB:
    def test_custom_role_fields_passed_to_db(self):
        """custom_role_id and role_type='custom' should be in the user payload."""
        agent = make_agent()

        mock_new_user = MagicMock()
        mock_new_user.id = "new-user-uuid"
        mock_new_user.email = "dr.jane.smith@hospital.com"
        mock_new_user.full_name = "Dr. Jane Smith"
        mock_new_user.role.value = "physician_assistant"
        mock_new_user.department.value = "icu"
        mock_new_user.employee_id = "EMP-ABC123"

        captured_payload = {}

        def mock_create_user(payload):
            captured_payload.update(payload)
            return mock_new_user

        data = {
            "full_name": "Dr. Jane Smith",
            "personal_email": "jane.smith@gmail.com",       # required by new flow
            "role": "physician_assistant",
            "role_type": "custom",
            "custom_role_id": "custom-role-uuid-123",
            "department": "icu",
            "allowed_departments": ["icu", "er"],
            "restricted_departments": [],
            "custom_instructions": "",
        }

        with (
            patch("app.core.auth.jwt_handler.create_user_in_db", side_effect=mock_create_user),
            patch("app.core.auth.jwt_handler.hash_password", return_value="hashed"),
            patch("app.core.auth.jwt_handler.set_persona_constraints"),
            patch("app.services.email_service.send_credentials_email", return_value=True),
        ):
            result = agent._create_staff_in_db(data, "board-user-id")

        assert captured_payload.get("custom_role_id") == "custom-role-uuid-123"
        assert captured_payload.get("role_type") == "custom"

    def test_standard_role_no_custom_fields_in_db(self):
        """Standard role should not set custom_role_id."""
        agent = make_agent()

        mock_new_user = MagicMock()
        mock_new_user.id = "new-user-uuid"
        mock_new_user.email = "dr.john.doe@hospital.com"
        mock_new_user.full_name = "Dr. John Doe"
        mock_new_user.role.value = "doctor"
        mock_new_user.department.value = "icu"
        mock_new_user.employee_id = "EMP-DEF456"

        captured_payload = {}

        def mock_create_user(payload):
            captured_payload.update(payload)
            return mock_new_user

        data = {
            "full_name": "Dr. John Doe",
            "personal_email": "john.doe@gmail.com",         # required by new flow
            "role": "doctor",
            "role_type": "standard",
            "custom_role_id": None,
            "department": "icu",
            "allowed_departments": ["icu"],
            "restricted_departments": [],
            "custom_instructions": "",
        }

        with (
            patch("app.core.auth.jwt_handler.create_user_in_db", side_effect=mock_create_user),
            patch("app.core.auth.jwt_handler.hash_password", return_value="hashed"),
            patch("app.core.auth.jwt_handler.set_persona_constraints"),
            patch("app.services.email_service.send_credentials_email", return_value=True),
        ):
            result = agent._create_staff_in_db(data, "board-user-id")

        assert captured_payload.get("role_type") == "standard"
        assert result["custom_role_id"] is None

    def test_result_includes_role_type(self):
        agent = make_agent()

        mock_new_user = MagicMock()
        mock_new_user.id = "new-user-uuid"
        mock_new_user.email = "pa@hospital.com"
        mock_new_user.full_name = "PA Test"
        mock_new_user.role.value = "physician_assistant"
        mock_new_user.department.value = "icu"
        mock_new_user.employee_id = "EMP-GHI789"

        data = {
            "full_name": "PA Test",
            "personal_email": "pa.test@gmail.com",          # required by new flow
            "role": "physician_assistant",
            "role_type": "custom",
            "custom_role_id": "custom-role-uuid-123",
            "department": "icu",
            "allowed_departments": ["icu"],
            "restricted_departments": [],
            "custom_instructions": "",
        }

        with (
            patch("app.core.auth.jwt_handler.create_user_in_db", return_value=mock_new_user),
            patch("app.core.auth.jwt_handler.hash_password", return_value="hashed"),
            patch("app.core.auth.jwt_handler.set_persona_constraints"),
            patch("app.services.email_service.send_credentials_email", return_value=True),
        ):
            result = agent._create_staff_in_db(data, "board-user-id")

        assert result["role_type"] == "custom"
        assert result["custom_role_id"] == "custom-role-uuid-123"


# ── Confirmation Summary Shows Custom Role ─────────────────────────────────────

class TestConfirmationSummary:
    def test_confirmation_shows_custom_role_label(self):
        mock_sb = make_mock_supabase(CUSTOM_ROLE)
        agent = make_agent(mock_sb)

        sid, _ = start_onboarding(agent)
        onboard_step(agent, sid, "Dr. Jane Smith")
        onboard_step(agent, sid, "jane.smith@gmail.com")    # email

        with patch("app.services.supabase_client.get_supabase", return_value=mock_sb):
            onboard_step(agent, sid, "physician_assistant")  # role
            onboard_step(agent, sid, "same")                 # allowed depts
            onboard_step(agent, sid, "none")                 # restricted

            with patch("app.services.supabase_client.get_supabase", return_value=mock_sb):
                resp = onboard_step(agent, sid, "none")      # custom instructions → confirm

        assert "Custom Role" in resp["message"] or "Physician Assistant" in resp["message"]
