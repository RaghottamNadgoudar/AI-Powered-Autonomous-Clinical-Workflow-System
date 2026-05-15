"""
4-step Access Decision Engine.

Returns an AccessDecision for every request.
All decisions are passed to the HIPAA AuditLogger.

DECISION PIPELINE:
  Step 0 — Temporal validity (account expiry, shift gating)
  Step 1 — RBAC permission check (does any role grant this action?)
  Step 2 — Department scope (horizontal isolation)
  Step 3 — Restricted patient check (VIP / explicit allow-list)
  Step 4 — Patient ownership (is the doctor/nurse assigned to this patient?)
  Step 4b — Break-glass fallback (if ownership denied, check for override token)
"""

import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Optional

from app.core.auth.rbac import (
    HospitalRole,
    has_permission,
    can_access_department,
    get_max_role_level,
)
from app.core.auth.access_context import AccessContext
from app.core.auth.audit_logger import HIPAAAuditLogger
from app.core.auth.break_glass import validate_break_glass_token

logger = logging.getLogger(__name__)


@dataclass
class AccessDecision:
    """Result of running the 4-step decision pipeline."""
    allowed: bool
    decision: str          # ALLOW | DENY | BREAK_GLASS | ESCALATE
    reason: str
    audit_log_id: Optional[str] = None


class AccessEngine:
    """
    4-step access decision engine.

    Usage:
        engine = AccessEngine(supabase)
        decision = engine.decide_sync(ctx)
        if not decision.allowed:
            raise HTTPException(403, detail=decision.reason)
    """

    def __init__(self, supabase):
        self.supabase = supabase
        self.audit = HIPAAAuditLogger(supabase)

    def decide_sync(self, ctx: AccessContext) -> AccessDecision:
        """
        Run all 4 checks in order. Short-circuit on first failure.
        Always writes an audit log row before returning.
        """

        # Step 0: Temporal validity
        valid, reason = self._check_temporal_validity(ctx)
        if not valid:
            return self._deny_sync(ctx, reason)

        # Step 1: RBAC — does any role permit this action?
        if ctx.action and not has_permission(ctx.roles, ctx.action):
            return self._deny_sync(ctx, f"no role grants permission '{ctx.action}'")

        # Step 2: Department scope
        if ctx.target_department:
            if not can_access_department(ctx.roles, ctx.department, ctx.target_department):
                return self._deny_sync(
                    ctx,
                    f"horizontal isolation: user dept '{ctx.department}' "
                    f"cannot access '{ctx.target_department}'"
                )

        # Step 3: Restricted patient check
        can_access, reason = self._check_restricted_patient(ctx)
        if not can_access:
            return self._deny_sync(ctx, reason)

        # Step 4: Patient ownership
        is_owner, reason = self._check_patient_ownership(ctx)
        if not is_owner:
            # Check for break-glass override before denying
            if ctx.break_glass_token:
                bg_valid, bg_reason = validate_break_glass_token(
                    ctx.break_glass_token, ctx.user_id, ctx.patient_id, self.supabase
                )
                if bg_valid:
                    return self._allow_sync(
                        ctx, f"break-glass override: {bg_reason}", break_glass=True
                    )
            return self._deny_sync(ctx, reason)

        return self._allow_sync(ctx, "all checks passed")

    # ── Step 0: Temporal checks ───────────────────────────────────────────────

    def _check_temporal_validity(self, ctx: AccessContext) -> tuple[bool, str]:
        """Check account expiry and shift gating."""
        now = datetime.utcnow()

        # Account expiry
        if ctx.valid_until and now > ctx.valid_until:
            return False, f"user account expired at {ctx.valid_until.isoformat()}"

        # Shift gating for shift-required roles
        shift_gated_roles = {HospitalRole.NURSE, HospitalRole.RECEPTIONIST}
        shift_gated_actions = {
            "read:assigned_patients", "write:vitals", "write:care_notes"
        }

        if (
            set(ctx.roles) & shift_gated_roles
            and ctx.action in shift_gated_actions
            and ctx.shift_id is None
        ):
            return False, "action requires an active shift — user is not currently on shift"

        return True, "temporal check passed"

    # ── Step 3: Restricted patient ────────────────────────────────────────────

    def _check_restricted_patient(self, ctx: AccessContext) -> tuple[bool, str]:
        """
        For restricted patients, ONLY users in the explicit allow-list can access.
        This overrides role level — even CMO is blocked unless explicitly listed.
        """
        if not ctx.patient_id:
            return True, "no patient context"

        try:
            r = (
                self.supabase.table("patients")
                .select("restricted")
                .eq("id", ctx.patient_id)
                .single()
                .execute()
            )
            if not r.data or not r.data.get("restricted", False):
                return True, "patient is not restricted"
        except Exception:
            # If we can't verify, allow access (fail open for availability)
            return True, "restriction check unavailable"

        # Patient IS restricted — check explicit allow-list
        try:
            a = (
                self.supabase.table("patient_restricted_access")
                .select("id")
                .eq("patient_id", ctx.patient_id)
                .eq("user_id", ctx.user_id)
                .eq("is_active", True)
                .execute()
            )
            if a.data:
                return True, "user is in restricted access allow-list"
        except Exception as e:
            logger.error(f"Restricted patient allow-list check failed: {e}")
            return False, "could not verify restricted access allow-list"

        return False, f"patient {ctx.patient_id} is restricted — user not in allow-list"

    # ── Step 4: Patient ownership ─────────────────────────────────────────────

    def _check_patient_ownership(self, ctx: AccessContext) -> tuple[bool, str]:
        """
        Verify the requesting user is assigned to this patient.
        Only enforced for ownership-required permissions.
        High-privilege roles (DEPT_HEAD and above) bypass this check.
        """
        if not ctx.patient_id:
            return True, "no patient context"

        ownership_required_permissions = {
            "read:own_patients",
            "write:clinical_notes",
            "write:medication_order",
            "write:discharge_plan",
            "read:lab_results",
            "read:radiology_reports",
        }

        if ctx.action not in ownership_required_permissions:
            return True, "ownership not required for this action"

        # High-privilege roles bypass ownership
        max_level = get_max_role_level(ctx.roles)
        if max_level >= 70:  # DEPT_HEAD and above
            return True, "high-privilege bypass"

        # Query the assignment table
        assigned = self._get_assigned_patients_sync(ctx.user_id, ctx.shift_id)
        if ctx.patient_id in assigned:
            return True, "patient is assigned to user"

        return False, f"patient {ctx.patient_id} is not assigned to user {ctx.user_id}"

    def _get_assigned_patients_sync(
        self, user_id: str, shift_id: Optional[str]
    ) -> set[str]:
        """
        Query patient_provider_assignments for this user's current assignments.
        Optionally filter by shift if shift_id is provided.
        """
        try:
            q = (
                self.supabase.table("patient_provider_assignments")
                .select("patient_id")
                .eq("provider_id", user_id)
                .eq("is_active", True)
            )
            if shift_id:
                q = q.eq("shift_id", shift_id)

            r = q.execute()
            return {row["patient_id"] for row in (r.data or [])}
        except Exception as e:
            logger.error(f"Assignment fetch failed for {user_id}: {e}")
            return set()  # Fail closed — deny if we can't verify

    # ── Decision helpers ──────────────────────────────────────────────────────

    def _allow_sync(
        self, ctx: AccessContext, reason: str, break_glass: bool = False
    ) -> AccessDecision:
        """Log and return an ALLOW decision."""
        decision_str = "BREAK_GLASS" if break_glass else "ALLOW"
        log_id = self.audit.log_sync(
            ctx, decision_str, reason,
            break_glass_token=ctx.break_glass_token if break_glass else None,
        )
        return AccessDecision(
            allowed=True, decision=decision_str, reason=reason, audit_log_id=log_id
        )

    def _deny_sync(self, ctx: AccessContext, reason: str) -> AccessDecision:
        """Log and return a DENY decision."""
        log_id = self.audit.log_sync(ctx, "DENY", reason)
        return AccessDecision(
            allowed=False, decision="DENY", reason=reason, audit_log_id=log_id
        )


# ── Module singleton ──────────────────────────────────────────────────────────

_engine_instance: Optional[AccessEngine] = None


def get_rbac_engine() -> AccessEngine:
    """Get or create the global RBAC access engine instance."""
    global _engine_instance
    if _engine_instance is None:
        from app.services.supabase_client import get_supabase
        _engine_instance = AccessEngine(get_supabase())
    return _engine_instance
