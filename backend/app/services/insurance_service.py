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
                f"Copay: ${p.get('copay', 0):.2f} | "
                f"Deductible: ${p.get('deductible', 0):.2f} "
                f"(met: ${p.get('deductible_met', 0):.2f}) | "
                f"Coinsurance: {p.get('coinsurance_pct', 20)}%"
            )
            if p.get("last_verified_at"):
                lines.append(f"    Last verified: {p['last_verified_at'][:10]}")
        return "\n".join(lines)

    # ── Eligibility Verification ─────────────────────────────────────────────

    def verify_eligibility(self, patient_id: str) -> dict:
        """
        Verify insurance eligibility for a patient.
        Checks active status, coverage details, and flags any issues.
        Updates last_verified_at timestamp.

        Returns structured eligibility report.
        """
        policies = self.get_active_policies(patient_id)

        if not policies:
            return {
                "patient_id": patient_id,
                "eligible": False,
                "reason": "No active insurance policies found",
                "policies": [],
            }

        now = datetime.now(timezone.utc).isoformat()
        results = []
        overall_eligible = False

        for policy in policies:
            policy_id = policy["policy_id"]

            # Check effective/end dates
            is_current = True
            issue = None
            eff_date = policy.get("effective_date")
            end_date = policy.get("end_date")
            today_str = date.today().isoformat()

            if eff_date and eff_date > today_str:
                is_current = False
                issue = f"Policy not yet effective (starts {eff_date})"
            elif end_date and end_date < today_str:
                is_current = False
                issue = f"Policy expired on {end_date}"

            deductible = float(policy.get("deductible", 0))
            deductible_met = float(policy.get("deductible_met", 0))
            oop_max = float(policy.get("oop_max", 0))
            oop_spent = float(policy.get("oop_spent", 0))

            result = {
                "policy_id":         policy_id,
                "type":              policy.get("type", "primary"),
                "provider":          policy.get("provider_name", ""),
                "plan":              policy.get("plan_name", ""),
                "policy_number":     policy.get("policy_number", ""),
                "coverage_type":     policy.get("coverage_type", "PPO"),
                "in_network":        policy.get("in_network", True),
                "copay":             float(policy.get("copay", 0)),
                "deductible":        deductible,
                "deductible_met":    deductible_met,
                "deductible_remaining": max(0, deductible - deductible_met),
                "coinsurance_pct":   float(policy.get("coinsurance_pct", 20)),
                "oop_max":           oop_max,
                "oop_spent":         oop_spent,
                "oop_remaining":     max(0, oop_max - oop_spent) if oop_max > 0 else 0,
                "is_current":        is_current,
                "issue":             issue,
                "eligible":          is_current and policy.get("is_active", True),
            }
            results.append(result)

            if result["eligible"] and policy.get("type") == "primary":
                overall_eligible = True

            # Update last_verified_at
            try:
                self._sb.table("insurance_policies").update({
                    "last_verified_at": now,
                }).eq("policy_id", policy_id).execute()
            except Exception as e:
                logger.warning(f"[InsuranceService] Failed to update verified timestamp: {e}")

        logger.info(
            "[InsuranceService] Eligibility verified for patient %s: %s (%d policies)",
            patient_id, "ELIGIBLE" if overall_eligible else "NOT ELIGIBLE", len(results),
        )
        return {
            "patient_id": patient_id,
            "eligible":   overall_eligible,
            "reason":     "Active primary coverage found" if overall_eligible else "No eligible primary coverage",
            "policies":   results,
            "verified_at": now,
        }

    # ── Deductible / OOP Tracking ────────────────────────────────────────────

    def update_deductible_spent(
        self,
        policy_id: str,
        payment_amount: float,
    ) -> dict:
        """
        After a patient payment, update the deductible_met and oop_spent
        on their insurance policy.
        """
        pol_res = self._sb.table("insurance_policies").select("*").eq("policy_id", policy_id).execute()
        if not pol_res.data:
            raise ValueError(f"Policy {policy_id} not found")

        policy = pol_res.data[0]
        new_deductible_met = min(
            float(policy.get("deductible", 0)),
            float(policy.get("deductible_met", 0)) + payment_amount,
        )
        new_oop_spent = float(policy.get("oop_spent", 0)) + payment_amount

        update = {
            "deductible_met": round(new_deductible_met, 2),
            "oop_spent":      round(new_oop_spent, 2),
        }

        res = self._sb.table("insurance_policies").update(update).eq("policy_id", policy_id).execute()
        logger.info(
            "[InsuranceService] Updated %s: deductible_met=%.2f, oop_spent=%.2f",
            policy_id, new_deductible_met, new_oop_spent,
        )
        return res.data[0] if res.data else {}


# Singleton
insurance_service = InsuranceService()
