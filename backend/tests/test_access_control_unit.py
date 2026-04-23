"""
Unit Tests for AccessControlEngine

Tests covering:
- Standard role access permissions (all 6 roles)
- Custom role loading and enforcement
- Emergency override checks
- Cache behavior and TTL
"""

import pytest
import time
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

from app.core.access_control.engine import (
    AccessControlEngine,
    AccessLevel,
    AccessDecision,
    AccessRules,
)
from app.core.auth.rbac import HospitalRole as Role, Department
from app.models.user import TokenPayload


# ── Helpers ────────────────────────────────────────────────────────────────────

def make_user(
    role: Role,
    department: Department = Department.GENERAL,
    user_id: str = "test-user-id",
    custom_role_id: str = None,
    role_type: str = "standard",
) -> TokenPayload:
    return TokenPayload(
        sub=user_id,
        email=f"{role.value}@hospital.com",
        role=role,
        department=department,
        full_name=f"Test {role.value.title()}",
        restrictions=[],
        custom_role_id=custom_role_id,
        role_type=role_type,
        exp=int((datetime.now(timezone.utc) + timedelta(hours=1)).timestamp()),
    )


@pytest.fixture
def engine():
    """Fresh AccessControlEngine with mocked Supabase and no emergency overrides."""
    with patch("app.core.access_control.engine.get_supabase") as mock_sb:
        mock_sb.return_value = MagicMock()
        eng = AccessControlEngine()
        # Patch emergency override to always return False (no active overrides)
        eng.check_emergency_override = MagicMock(return_value=False)
        yield eng


# ── Standard Role Tests ────────────────────────────────────────────────────────

class TestBoardRole:
    def test_board_accesses_all_departments(self, engine):
        user = make_user(Role.BOARD)
        for dept in ["icu", "er", "surgery", "pharmacy", "hr", "finance", "radiology", "lab"]:
            d = engine.check_access(user, dept, "view")
            assert d.granted, f"Board denied access to {dept}"

    def test_board_finance_admin_level(self, engine):
        user = make_user(Role.BOARD)
        d = engine.check_access(user, "finance", "view")
        assert d.granted
        assert d.access_level == AccessLevel.ADMIN

    def test_board_hr_admin_level(self, engine):
        user = make_user(Role.BOARD)
        d = engine.check_access(user, "hr", "view")
        assert d.granted
        assert d.access_level == AccessLevel.ADMIN


class TestCMORole:
    def test_cmo_accesses_all_clinical_departments(self, engine):
        user = make_user(Role.CMO)
        for dept in ["icu", "er", "surgery", "pharmacy"]:
            d = engine.check_access(user, dept, "view")
            assert d.granted, f"CMO denied access to {dept}"

    def test_cmo_reads_hr(self, engine):
        user = make_user(Role.CMO)
        d = engine.check_access(user, "hr", "view")
        assert d.granted
        assert d.access_level == AccessLevel.READ

    def test_cmo_cannot_modify_hr(self, engine):
        user = make_user(Role.CMO)
        d = engine.check_access(user, "hr", "modify")
        assert not d.granted

    def test_cmo_reads_finance(self, engine):
        user = make_user(Role.CMO)
        d = engine.check_access(user, "finance", "view")
        assert d.granted
        assert d.access_level == AccessLevel.READ

    def test_cmo_cannot_approve_finance(self, engine):
        user = make_user(Role.CMO)
        d = engine.check_access(user, "finance", "approve")
        assert not d.granted


class TestDoctorRole:
    def test_doctor_accesses_own_department(self, engine):
        user = make_user(Role.DOCTOR, Department.ICU)
        d = engine.check_access(user, "icu", "view")
        assert d.granted
        assert d.access_level == AccessLevel.WRITE

    def test_doctor_can_prescribe(self, engine):
        user = make_user(Role.DOCTOR, Department.ICU)
        d = engine.check_access(user, "pharmacy", "prescribe")
        assert d.granted
        assert d.access_level == AccessLevel.WRITE

    def test_doctor_cross_department_view(self, engine):
        user = make_user(Role.DOCTOR, Department.ICU)
        d = engine.check_access(user, "er", "view")
        assert d.granted

    def test_doctor_denied_finance(self, engine):
        user = make_user(Role.DOCTOR, Department.ICU)
        d = engine.check_access(user, "finance", "view")
        assert not d.granted
        assert d.reason is not None

    def test_doctor_denied_hr_modify(self, engine):
        user = make_user(Role.DOCTOR, Department.ICU)
        d = engine.check_access(user, "hr", "modify")
        assert not d.granted


class TestNurseRole:
    def test_nurse_accesses_own_department(self, engine):
        user = make_user(Role.NURSE, Department.ICU)
        d = engine.check_access(user, "icu", "view")
        assert d.granted

    def test_nurse_denied_finance(self, engine):
        user = make_user(Role.NURSE, Department.ICU)
        d = engine.check_access(user, "finance", "view")
        assert not d.granted
        assert "finance" in d.reason.lower()

    def test_nurse_cannot_prescribe(self, engine):
        user = make_user(Role.NURSE, Department.ICU)
        d = engine.check_access(user, "pharmacy", "prescribe")
        assert not d.granted

    def test_nurse_can_view_pharmacy(self, engine):
        user = make_user(Role.NURSE, Department.ICU)
        d = engine.check_access(user, "pharmacy", "view")
        assert d.granted
        assert d.access_level == AccessLevel.READ

    def test_nurse_can_mark_administered(self, engine):
        user = make_user(Role.NURSE, Department.ICU)
        d = engine.check_access(user, "pharmacy", "mark_administered")
        assert d.granted


class TestAdminRole:
    def test_admin_reads_all_departments(self, engine):
        user = make_user(Role.ADMIN, Department.ADMIN)
        for dept in ["icu", "er", "surgery"]:
            d = engine.check_access(user, dept, "view")
            assert d.granted, f"Admin denied read access to {dept}"

    def test_admin_reads_hr(self, engine):
        user = make_user(Role.ADMIN, Department.ADMIN)
        d = engine.check_access(user, "hr", "view")
        assert d.granted
        assert d.access_level == AccessLevel.READ

    def test_admin_cannot_hire_staff(self, engine):
        user = make_user(Role.ADMIN, Department.ADMIN)
        d = engine.check_access(user, "hr", "hire")
        assert not d.granted

    def test_admin_can_update_schedule(self, engine):
        user = make_user(Role.ADMIN, Department.ADMIN)
        d = engine.check_access(user, "hr", "update_schedule")
        assert d.granted

    def test_admin_reads_finance(self, engine):
        user = make_user(Role.ADMIN, Department.ADMIN)
        d = engine.check_access(user, "finance", "view")
        assert d.granted

    def test_admin_cannot_approve_payments(self, engine):
        user = make_user(Role.ADMIN, Department.ADMIN)
        d = engine.check_access(user, "finance", "approve_payment")
        assert not d.granted


# ── Custom Role Loading Tests ──────────────────────────────────────────────────

class TestCustomRoleLoading:
    def test_custom_role_loaded_from_db(self, engine):
        """Custom role rules should be fetched from Supabase."""
        custom_role_data = {
            "id": "custom-role-uuid",
            "role_name": "Physician Assistant",
            "role_slug": "physician_assistant",
            "access_rules": {
                "departments": {
                    "primary": "icu",
                    "multi_department": True,
                    "accessible": ["icu", "er", "surgery"],
                },
                "clinical_data": {"view_patient_records": "all_departments"},
                "hr_access": {},
                "finance_access": {},
                "pharmacy_access": {"prescribe_medications": True},
                "lab_radiology_access": {},
                "compliance_access": {},
                "admin_access": {},
                "special_permissions": {},
                "data_sensitivity_max": 3,
                "audit_requirements": {},
            },
        }

        mock_result = MagicMock()
        mock_result.data = custom_role_data
        engine._sb.table.return_value.select.return_value.eq.return_value.single.return_value.execute.return_value = mock_result

        rules = engine.load_role_rules("physician_assistant", "custom-role-uuid")

        assert rules.role_name == "Physician Assistant"
        assert rules.role_type == "custom"
        assert rules.departments["multi_department"] is True
        assert "icu" in rules.departments["accessible"]

    def test_custom_role_cached_after_first_load(self, engine):
        """Second call with same role should use cache, not hit DB again."""
        custom_role_data = {
            "id": "custom-role-uuid",
            "role_name": "Researcher",
            "role_slug": "researcher",
            "access_rules": {
                "departments": {"primary": "lab", "multi_department": False, "accessible": ["lab"]},
                "clinical_data": {},
                "hr_access": {},
                "finance_access": {},
                "pharmacy_access": {},
                "lab_radiology_access": {},
                "compliance_access": {},
                "admin_access": {},
                "special_permissions": {},
                "data_sensitivity_max": 2,
                "audit_requirements": {},
            },
        }

        mock_result = MagicMock()
        mock_result.data = custom_role_data
        engine._sb.table.return_value.select.return_value.eq.return_value.single.return_value.execute.return_value = mock_result

        engine.load_role_rules("researcher", "custom-role-uuid")
        engine.load_role_rules("researcher", "custom-role-uuid")

        # DB should only be called once
        assert engine._sb.table.call_count == 1

    def test_custom_role_db_failure_falls_back_to_doctor(self, engine):
        """If DB fails, should fall back to doctor standard rules."""
        engine._sb.table.return_value.select.return_value.eq.return_value.single.return_value.execute.side_effect = Exception("DB error")

        rules = engine.load_role_rules("unknown_custom", "bad-uuid")

        assert rules.role_name == "doctor"
        assert rules.role_type == "standard"

    def test_standard_role_not_hitting_db(self, engine):
        """Standard roles should never query the database."""
        engine.load_role_rules("doctor")
        engine._sb.table.assert_not_called()

    def test_custom_role_multi_department_access(self, engine):
        """Custom role with multi_department=True should access listed departments."""
        custom_rules = AccessRules(
            role_name="Physician Assistant",
            role_type="custom",
            departments={"primary": "icu", "multi_department": True, "accessible": ["icu", "er"]},
            clinical_data={},
            hr_access={},
            finance_access={},
            pharmacy_access={},
            lab_radiology_access={},
            compliance_access={},
            admin_access={},
            special_permissions={},
            data_sensitivity_max=3,
            audit_requirements={},
        )

        result = engine.evaluate_department_access("physician_assistant", "icu", "er", custom_rules)
        assert result is True

    def test_custom_role_single_department_restriction(self, engine):
        """Custom role with multi_department=False should only access primary department."""
        custom_rules = AccessRules(
            role_name="Lab Tech",
            role_type="custom",
            departments={"primary": "lab", "multi_department": False, "accessible": ["lab"]},
            clinical_data={},
            hr_access={},
            finance_access={},
            pharmacy_access={},
            lab_radiology_access={},
            compliance_access={},
            admin_access={},
            special_permissions={},
            data_sensitivity_max=2,
            audit_requirements={},
        )

        result = engine.evaluate_department_access("lab_tech", "lab", "icu", custom_rules)
        assert result is False


# ── Emergency Override Tests ───────────────────────────────────────────────────

class TestEmergencyOverrideChecks:
    def test_active_override_grants_access(self, engine):
        """Active emergency override should grant access regardless of role."""
        engine.check_emergency_override = MagicMock(return_value=True)
        user = make_user(Role.NURSE, Department.ICU)

        d = engine.check_access(user, "finance", "view")

        assert d.granted
        assert d.emergency_override is True
        assert d.access_level == AccessLevel.ADMIN

    def test_no_override_enforces_normal_rules(self, engine):
        """Without override, normal RBAC rules apply."""
        engine.check_emergency_override = MagicMock(return_value=False)
        user = make_user(Role.NURSE, Department.ICU)

        d = engine.check_access(user, "finance", "view")

        assert not d.granted

    def test_override_check_called_with_correct_args(self, engine):
        """check_emergency_override should be called with user_id and department."""
        user = make_user(Role.NURSE, Department.ICU, user_id="nurse-123")
        engine.check_access(user, "surgery", "view")

        engine.check_emergency_override.assert_called_once_with("nurse-123", "surgery")

    def test_override_exception_defaults_to_no_override(self):
        """If emergency manager raises, access check should not crash."""
        with patch("app.core.access_control.engine.get_supabase") as mock_sb:
            mock_sb.return_value = MagicMock()
            eng = AccessControlEngine()

        with patch("app.core.access_control.emergency.get_emergency_manager") as mock_mgr:
            mock_mgr.return_value.check_active_override.side_effect = Exception("DB down")
            result = eng.check_emergency_override("user-id", "icu")

        assert result is False


# ── Cache Behavior Tests ───────────────────────────────────────────────────────

class TestCacheBehavior:
    def test_rules_cached_after_first_load(self, engine):
        """Rules should be stored in cache after first load."""
        engine.load_role_rules("doctor")
        assert "doctor:standard" in engine._cache

    def test_cache_returns_same_rules(self, engine):
        """Cached rules should be identical to first-loaded rules."""
        rules1 = engine.load_role_rules("nurse")
        rules2 = engine.load_role_rules("nurse")
        assert rules1.role_name == rules2.role_name
        assert rules1.role_type == rules2.role_type

    def test_cache_expires_after_ttl(self, engine):
        """Cache entry should be considered stale after TTL expires."""
        engine.load_role_rules("admin")
        # Manually expire the cache entry
        cache_key = "admin:standard"
        rules, _ = engine._cache[cache_key]
        engine._cache[cache_key] = (rules, time.time() - engine._cache_ttl - 1)

        # Reload — should not use stale cache
        rules_reloaded = engine.load_role_rules("admin")
        assert rules_reloaded.role_name == "admin"

    def test_different_roles_cached_separately(self, engine):
        """Each role should have its own cache entry."""
        engine.load_role_rules("doctor")
        engine.load_role_rules("nurse")
        assert "doctor:standard" in engine._cache
        assert "nurse:standard" in engine._cache

    def test_custom_role_cached_with_uuid_key(self, engine):
        """Custom roles should be cached with UUID in key."""
        custom_role_data = {
            "id": "uuid-abc",
            "role_name": "Specialist",
            "role_slug": "specialist",
            "access_rules": {
                "departments": {"primary": "icu", "multi_department": False, "accessible": ["icu"]},
                "clinical_data": {},
                "hr_access": {},
                "finance_access": {},
                "pharmacy_access": {},
                "lab_radiology_access": {},
                "compliance_access": {},
                "admin_access": {},
                "special_permissions": {},
                "data_sensitivity_max": 3,
                "audit_requirements": {},
            },
        }
        mock_result = MagicMock()
        mock_result.data = custom_role_data
        engine._sb.table.return_value.select.return_value.eq.return_value.single.return_value.execute.return_value = mock_result

        engine.load_role_rules("specialist", "uuid-abc")
        assert "specialist:uuid-abc" in engine._cache

    def test_cache_ttl_default_is_300_seconds(self, engine):
        """Default cache TTL should be 300 seconds (5 minutes)."""
        assert engine._cache_ttl == 300
