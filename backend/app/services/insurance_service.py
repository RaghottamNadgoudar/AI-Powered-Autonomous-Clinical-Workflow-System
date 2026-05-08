"""
InsuranceService — Patient Coverage Management.

Adapted from OpenEMR's InsuranceService.php and insurance_data table.

Supports primary/secondary/tertiary payer hierarchy.
Handles policy CRUD and active coverage lookup.
"""

import uuid
import logging
from datetime import datetime, timezone, date
from typing import Optional

logger = logging.getLogger(__name__)


def _generate_policy_id() -> str:
    return f"POL-{uuid.uuid4().hex[:6].upper()}"


class InsuranceService:
    """
    Service layer for patient insurance policy management.
    Mirrors OpenEMR's InsuranceService pattern — validation + persistence.
    """

    def __init__(self):
        from app.services.supabase_client import get_supabase
        self._sb = get_supabase()

    def add_policy(
        self,
        patient_id: str,
        provider_name: str,
        policy_number: str,
        policy_type: str = "primary",
        plan_name: str = "",
        group_number: str = "",
        subscriber_name: str = "",
        subscriber_relationship: str = "self",
        copay: float = 0.0,
        effective_date: Optional[str] = None,
        end_date: Optional[str] = None,
        created_by: str = "system",
    ) -> dict:
        """
        Register a new insurance policy for a patient.
        Mirrors OpenEMR's InsuranceService::insert().
        """
        if policy_type not in ("primary", "secondary", "tertiary"):
            raise ValueError(f"Invalid policy type: {policy_type}")

        policy_id = _generate_policy_id()
        payload = {
            "policy_id":               policy_id,
            "patient_id":              patient_id,
            "type":                    policy_type,
            "provider_name":           provider_name,
            "plan_name":               plan_name,
            "policy_number":           policy_number,
            "group_number":            group_number,
            "subscriber_name":         subscriber_name,
            "subscriber_relationship": subscriber_relationship,
            "copay":                   round(float(copay), 2),
            "effective_date":          effective_date or date.today().isoformat(),
            "end_date":                end_date,
            "is_active":               True,
            "created_by":              created_by,
            "created_at":              datetime.now(timezone.utc).isoformat(),
        }

        res = self._sb.table("insurance_policies").insert(payload).execute()
        if not res.data:
            raise RuntimeError(f"Failed to add insurance policy for patient {patient_id}")

        logger.info("[InsuranceService] Added %s policy %s for patient %s",
                    policy_type, policy_id, patient_id)
        return res.data[0]

    def get_active_policies(self, patient_id: str) -> list:
        """
        Return patient's active insurance policies ordered by type.
        Mirrors OpenEMR's getPoliciesOrganizedByTypeForPatientPid().
        """
        res = (
            self._sb.table("insurance_policies")
            .select("*")
            .eq("patient_id", patient_id)
            .eq("is_active", True)
            .execute()
        )
        policies = res.data or []

        # Order: primary → secondary → tertiary
        order = {"primary": 0, "secondary": 1, "tertiary": 2}
        return sorted(policies, key=lambda p: order.get(p.get("type", "primary"), 9))

    def get_primary_policy(self, patient_id: str) -> Optional[dict]:
        """Get the patient's primary insurance policy."""
        res = (
            self._sb.table("insurance_policies")
            .select("*")
            .eq("patient_id", patient_id)
            .eq("type", "primary")
            .eq("is_active", True)
            .limit(1)
            .execute()
        )
        return res.data[0] if res.data else None

    def deactivate_policy(self, policy_id: str) -> dict:
        """Mark a policy as inactive (end coverage)."""
        res = (
            self._sb.table("insurance_policies")
            .update({"is_active": False, "end_date": date.today().isoformat()})
            .eq("policy_id", policy_id)
            .execute()
        )
        logger.info("[InsuranceService] Deactivated policy %s", policy_id)
        return res.data[0] if res.data else {}

    def get_policy(self, policy_id: str) -> Optional[dict]:
        res = self._sb.table("insurance_policies").select("*").eq("policy_id", policy_id).execute()
        return res.data[0] if res.data else None

    def format_coverage_summary(self, patient_id: str) -> str:
        """Human-readable coverage summary for agent responses."""
        policies = self.get_active_policies(patient_id)
        if not policies:
            return f"Patient {patient_id} has no active insurance coverage on file."
        lines = [f"Insurance coverage for patient {patient_id}:"]
        for p in policies:
            lines.append(
                f"  {p['type'].title()}: {p['provider_name']} | "
                f"Policy #{p['policy_number']} | "
                f"Copay: ${p.get('copay', 0):.2f}"
            )
        return "\n".join(lines)


# Singleton
insurance_service = InsuranceService()
