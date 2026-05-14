"""
DenialService — Claim Denial & Appeal Management.

Adapted from the billing_agent_blueprint.md denial workflow:
  1. record_denial()           → logs denial with reason code
  2. suggest_corrective_action() → looks up denial_reason_codes table
  3. resubmit_claim()          → corrects and resubmits
  4. appeal_claim()            → formal appeal with documentation
  5. write_off()               → final write-off for uncollectible amounts

Denial reason codes follow ANSI X12 835 standards (CO-, PR-, OA- prefixes).
"""

import uuid
import logging
from datetime import datetime, timezone
from typing import Optional

logger = logging.getLogger(__name__)


def _generate_denial_id() -> str:
    date_str = datetime.now().strftime("%Y%m%d")
    return f"DNL-{date_str}-{uuid.uuid4().hex[:4].upper()}"


class DenialService:
    """
    Service layer for claim denial tracking and resolution.
    """

    def __init__(self):
        from app.services.supabase_client import get_supabase
        self._sb = get_supabase()

    # ── Record Denial ────────────────────────────────────────────────────────

    def record_denial(
        self,
        claim_id: str,
        denial_code: str,
        denial_reason: Optional[str] = None,
        created_by: str = "system",
    ) -> dict:
        """
        Record a claim denial. Looks up the denial code for standard reason
        text if none provided. Also transitions the claim status to 'denied'.
        """
        # Validate claim exists
        claim_res = self._sb.table("claims").select("claim_id, status").eq("claim_id", claim_id).execute()
        if not claim_res.data:
            raise ValueError(f"Claim {claim_id} not found")

        # Look up denial code for standard text
        if not denial_reason:
            code_res = (
                self._sb.table("denial_reason_codes")
                .select("description")
                .eq("code", denial_code.strip())
                .execute()
            )
            if code_res.data:
                denial_reason = code_res.data[0]["description"]
            else:
                denial_reason = f"Denial code: {denial_code}"

        # Get suggested corrective action
        corrective = self.suggest_corrective_action(denial_code)

        denial_id = _generate_denial_id()
        now = datetime.now(timezone.utc).isoformat()

        payload = {
            "denial_id":        denial_id,
            "claim_id":         claim_id,
            "denial_code":      denial_code.strip(),
            "denial_reason":    denial_reason,
            "corrective_action": corrective,
            "created_at":       now,
        }

        res = self._sb.table("claim_denials").insert(payload).execute()
        if not res.data:
            raise RuntimeError(f"Failed to record denial for claim {claim_id}")

        # Update claim status to 'denied'
        self._sb.table("claims").update({
            "status": "denied",
            "adjudicated_at": now,
        }).eq("claim_id", claim_id).execute()

        # Record in status history
        old_status = claim_res.data[0].get("status", "unknown")
        self._record_status_change(claim_id, old_status, "denied", created_by,
                                   f"Denial code: {denial_code}")

        logger.info(
            "[DenialService] Denial %s recorded for claim %s (code: %s)",
            denial_id, claim_id, denial_code,
        )
        return res.data[0]

    # ── Corrective Action Lookup ─────────────────────────────────────────────

    def suggest_corrective_action(self, denial_code: str) -> str:
        """Look up the standard corrective action for a denial code."""
        try:
            res = (
                self._sb.table("denial_reason_codes")
                .select("suggested_action, description, category")
                .eq("code", denial_code.strip())
                .execute()
            )
            if res.data:
                row = res.data[0]
                return (
                    f"[{row.get('category', 'Unknown')}] {row['description']}. "
                    f"Suggested action: {row['suggested_action']}"
                )
        except Exception as e:
            logger.warning(f"[DenialService] Code lookup failed for {denial_code}: {e}")
        return f"No standard corrective action found for code {denial_code}. Review manually."

    # ── Resubmit Claim ───────────────────────────────────────────────────────

    def resubmit_claim(
        self,
        claim_id: str,
        corrective_notes: str = "",
        resubmitted_by: str = "system",
    ) -> dict:
        """
        Resubmit a denied claim after corrections.
        Updates the denial record and transitions claim back to 'submitted'.
        """
        # Validate claim is currently denied
        claim_res = self._sb.table("claims").select("*").eq("claim_id", claim_id).execute()
        if not claim_res.data:
            raise ValueError(f"Claim {claim_id} not found")

        claim = claim_res.data[0]
        if claim["status"] != "denied":
            raise ValueError(f"Claim {claim_id} is '{claim['status']}', not 'denied'. Cannot resubmit.")

        now = datetime.now(timezone.utc).isoformat()

        # Update the latest denial record
        denials = self.get_denials_for_claim(claim_id)
        if denials:
            latest = denials[0]
            self._sb.table("claim_denials").update({
                "action_taken": "RESUBMITTED",
                "corrective_action": corrective_notes or latest.get("corrective_action", ""),
                "resolved_at": now,
                "resolved_by": resubmitted_by,
            }).eq("denial_id", latest["denial_id"]).execute()

        # Transition claim back to submitted
        self._sb.table("claims").update({
            "status": "submitted",
            "submitted_at": now,
            "adjudicated_at": None,
        }).eq("claim_id", claim_id).execute()

        self._record_status_change(claim_id, "denied", "submitted", resubmitted_by,
                                   f"Resubmitted: {corrective_notes}")

        logger.info("[DenialService] Claim %s resubmitted by %s", claim_id, resubmitted_by)
        return {"claim_id": claim_id, "new_status": "submitted", "action": "resubmitted"}

    # ── Appeal Claim ─────────────────────────────────────────────────────────

    def appeal_claim(
        self,
        claim_id: str,
        appeal_reason: str = "",
        appealed_by: str = "system",
    ) -> dict:
        """
        File a formal appeal for a denied claim.
        Transitions claim status to 'appealed'.
        """
        claim_res = self._sb.table("claims").select("*").eq("claim_id", claim_id).execute()
        if not claim_res.data:
            raise ValueError(f"Claim {claim_id} not found")

        claim = claim_res.data[0]
        if claim["status"] not in ("denied", "partial"):
            raise ValueError(f"Claim {claim_id} is '{claim['status']}'. Appeals allowed only for denied/partial claims.")

        now = datetime.now(timezone.utc).isoformat()

        # Update denial record
        denials = self.get_denials_for_claim(claim_id)
        if denials:
            latest = denials[0]
            self._sb.table("claim_denials").update({
                "action_taken": "APPEALED",
                "corrective_action": appeal_reason,
            }).eq("denial_id", latest["denial_id"]).execute()

        # Transition claim
        self._sb.table("claims").update({
            "status": "appealed",
        }).eq("claim_id", claim_id).execute()

        self._record_status_change(claim_id, claim["status"], "appealed", appealed_by,
                                   f"Appeal filed: {appeal_reason}")

        logger.info("[DenialService] Claim %s appealed by %s", claim_id, appealed_by)
        return {"claim_id": claim_id, "new_status": "appealed", "action": "appealed"}

    # ── Queries ──────────────────────────────────────────────────────────────

    def get_denials_for_claim(self, claim_id: str) -> list:
        """Get all denial records for a claim, newest first."""
        res = (
            self._sb.table("claim_denials")
            .select("*")
            .eq("claim_id", claim_id)
            .order("created_at", desc=True)
            .execute()
        )
        return res.data or []

    def get_all_open_denials(self) -> list:
        """Get all unresolved denials across all claims."""
        res = (
            self._sb.table("claim_denials")
            .select("*, claims(claim_id, patient_id, total_charge, status)")
            .is_("resolved_at", "null")
            .order("created_at", desc=True)
            .execute()
        )
        return res.data or []

    def get_denial_stats(self) -> dict:
        """Get denial rate statistics."""
        try:
            total_claims = self._sb.table("claims").select("claim_id", count="exact").execute()
            total_denials = self._sb.table("claim_denials").select("denial_id", count="exact").execute()
            open_denials = (
                self._sb.table("claim_denials")
                .select("denial_id", count="exact")
                .is_("resolved_at", "null")
                .execute()
            )
            claim_count = total_claims.count or 0
            denial_count = total_denials.count or 0
            open_count = open_denials.count or 0

            return {
                "total_claims": claim_count,
                "total_denials": denial_count,
                "open_denials": open_count,
                "resolved_denials": denial_count - open_count,
                "denial_rate": round((denial_count / claim_count * 100) if claim_count else 0, 1),
            }
        except Exception as e:
            logger.warning(f"[DenialService] Stats query failed: {e}")
            return {"total_claims": 0, "total_denials": 0, "open_denials": 0,
                    "resolved_denials": 0, "denial_rate": 0}

    # ── Internal Helpers ─────────────────────────────────────────────────────

    def _record_status_change(
        self, claim_id: str, old_status: str, new_status: str,
        changed_by: str, notes: str = "",
    ):
        """Write to claim_status_history for audit trail."""
        try:
            self._sb.table("claim_status_history").insert({
                "claim_id":   claim_id,
                "old_status": old_status,
                "new_status": new_status,
                "changed_by": changed_by,
                "changed_at": datetime.now(timezone.utc).isoformat(),
                "notes":      notes,
            }).execute()
        except Exception as e:
            logger.warning(f"[DenialService] Failed to log status history: {e}")


# Singleton
denial_service = DenialService()
