"""
Integration Tests for Orchestrator Access Checks

Tests covering:
- Access granted/denied responses from orchestrator
- Audit logging for granted and denied access
- Emergency override handling in orchestrator
- Access denied response format
"""

import pytest
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

from app.core.auth.rbac import HospitalRole as Role, Department
from app.models.user import TokenPayload
from app.core.access_control.engine import AccessDecision, AccessLevel


# ── Helpers ────────────────────────────────────────────────────────────────────

def make_user(
    role: Role,
    department: Department = Department.GENERAL,
    user_id: str = "test-user-id",
) -> TokenPayload:
    return TokenPayload(
        sub=user_id,
        email=f"{role.value}@hospital.com",
        role=role,
        department=department,
        full_name=f"Test {role.value.title()}",
        restrictions=[],
        custom_role_id=None,
        role_type="standard",
        exp=int((datetime.now(timezone.utc) + timedelta(hours=1)).timestamp()),
    )


@pytest.fixture
def mock_plan():
    """A standard DeepSeek plan targeting the finance department."""
    return {
        "department": "finance",
        "action": "view budget",
        "priority": "medium",
        "requires_escalation": False,
        "escalation_reason": None,
        "context": {},
        "plan_summary": "View finance budget",
    }


@pytest.fixture
def mock_plan_icu():
    """A standard DeepSeek plan targeting the ICU department."""
    return {
        "department": "icu",
        "action": "view patient data",
        "priority": "medium",
        "requires_escalation": False,
        "escalation_reason": None,
        "context": {},
        "plan_summary": "View ICU patient data",
    }


def make_orchestrator(plan: dict, agent_result: dict = None):
    """
    Build a ClinicalOrchestrator with all external dependencies mocked.
    - LLM router always returns 'high_reasoning' tier
    - DeepSeek decomposition returns the given plan
    - Agent dispatch returns agent_result
    - Supabase client is mocked
    """
    from app.core.orchestrator.orchestrator import ClinicalOrchestrator

    with (
        patch("app.core.orchestrator.orchestrator.get_supabase_client", return_value=MagicMock()),
        patch("app.core.orchestrator.orchestrator.get_access_engine") as mock_engine_factory,
        patch("app.core.orchestrator.orchestrator.get_audit_logger") as mock_logger_factory,
        patch("app.core.orchestrator.orchestrator.intent_router") as mock_router,
        patch("app.core.orchestrator.orchestrator.dispatch", return_value=agent_result or {"status": "ok"}),
    ):
        # Router always classifies as complex so RBAC check is reached
        mock_router.classify_intent.return_value = {"tier": "high_reasoning", "complexity_score": 0.9}
        mock_router.route_query = AsyncMock(return_value=MagicMock(content='{"department":"finance","action":"view"}', model="deepseek", latency_ms=100))

        # Real access engine (not mocked) so RBAC logic runs
        from app.core.access_control.engine import AccessControlEngine
        real_engine = AccessControlEngine()
        real_engine.check_emergency_override = MagicMock(return_value=False)
        mock_engine_factory.return_value = real_engine

        # Audit logger — track calls
        mock_audit = MagicMock()
        mock_audit.log_access_denied_sync = MagicMock()
        mock_audit.log_access_granted_sync = MagicMock()
        mock_logger_factory.return_value = mock_audit

        orch = ClinicalOrchestrator()
        orch._decompose_with_deepseek = AsyncMock(return_value=plan)
        orch._check_early_routing = MagicMock(return_value=None)  # Skip early routing
        orch._get_persona_constraints = MagicMock(return_value=None)

        return orch, mock_audit, real_engine


# ── Access Granted Tests ───────────────────────────────────────────────────────

class TestOrchestratorAccessGranted:
    @pytest.mark.asyncio
    async def test_board_accesses_finance(self, mock_plan):
        orch, audit, _ = make_orchestrator(mock_plan)
        user = make_user(Role.BOARD)

        result = await orch.process("show me the hospital budget", user, force_complex=True)

        assert result.get("path") != "blocked"
        assert result.get("status") != "access_denied"

    @pytest.mark.asyncio
    async def test_cmo_accesses_icu(self, mock_plan_icu):
        orch, audit, _ = make_orchestrator(mock_plan_icu)
        user = make_user(Role.CMO)

        result = await orch.process("show ICU patient status", user, force_complex=True)

        assert result.get("status") != "access_denied"

    @pytest.mark.asyncio
    async def test_doctor_accesses_own_department(self, mock_plan_icu):
        orch, audit, _ = make_orchestrator(mock_plan_icu)
        user = make_user(Role.DOCTOR, Department.ICU)

        result = await orch.process("show my ICU patients", user, force_complex=True)

        assert result.get("status") != "access_denied"

    @pytest.mark.asyncio
    async def test_access_granted_logs_audit(self, mock_plan_icu):
        orch, audit, _ = make_orchestrator(mock_plan_icu)
        user = make_user(Role.DOCTOR, Department.ICU)

        await orch.process("show ICU patients", user, force_complex=True)

        audit.log_access_granted_sync.assert_called_once()
        call_kwargs = audit.log_access_granted_sync.call_args
        assert call_kwargs is not None


# ── Access Denied Tests ────────────────────────────────────────────────────────

class TestOrchestratorAccessDenied:
    @pytest.mark.asyncio
    async def test_nurse_denied_finance(self, mock_plan):
        orch, audit, _ = make_orchestrator(mock_plan)
        user = make_user(Role.NURSE, Department.ICU)

        result = await orch.process("show me the hospital budget", user, force_complex=True)

        assert result["path"] == "blocked"
        assert result["status"] == "access_denied"

    @pytest.mark.asyncio
    async def test_doctor_denied_finance(self, mock_plan):
        orch, audit, _ = make_orchestrator(mock_plan)
        user = make_user(Role.DOCTOR, Department.ICU)

        result = await orch.process("show me the hospital budget", user, force_complex=True)

        assert result["path"] == "blocked"
        assert result["status"] == "access_denied"

    @pytest.mark.asyncio
    async def test_access_denied_response_has_required_fields(self, mock_plan):
        orch, audit, _ = make_orchestrator(mock_plan)
        user = make_user(Role.NURSE, Department.ICU)

        result = await orch.process("show me the hospital budget", user, force_complex=True)

        assert "error" in result
        assert "your_role" in result
        assert "your_department" in result
        assert "requested_department" in result
        assert "help" in result

    @pytest.mark.asyncio
    async def test_access_denied_logs_audit(self, mock_plan):
        orch, audit, _ = make_orchestrator(mock_plan)
        user = make_user(Role.NURSE, Department.ICU)

        await orch.process("show me the hospital budget", user, force_complex=True)

        audit.log_access_denied_sync.assert_called_once()

    @pytest.mark.asyncio
    async def test_access_denied_error_message_is_descriptive(self, mock_plan):
        orch, audit, _ = make_orchestrator(mock_plan)
        user = make_user(Role.NURSE, Department.ICU)

        result = await orch.process("show me the hospital budget", user, force_complex=True)

        assert len(result["error"]) > 10
        assert "finance" in result["error"].lower() or "access" in result["error"].lower()

    @pytest.mark.asyncio
    async def test_access_denied_does_not_dispatch_agent(self, mock_plan):
        """When access is denied, the agent should never be called."""
        with patch("app.core.orchestrator.orchestrator.dispatch") as mock_dispatch:
            orch, audit, _ = make_orchestrator(mock_plan)
            user = make_user(Role.NURSE, Department.ICU)

            await orch.process("show me the hospital budget", user, force_complex=True)

            mock_dispatch.assert_not_called()


# ── Emergency Override Tests ───────────────────────────────────────────────────

class TestOrchestratorEmergencyOverride:
    @pytest.mark.asyncio
    async def test_override_bypasses_access_denial(self, mock_plan):
        orch, audit, engine = make_orchestrator(mock_plan)
        # Activate emergency override for this user
        engine.check_emergency_override = MagicMock(return_value=True)

        user = make_user(Role.NURSE, Department.ICU, user_id="nurse-override-id")

        result = await orch.process("show me the hospital budget", user, force_complex=True)

        # With override active, nurse should get through
        assert result.get("status") != "access_denied"
        assert result.get("path") != "blocked"

    @pytest.mark.asyncio
    async def test_no_override_nurse_still_denied(self, mock_plan):
        orch, audit, engine = make_orchestrator(mock_plan)
        engine.check_emergency_override = MagicMock(return_value=False)

        user = make_user(Role.NURSE, Department.ICU)

        result = await orch.process("show me the hospital budget", user, force_complex=True)

        assert result["status"] == "access_denied"


# ── _check_access Unit Tests ───────────────────────────────────────────────────

class TestCheckAccessMethod:
    def test_check_access_returns_granted_for_board(self):
        from app.core.orchestrator.orchestrator import ClinicalOrchestrator

        with (
            patch("app.core.orchestrator.orchestrator.get_supabase_client", return_value=MagicMock()),
            patch("app.core.orchestrator.orchestrator.get_audit_logger", return_value=MagicMock()),
            patch("app.core.orchestrator.orchestrator.intent_router"),
        ):
            from app.core.access_control.engine import AccessControlEngine
            engine = AccessControlEngine()
            engine.check_emergency_override = MagicMock(return_value=False)

            with patch("app.core.orchestrator.orchestrator.get_access_engine", return_value=engine):
                orch = ClinicalOrchestrator()
                user = make_user(Role.BOARD)
                result = orch._check_access(user, "finance", "view")

        assert result["granted"] is True
        assert "decision" in result

    def test_check_access_returns_denied_for_nurse_finance(self):
        from app.core.orchestrator.orchestrator import ClinicalOrchestrator

        with (
            patch("app.core.orchestrator.orchestrator.get_supabase_client", return_value=MagicMock()),
            patch("app.core.orchestrator.orchestrator.get_audit_logger", return_value=MagicMock()),
            patch("app.core.orchestrator.orchestrator.intent_router"),
        ):
            from app.core.access_control.engine import AccessControlEngine
            engine = AccessControlEngine()
            engine.check_emergency_override = MagicMock(return_value=False)

            with patch("app.core.orchestrator.orchestrator.get_access_engine", return_value=engine):
                orch = ClinicalOrchestrator()
                user = make_user(Role.NURSE, Department.ICU)
                result = orch._check_access(user, "finance", "view")

        assert result["granted"] is False
        assert result["reason"] is not None
