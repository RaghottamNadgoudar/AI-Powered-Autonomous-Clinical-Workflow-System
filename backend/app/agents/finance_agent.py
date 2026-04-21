"""
Finance Agent — Billing, insurance claims, cost analytics.
RESTRICTED: Only accessible by Board and Finance-role users.
RBAC enforced at both orchestrator and agent level.
"""

import logging
from datetime import datetime, timezone
from app.agents.base_agent import BaseAgent
from app.core.auth.rbac import HospitalRole

logger = logging.getLogger(__name__)

# Mock financial data
_BILLING_RECORDS: list[dict] = [
    {"id": "BILL-001", "patient_id": "PT-1001", "amount": 45000, "status": "pending", "department": "icu"},
    {"id": "BILL-002", "patient_id": "PT-1002", "amount": 12000, "status": "paid",    "department": "er"},
    {"id": "BILL-003", "patient_id": "PT-1003", "amount": 78000, "status": "pending", "department": "surgery"},
    {"id": "BILL-004", "patient_id": "PT-1004", "amount": 5500,  "status": "disputed","department": "lab"},
]

_BUDGET = {
    "icu":      {"allocated": 500000, "spent": 312000},
    "surgery":  {"allocated": 800000, "spent": 620000},
    "pharmacy": {"allocated": 200000, "spent": 145000},
    "er":       {"allocated": 300000, "spent": 198000},
    "lab":      {"allocated": 150000, "spent": 89000},
}


class FinanceAgent(BaseAgent):
    def __init__(self):
        super().__init__(department="finance", name="Finance & Billing Agent")

    def handle(self, task: dict) -> dict:
        action = task.get("action", "").lower()
        context = task.get("context", {})
        user_role = task.get("user_role", "")

        # Finance data is Board/Finance-only
        allowed_roles = {HospitalRole.BOARD.value, HospitalRole.CMO.value}
        if user_role not in allowed_roles:
            return self._error(
                "Access denied: Financial data is restricted to Board and CMO.",
                {"your_role": user_role, "required": list(allowed_roles)},
            )

        if any(k in action for k in ["billing", "invoice", "bill"]):
            return self._get_billing(context)
        elif any(k in action for k in ["budget", "cost", "spend", "variance"]):
            return self._get_budget_overview()
        elif any(k in action for k in ["claim", "insurance"]):
            return self._process_claim(context)
        else:
            return self._get_budget_overview()

    def _get_billing(self, context: dict) -> dict:
        status_filter = context.get("status")
        records = _BILLING_RECORDS
        if status_filter:
            records = [r for r in records if r["status"] == status_filter]

        total_pending = sum(r["amount"] for r in _BILLING_RECORDS if r["status"] == "pending")
        total_paid = sum(r["amount"] for r in _BILLING_RECORDS if r["status"] == "paid")

        alerts = []
        disputed = [r for r in _BILLING_RECORDS if r["status"] == "disputed"]
        if disputed:
            alerts.append(f"{len(disputed)} billing record(s) in disputed status — review required.")

        result = {
            "records": records,
            "summary": {
                "total_pending": total_pending,
                "total_paid": total_paid,
                "disputed_count": len(disputed),
            },
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        if alerts:
            return self._alert(result, alerts, "Billing records retrieved — action needed")
        return self._success(result, "Billing records retrieved")

    def _get_budget_overview(self) -> dict:
        overview = []
        alerts = []
        for dept, data in _BUDGET.items():
            utilization = data["spent"] / data["allocated"] * 100
            overview.append({
                "department": dept,
                "allocated": data["allocated"],
                "spent": data["spent"],
                "remaining": data["allocated"] - data["spent"],
                "utilization_pct": round(utilization, 1),
            })
            if utilization > 85:
                alerts.append(f"BUDGET ALERT: {dept} at {utilization:.1f}% of budget")

        result = {
            "departments": overview,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        if alerts:
            return self._alert(result, alerts, "Budget overview — overspend risk detected")
        return self._success(result, "Budget overview retrieved")

    def _process_claim(self, context: dict) -> dict:
        claim_id = context.get("claim_id", f"CLM-{datetime.now().strftime('%H%M%S')}")
        patient_id = context.get("patient_id", "unknown")
        amount = context.get("amount", 0)
        return self._success(
            {
                "claim_id": claim_id,
                "patient_id": patient_id,
                "amount": amount,
                "status": "submitted",
                "submitted_at": datetime.now(timezone.utc).isoformat(),
            },
            f"Insurance claim {claim_id} submitted for processing",
        )


finance_agent = FinanceAgent()
