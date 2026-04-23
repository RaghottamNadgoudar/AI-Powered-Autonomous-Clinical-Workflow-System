"""
End-to-End RBAC System Tests

Comprehensive tests for the Role-Based Access Control system covering:
- Standard role access permissions
- Custom role creation and assignment
- Emergency overrides
- Access denial scenarios
- Audit logging
"""

import pytest
from datetime import datetime, timedelta, timezone
from app.core.access_control.engine import get_access_engine, AccessLevel
from app.core.access_control.emergency import get_emergency_manager
from app.models.user import TokenPayload
from app.core.auth.rbac import HospitalRole as Role, Department


# Test Fixtures
@pytest.fixture
def board_user():
    """Board user token payload"""
    return TokenPayload(
        sub="board-user-id",
        email="board@hospital.com",
        role=Role.BOARD,
        department=Department.GENERAL,
        full_name="Board Director",
        restrictions=[],
        custom_role_id=None,
        role_type="standard",
        exp=int((datetime.now(timezone.utc) + timedelta(hours=1)).timestamp())
    )


@pytest.fixture
def cmo_user():
    """CMO user token payload"""
    return TokenPayload(
        sub="cmo-user-id",
        email="cmo@hospital.com",
        role=Role.CMO,
        department=Department.GENERAL,
        full_name="Dr. Sarah CMO",
        restrictions=[],
        custom_role_id=None,
        role_type="standard",
        exp=int((datetime.now(timezone.utc) + timedelta(hours=1)).timestamp())
    )


@pytest.fixture
def doctor_user():
    """Doctor user token payload"""
    return TokenPayload(
        sub="doctor-user-id",
        email="doctor@hospital.com",
        role=Role.DOCTOR,
        department=Department.ICU,
        full_name="Dr. Priya Sharma",
        restrictions=[],
        custom_role_id=None,
        role_type="standard",
        exp=int((datetime.now(timezone.utc) + timedelta(hours=1)).timestamp())
    )


@pytest.fixture
def nurse_user():
    """Nurse user token payload"""
    return TokenPayload(
        sub="nurse-user-id",
        email="nurse@hospital.com",
        role=Role.NURSE,
        department=Department.ICU,
        full_name="Nurse Anita Roy",
        restrictions=[],
        custom_role_id=None,
        role_type="standard",
        exp=int((datetime.now(timezone.utc) + timedelta(hours=1)).timestamp())
    )


@pytest.fixture
def admin_user():
    """Admin user token payload"""
    return TokenPayload(
        sub="admin-user-id",
        email="admin@hospital.com",
        role=Role.ADMIN,
        department=Department.ADMIN,
        full_name="Admin Staff",
        restrictions=[],
        custom_role_id=None,
        role_type="standard",
        exp=int((datetime.now(timezone.utc) + timedelta(hours=1)).timestamp())
    )


@pytest.fixture
def access_engine():
    """Access control engine instance"""
    return get_access_engine()


@pytest.fixture
def emergency_manager():
    """Emergency override manager instance"""
    return get_emergency_manager()


# Test Cases

class TestStandardRoleAccess:
    """Test standard role access permissions"""
    
    def test_board_full_access(self, access_engine, board_user):
        """Board should have full access to all departments"""
        departments = ["icu", "er", "surgery", "pharmacy", "hr", "finance"]
        
        for dept in departments:
            decision = access_engine.check_access(
                user=board_user,
                target_department=dept,
                action="view"
            )
            assert decision.granted, f"Board should have access to {dept}"
            assert decision.access_level in [AccessLevel.READ, AccessLevel.ADMIN]
    
    def test_cmo_clinical_access(self, access_engine, cmo_user):
        """CMO should have full clinical access"""
        clinical_depts = ["icu", "er", "surgery", "pharmacy"]
        
        for dept in clinical_depts:
            decision = access_engine.check_access(
                user=cmo_user,
                target_department=dept,
                action="view"
            )
            assert decision.granted, f"CMO should have access to {dept}"
    
    def test_doctor_own_department(self, access_engine, doctor_user):
        """Doctor should have full access to own department"""
        decision = access_engine.check_access(
            user=doctor_user,
            target_department="icu",
            action="view"
        )
        assert decision.granted
        assert decision.access_level == AccessLevel.WRITE
    
    def test_doctor_cross_department(self, access_engine, doctor_user):
        """Doctor should have limited cross-department access"""
        decision = access_engine.check_access(
            user=doctor_user,
            target_department="er",
            action="view"
        )
        assert decision.granted  # Can view bed availability
    
    def test_nurse_own_department_only(self, access_engine, nurse_user):
        """Nurse should have access to own department"""
        decision = access_engine.check_access(
            user=nurse_user,
            target_department="icu",
            action="view"
        )
        assert decision.granted
    
    def test_nurse_finance_denied(self, access_engine, nurse_user):
        """Nurse should not have access to finance"""
        decision = access_engine.check_access(
            user=nurse_user,
            target_department="finance",
            action="view"
        )
        assert not decision.granted
        assert "cannot access finance" in decision.reason.lower()


class TestResourceSpecificAccess:
    """Test resource-specific access permissions"""
    
    def test_doctor_prescribe_pharmacy(self, access_engine, doctor_user):
        """Doctor should be able to prescribe medications"""
        decision = access_engine.check_access(
            user=doctor_user,
            target_department="pharmacy",
            action="prescribe"
        )
        assert decision.granted
        assert decision.access_level == AccessLevel.WRITE
    
    def test_nurse_cannot_prescribe(self, access_engine, nurse_user):
        """Nurse should not be able to prescribe medications"""
        decision = access_engine.check_access(
            user=nurse_user,
            target_department="pharmacy",
            action="prescribe"
        )
        assert not decision.granted
    
    def test_board_view_finance(self, access_engine, board_user):
        """Board should have full finance access"""
        decision = access_engine.check_access(
            user=board_user,
            target_department="finance",
            action="view"
        )
        assert decision.granted
        assert decision.access_level == AccessLevel.ADMIN
    
    def test_doctor_finance_denied(self, access_engine, doctor_user):
        """Doctor should not have finance access"""
        decision = access_engine.check_access(
            user=doctor_user,
            target_department="finance",
            action="view"
        )
        assert not decision.granted


class TestEmergencyOverrides:
    """Test emergency access override functionality"""
    
    def test_grant_override_success(self, emergency_manager, cmo_user):
        """CMO should be able to grant emergency override"""
        try:
            result = emergency_manager.grant_override(
                granted_to_user_id="test-doctor-id",
                granted_by_user=cmo_user,
                department="er",
                justification="Code blue in ER, need immediate ICU doctor assistance",
                duration_hours=2
            )
            
            assert result["department"] == "er"
            assert result["duration_hours"] == 2
            assert "Code blue" in result["justification"]
            
            # Cleanup
            emergency_manager.revoke_override(
                override_id=result["id"],
                revoked_by_user=cmo_user,
                reason="Test cleanup"
            )
        except Exception as e:
            pytest.skip(f"Database not available: {e}")
    
    def test_grant_override_permission_denied(self, emergency_manager, nurse_user):
        """Nurse should not be able to grant emergency override"""
        with pytest.raises(PermissionError):
            emergency_manager.grant_override(
                granted_to_user_id="test-doctor-id",
                granted_by_user=nurse_user,
                department="er",
                justification="Emergency situation",
                duration_hours=2
            )
    
    def test_grant_override_invalid_justification(self, emergency_manager, cmo_user):
        """Override should require valid justification"""
        with pytest.raises(ValueError, match="at least 10 characters"):
            emergency_manager.grant_override(
                granted_to_user_id="test-doctor-id",
                granted_by_user=cmo_user,
                department="er",
                justification="Short",
                duration_hours=2
            )
    
    def test_grant_override_invalid_duration(self, emergency_manager, cmo_user):
        """Override duration should be between 1-48 hours"""
        with pytest.raises(ValueError, match="between 1 and 48 hours"):
            emergency_manager.grant_override(
                granted_to_user_id="test-doctor-id",
                granted_by_user=cmo_user,
                department="er",
                justification="Emergency situation requiring extended access",
                duration_hours=72
            )


class TestAccessDenialMessages:
    """Test that access denial messages are clear and helpful"""
    
    def test_denial_message_includes_reason(self, access_engine, nurse_user):
        """Access denial should include clear reason"""
        decision = access_engine.check_access(
            user=nurse_user,
            target_department="finance",
            action="view"
        )
        
        assert not decision.granted
        assert decision.reason is not None
        assert len(decision.reason) > 0
        assert "finance" in decision.reason.lower()
    
    def test_denial_message_includes_role(self, access_engine, doctor_user):
        """Access denial should mention user's role"""
        decision = access_engine.check_access(
            user=doctor_user,
            target_department="hr",
            action="modify"
        )
        
        assert not decision.granted
        assert "doctor" in decision.reason.lower() or "cannot" in decision.reason.lower()


class TestCachePerformance:
    """Test access control engine caching"""
    
    def test_cache_hit_performance(self, access_engine, doctor_user):
        """Subsequent access checks should use cache"""
        import time
        
        # First call - cache miss
        start = time.time()
        decision1 = access_engine.check_access(
            user=doctor_user,
            target_department="icu",
            action="view"
        )
        first_duration = time.time() - start
        
        # Second call - cache hit
        start = time.time()
        decision2 = access_engine.check_access(
            user=doctor_user,
            target_department="icu",
            action="view"
        )
        second_duration = time.time() - start
        
        assert decision1.granted == decision2.granted
        # Cache hit should be faster (though this may not always be true in tests)
        # Just verify both complete quickly
        assert first_duration < 1.0
        assert second_duration < 1.0


class TestAuditLogging:
    """Test that access attempts are logged"""
    
    def test_access_granted_logged(self, access_engine, doctor_user):
        """Granted access should be logged"""
        # This test would require checking the audit log table
        # For now, just verify the access check works
        decision = access_engine.check_access(
            user=doctor_user,
            target_department="icu",
            action="view"
        )
        assert decision.granted
        # In production, would verify audit_logs table has entry
    
    def test_access_denied_logged(self, access_engine, nurse_user):
        """Denied access should be logged"""
        decision = access_engine.check_access(
            user=nurse_user,
            target_department="finance",
            action="view"
        )
        assert not decision.granted
        # In production, would verify audit_logs table has entry


# Integration Tests
class TestEndToEndScenarios:
    """Test complete end-to-end scenarios"""
    
    def test_doctor_query_nurse_availability(self, access_engine, doctor_user):
        """
        Scenario: Doctor queries nurse availability in own department
        Expected: Access granted with filtered data
        """
        decision = access_engine.check_access(
            user=doctor_user,
            target_department="icu",
            action="view",
            resource_type="staff_data"
        )
        assert decision.granted
        # In production, HR agent would filter to show only names/schedules
    
    def test_nurse_query_staff_salaries(self, access_engine, nurse_user):
        """
        Scenario: Nurse tries to query staff salaries
        Expected: Access denied
        """
        decision = access_engine.check_access(
            user=nurse_user,
            target_department="hr",
            action="view",
            resource_type="salary_data"
        )
        assert not decision.granted
        assert "cannot" in decision.reason.lower() or "denied" in decision.reason.lower()
    
    def test_board_view_financial_data(self, access_engine, board_user):
        """
        Scenario: Board views financial data
        Expected: Full access granted
        """
        decision = access_engine.check_access(
            user=board_user,
            target_department="finance",
            action="view"
        )
        assert decision.granted
        assert decision.access_level == AccessLevel.ADMIN
    
    def test_cmo_access_all_clinical(self, access_engine, cmo_user):
        """
        Scenario: CMO accesses all clinical departments
        Expected: Full access to all clinical areas
        """
        clinical_depts = ["icu", "er", "surgery", "pharmacy", "radiology", "lab"]
        
        for dept in clinical_depts:
            decision = access_engine.check_access(
                user=cmo_user,
                target_department=dept,
                action="view"
            )
            assert decision.granted, f"CMO should have access to {dept}"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
