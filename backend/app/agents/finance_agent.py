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
        user_dept = task.get("user_department", "")

        # Role-based access control for Finance
        # Board: Full access (all financial data, can approve payments)
        # CMO: Read access (view budgets, cost analysis)
        # Dept Head: Read access (own department budget only)
        # Admin: Read access (reports), limited write (data entry)
        # Others: No access
        
        if user_role == HospitalRole.BOARD.value:
            # Board has full access
            pass
        elif user_role == HospitalRole.CMO.value:
            # CMO can view but not approve payments
            if any(k in action for k in ["approve", "authorize", "payment"]):
                return self._error(
                    "Access denied: CMO cannot approve payments. Contact Board for authorization.",
                    {"your_role": user_role, "required": "board"},
                )
        elif user_role == HospitalRole.DEPT_HEAD.value:
            # Dept Head can only view own department budget
            if any(k in action for k in ["approve", "authorize", "payment"]):
                return self._error(
                    "Access denied: Department Heads cannot approve budgets.",
                    {"your_role": user_role, "required": "board"},
                )
        elif user_role == HospitalRole.ADMIN.value:
            # Admin can view reports and do data entry
            if any(k in action for k in ["approve", "authorize", "payment"]):
                return self._error(
                    "Access denied: Admin cannot approve payments.",
                    {"your_role": user_role, "required": "board"},
                )
        else:
            # Doctor, Nurse, etc. - no access
            return self._error(
                "Access denied: Financial data is restricted to Board, CMO, and Finance staff.",
                {"your_role": user_role, "required": ["board", "cmo", "dept_head", "admin"]},
            )

        if any(k in action for k in ["billing", "invoice", "bill"]):
            return self._get_billing(context, user_role)
        elif any(k in action for k in ["budget", "cost", "spend", "variance"]):
            return self._get_budget_overview(user_role, user_dept)
        elif any(k in action for k in ["claim", "insurance"]):
            return self._process_claim(context, user_role)
        else:
            return self._get_budget_overview(user_role, user_dept)

    def _get_billing(self, context: dict, user_role: str) -> dict:
        """Get billing records with role-based filtering"""
        status_filter = context.get("status")
        records = _BILLING_RECORDS
        if status_filter:
            records = [r for r in records if r["status"] == status_filter]

        # Board sees all details, others see summary only
        if user_role != HospitalRole.BOARD.value:
            # Filter out sensitive patient details for non-Board users
            records = [
                {
                    "id": r["id"],
                    "amount": r["amount"],
                    "status": r["status"],
                    "department": r["department"]
                }
                for r in records
            ]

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
            "access_level": user_role,
        }
        if alerts:
            return self._alert(result, alerts, "Billing records retrieved — action needed")
        return self._success(result, "Billing records retrieved")

    def _get_budget_overview(self, user_role: str, user_dept: str) -> dict:
        """Get budget overview with role-based filtering"""
        overview = []
        alerts = []
        
        # Dept Head can only see own department budget
        if user_role == HospitalRole.DEPT_HEAD.value:
            if user_dept in _BUDGET:
                data = _BUDGET[user_dept]
                utilization = data["spent"] / data["allocated"] * 100
                overview.append({
                    "department": user_dept,
                    "allocated": data["allocated"],
                    "spent": data["spent"],
                    "remaining": data["allocated"] - data["spent"],
                    "utilization_pct": round(utilization, 1),
                })
                if utilization > 85:
                    alerts.append(f"BUDGET ALERT: {user_dept} at {utilization:.1f}% of budget")
        else:
            # Board, CMO, Admin see all departments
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
            "access_level": user_role,
            "filtered_to_department": user_dept if user_role == HospitalRole.DEPT_HEAD.value else None,
        }
        if alerts:
            return self._alert(result, alerts, "Budget overview — overspend risk detected")
        return self._success(result, "Budget overview retrieved")

    def _process_claim(self, context: dict, user_role: str) -> dict:
        """Process insurance claim - Board and Admin only"""
        if user_role not in [HospitalRole.BOARD.value, HospitalRole.ADMIN.value]:
            return self._error(
                "Access denied: Only Board and Admin can process insurance claims.",
                {"your_role": user_role, "required": ["board", "admin"]},
            )
        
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
                "processed_by": user_role,
            },
            f"Insurance claim {claim_id} submitted for processing",
        )


finance_agent = FinanceAgent()
