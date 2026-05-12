"""
PriorAuthService — Prior Authorization (PA) Lifecycle Management.

Adapted from the billing_agent_blueprint.md PA workflow:
  1. check_pa_required(cpt_code) → bool
  2. initiate_pa()               → creates PA request
  3. update_pa_status()           → PENDING → APPROVED / DENIED / EXPIRED
  4. block_if_pa_pending()        → invoice/claim gating

CPT codes flagged for PA are stored in `cpt_pa_requirements` reference table.
"""

import uuid
import logging
from datetime import datetime, timezone, date, timedelta
from typing import Optional

logger = logging.getLogger(__name__)


def _generate_auth_id() -> str:
    date_str = datetime.now().strftime("%Y%m%d")
    return f"PA-{date_str}-{uuid.uuid4().hex[:4].upper()}"


class PriorAuthService:
    """
    Service layer for Prior Authorization management.
    Agents call this — never touch prior_authorizations directly.
    """

    def __init__(self):
        from app.services.supabase_client import get_supabase
        self._sb = get_supabase()

    # ── PA Requirement Check ─────────────────────────────────────────────────

    def check_pa_required(self, cpt_code: str) -> bool:
        """Check if a CPT code requires Prior Authorization."""
        try:
            res = (
                self._sb.table("cpt_pa_requirements")
                .select("requires_pa")
                .eq("cpt_code", cpt_code.strip())
                .execute()
            )
            if res.data:
                return bool(res.data[0].get("requires_pa", False))
        except Exception as e:
            logger.warning(f"[PriorAuthService] PA lookup failed for {cpt_code}: {e}")
        return False

    def get_cpt_info(self, cpt_code: str) -> Optional[dict]:
        """Get CPT code description and PA requirement info."""
        try:
            res = (
                self._sb.table("cpt_pa_requirements")
                .select("*")
                .eq("cpt_code", cpt_code.strip())
                .execute()
            )
            return res.data[0] if res.data else None
        except Exception:
            return None

    # ── PA Initiation ────────────────────────────────────────────────────────

    def initiate_pa(
        self,
        patient_id: str,
        encounter_id: str,
        policy_id: str,
        cpt_code: str,
        icd10_code: str,
        requested_by: str = "system",
        notes: str = "",
    ) -> dict:
        """
        Create a new Prior Authorization request.
        Returns the created PA record.
        """
        auth_id = _generate_auth_id()
        now = datetime.now(timezone.utc).isoformat()

        payload = {
            "auth_id":      auth_id,
            "patient_id":   patient_id,
            "encounter_id": encounter_id,
            "policy_id":    policy_id,
            "cpt_code":     cpt_code.strip(),
            "icd10_code":   icd10_code.strip(),
            "requested_by": requested_by,
            "requested_at": now,
            "status":       "PENDING",
            "notes":        notes,
            "created_at":   now,
        }

        res = self._sb.table("prior_authorizations").insert(payload).execute()
        if not res.data:
            raise RuntimeError(f"Failed to create PA for patient {patient_id}")

        logger.info(
            "[PriorAuthService] PA %s created: CPT=%s ICD10=%s patient=%s",
            auth_id, cpt_code, icd10_code, patient_id,
        )
        return res.data[0]

    # ── PA Status Management ─────────────────────────────────────────────────

    def update_pa_status(
        self,
        auth_id: str,
        status: str,
        auth_number: Optional[str] = None,
        auth_expiry: Optional[str] = None,
        denial_reason: Optional[str] = None,
    ) -> dict:
        """
        Transition a PA request through its lifecycle.
        Valid statuses: PENDING → APPROVED / DENIED / EXPIRED
        """
        valid = {"PENDING", "APPROVED", "DENIED", "EXPIRED"}
        if status.upper() not in valid:
            raise ValueError(f"Invalid PA status: {status}. Must be one of {valid}")

        update = {"status": status.upper()}
        if auth_number:
            update["auth_number"] = auth_number
        if auth_expiry:
            update["auth_expiry"] = auth_expiry
        if denial_reason:
            update["denial_reason"] = denial_reason

        res = (
            self._sb.table("prior_authorizations")
            .update(update)
            .eq("auth_id", auth_id)
            .execute()
        )
        if not res.data:
            raise ValueError(f"PA {auth_id} not found")

        logger.info("[PriorAuthService] PA %s → %s", auth_id, status.upper())
        return res.data[0]

    # ── Queries ──────────────────────────────────────────────────────────────

    def get_pa_for_encounter(self, encounter_id: str) -> list:
        """Get all PA requests for an encounter."""
        res = (
            self._sb.table("prior_authorizations")
            .select("*")
            .eq("encounter_id", encounter_id)
            .order("created_at", desc=True)
            .execute()
        )
        return res.data or []

    def get_pa_by_id(self, auth_id: str) -> Optional[dict]:
        """Get a specific PA by its ID."""
        res = (
            self._sb.table("prior_authorizations")
            .select("*")
            .eq("auth_id", auth_id)
            .execute()
        )
        return res.data[0] if res.data else None

    def get_expiring_pas(self, days_ahead: int = 7) -> list:
        """Get PAs expiring within the given number of days."""
        cutoff = (date.today() + timedelta(days=days_ahead)).isoformat()
        res = (
            self._sb.table("prior_authorizations")
            .select("*")
            .eq("status", "APPROVED")
            .lte("auth_expiry", cutoff)
            .order("auth_expiry")
            .execute()
        )
        return res.data or []

    def get_pending_pas(self) -> list:
        """Get all pending PA requests."""
        res = (
            self._sb.table("prior_authorizations")
            .select("*")
            .eq("status", "PENDING")
            .order("requested_at", desc=True)
            .execute()
        )
        return res.data or []

    # ── Invoice/Claim Gating ─────────────────────────────────────────────────

    def block_if_pa_pending(self, encounter_id: str) -> Optional[str]:
        """
        Check if any CPT on the encounter requires PA but doesn't have
        an APPROVED PA. Returns a blocking message or None.
        """
        # Get line items for this encounter
        lines = (
            self._sb.table("encounter_billing")
            .select("code, code_text")
            .eq("encounter_id", encounter_id)
            .in_("status", ["pending", "billed"])
            .execute()
            .data or []
        )

        blocked_codes = []
        for line in lines:
            code = line.get("code", "")
            if not self.check_pa_required(code):
                continue

            # Check if there's an APPROVED PA for this CPT + encounter
            pa_res = (
                self._sb.table("prior_authorizations")
                .select("auth_id, status")
                .eq("encounter_id", encounter_id)
                .eq("cpt_code", code)
                .eq("status", "APPROVED")
                .execute()
            )
            if not pa_res.data:
                blocked_codes.append(f"{code} ({line.get('code_text', 'Unknown')})")

        if blocked_codes:
            return (
                f"Cannot proceed: Prior Authorization required but not approved "
                f"for CPT codes: {', '.join(blocked_codes)}. "
                f"Please initiate PA before generating invoice/claim."
            )
        return None


# Singleton
prior_auth_service = PriorAuthService()
