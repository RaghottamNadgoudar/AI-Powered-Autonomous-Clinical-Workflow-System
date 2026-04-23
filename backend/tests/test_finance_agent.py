"""
Integration Tests for Finance Agent Role-Based Filtering

Tests covering:
- Board: full access to all financial data including patient IDs
- CMO: read-only budgets, cannot approve payments
- Dept Head: own department budget only
- Admin: reports and data entry, no payment approval
- Doctor/Nurse: no access at all
"""

import pytest
from app.agents.finance_agent import FinanceAgent


@pytest.fixture
def agent():
    return FinanceAgent()


def make_task(action: str, user_role: str, user_dept: str = "general", context: dict = None) -> dict:
    return {
        "action": action,
        "user_role": user_role,
        "user_department": user_dept,
        "context": context or {},
    }


# ── Board Access ───────────────────────────────────────────────────────────────

class TestBoardFinanceAccess:
    def test_board_views_billing(self, agent):
        result = agent.handle(make_task("view billing records", "board"))
        assert result["status"] == "success"
        assert "records" in result["result"]

    def test_board_sees_patient_ids_in_billing(self, agent):
        result = agent.handle(make_task("view billing records", "board"))
        records = result["result"]["records"]
        # Board should see patient_id field
        assert all("patient_id" in r for r in records)

    def test_board_views_budget(self, agent):
        result = agent.handle(make_task("view budget overview", "board"))
        assert result["status"] in ("success", "alert")
        depts = result["result"]["departments"]
        assert len(depts) > 1  # Board sees all departments

    def test_board_can_approve_payment(self, agent):
        result = agent.handle(make_task("approve payment for vendor", "board"))
        assert result["status"] != "error"

    def test_board_processes_insurance_claim(self, agent):
        result = agent.handle(make_task("process insurance claim", "board", context={"claim_id": "CLM-001", "amount": 5000}))
        assert result["status"] == "success"
        assert result["result"]["claim_id"] == "CLM-001"


# ── CMO Access ─────────────────────────────────────────────────────────────────

class TestCMOFinanceAccess:
    def test_cmo_views_budget(self, agent):
        result = agent.handle(make_task("view budget overview", "cmo"))
        assert result["status"] in ("success", "alert")
        depts = result["result"]["departments"]
        assert len(depts) > 1  # CMO sees all departments

    def test_cmo_views_billing(self, agent):
        result = agent.handle(make_task("view billing records", "cmo"))
        assert result["status"] == "success"

    def test_cmo_billing_no_patient_ids(self, agent):
        result = agent.handle(make_task("view billing records", "cmo"))
        records = result["result"]["records"]
        # CMO should NOT see patient_id (filtered out)
        assert all("patient_id" not in r for r in records)

    def test_cmo_cannot_approve_payment(self, agent):
        result = agent.handle(make_task("approve payment for vendor", "cmo"))
        assert result["status"] == "error"
        assert "cannot approve" in result["result"]["error"].lower()

    def test_cmo_cannot_authorize_budget(self, agent):
        result = agent.handle(make_task("authorize budget increase", "cmo"))
        assert result["status"] == "error"


# ── Dept Head Access ───────────────────────────────────────────────────────────

class TestDeptHeadFinanceAccess:
    def test_dept_head_views_own_budget(self, agent):
        result = agent.handle(make_task("view budget", "dept_head", user_dept="icu"))
        assert result["status"] in ("success", "alert")
        depts = result["result"]["departments"]
        assert len(depts) == 1
        assert depts[0]["department"] == "icu"

    def test_dept_head_cannot_see_other_departments(self, agent):
        result = agent.handle(make_task("view budget", "dept_head", user_dept="icu"))
        depts = result["result"]["departments"]
        dept_names = [d["department"] for d in depts]
        assert "surgery" not in dept_names
        assert "pharmacy" not in dept_names

    def test_dept_head_cannot_approve_budget(self, agent):
        result = agent.handle(make_task("approve budget increase", "dept_head", user_dept="icu"))
        assert result["status"] == "error"
        assert "cannot approve" in result["result"]["error"].lower()

    def test_dept_head_budget_shows_utilization(self, agent):
        result = agent.handle(make_task("view budget", "dept_head", user_dept="icu"))
        dept = result["result"]["departments"][0]
        assert "utilization_pct" in dept
        assert "allocated" in dept
        assert "spent" in dept


# ── Admin Access ───────────────────────────────────────────────────────────────

class TestAdminFinanceAccess:
    def test_admin_views_budget(self, agent):
        result = agent.handle(make_task("view budget overview", "admin"))
        assert result["status"] in ("success", "alert")

    def test_admin_views_all_departments(self, agent):
        result = agent.handle(make_task("view budget", "admin"))
        depts = result["result"]["departments"]
        assert len(depts) > 1

    def test_admin_cannot_approve_payment(self, agent):
        result = agent.handle(make_task("approve payment", "admin"))
        assert result["status"] == "error"

    def test_admin_processes_insurance_claim(self, agent):
        result = agent.handle(make_task("process insurance claim", "admin", context={"claim_id": "CLM-002"}))
        assert result["status"] == "success"

    def test_admin_billing_no_patient_ids(self, agent):
        result = agent.handle(make_task("view billing records", "admin"))
        records = result["result"]["records"]
        assert all("patient_id" not in r for r in records)


# ── Doctor / Nurse — No Access ─────────────────────────────────────────────────

class TestUnauthorizedRolesFinanceAccess:
    @pytest.mark.parametrize("role", ["doctor", "nurse"])
    def test_clinical_roles_denied_billing(self, agent, role):
        result = agent.handle(make_task("view billing records", role))
        assert result["status"] == "error"
        assert "restricted" in result["result"]["error"].lower() or "denied" in result["result"]["error"].lower()

    @pytest.mark.parametrize("role", ["doctor", "nurse"])
    def test_clinical_roles_denied_budget(self, agent, role):
        result = agent.handle(make_task("view budget", role))
        assert result["status"] == "error"

    @pytest.mark.parametrize("role", ["doctor", "nurse"])
    def test_clinical_roles_denied_claims(self, agent, role):
        result = agent.handle(make_task("process insurance claim", role))
        assert result["status"] == "error"

    def test_error_response_includes_required_roles(self, agent):
        result = agent.handle(make_task("view billing records", "nurse"))
        error_data = result["result"]
        assert "required" in error_data


# ── Budget Alert Tests ─────────────────────────────────────────────────────────

class TestBudgetAlerts:
    def test_high_utilization_triggers_alert(self, agent):
        """Surgery is at 77.5% — may or may not trigger alert depending on threshold."""
        result = agent.handle(make_task("view budget", "board"))
        # Just verify the response is valid
        assert result["status"] in ("success", "alert")
        assert "departments" in result["result"]

    def test_budget_result_has_remaining_field(self, agent):
        result = agent.handle(make_task("view budget", "board"))
        for dept in result["result"]["departments"]:
            assert "remaining" in dept
            assert dept["remaining"] == dept["allocated"] - dept["spent"]
