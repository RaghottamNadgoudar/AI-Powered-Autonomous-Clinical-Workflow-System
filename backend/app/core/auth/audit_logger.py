"""
HIPAA Audit Logger — append-only access decision logging.

Every access decision (ALLOW, DENY, BREAK_GLASS, ESCALATE) is written here.
This satisfies HIPAA 45 CFR § 164.312(b) requirements for audit controls.

IMPORTANT:
  - This table is APPEND-ONLY. No UPDATE or DELETE is ever permitted.
  - If the DB write fails, a CRITICAL log is emitted to the application logger.
  - Never skip logging for performance reasons — use async fire-and-forget if needed.
"""

import uuid
import logging
from app.core.auth.access_context import AccessContext
from dataclasses import dataclass, asdict
from typing import Optional

logger = logging.getLogger(__name__)


@dataclass
class AuditLogRow:
    """Single row in the access_audit_log table."""
    id: str
    user_id: str
    roles: list[str]              # Stored as list of role strings
    department: str
    action: str
    resource_type: str
    patient_id: Optional[str]
    target_department: Optional[str]
    decision: str                 # "ALLOW", "DENY", "BREAK_GLASS", "ESCALATE"
    reason: str                   # Human-readable explanation
    break_glass_token: Optional[str]
    ip_address: str
    request_id: str
    timestamp: str                # ISO 8601 UTC


class HIPAAAuditLogger:
    """
    Writes an audit row for every access decision.

    IMPORTANT: This must be called for EVERY decision — both ALLOW and DENY.
    Never skip logging for performance reasons. Use async fire-and-forget if
    you need to avoid blocking, but never drop the log.

    Usage:
        audit = HIPAAAuditLogger(supabase)
        log_id = audit.log_sync(ctx, decision="ALLOW", reason="RBAC passed")
    """

    def __init__(self, supabase):
        self.supabase = supabase

    def log_sync(
        self,
        ctx: "AccessContext",
        decision: str,
        reason: str,
        break_glass_token: Optional[str] = None,
    ) -> str:
        """
        Write one audit row synchronously. Returns the audit log row ID.

        Args:
            ctx:               The AccessContext for this request
            decision:          One of: ALLOW, DENY, BREAK_GLASS, ESCALATE
            reason:            Human-readable reason for the decision
            break_glass_token: The break-glass token if override was used

        Returns:
            The UUID of the written audit row (for correlation)
        """
        from app.core.auth.access_context import AccessContext  # avoid circular

        row_id = str(uuid.uuid4())
        row = AuditLogRow(
            id=row_id,
            user_id=ctx.user_id,
            roles=[r.value if hasattr(r, 'value') else str(r) for r in ctx.roles],
            department=ctx.department,
            action=ctx.action,
            resource_type=ctx.resource_type,
            patient_id=ctx.patient_id,
            target_department=ctx.target_department,
            decision=decision,
            reason=reason,
            break_glass_token=break_glass_token,
            ip_address=ctx.ip_address,
            request_id=ctx.request_id,
            timestamp=ctx.timestamp.isoformat() + "Z",
        )

        try:
            self.supabase.table("access_audit_log").insert(asdict(row)).execute()
        except Exception as e:
            # CRITICAL: log to application logger if DB write fails
            # Never let an audit failure silently disappear
            logger.critical(
                f"AUDIT LOG WRITE FAILED — this is a HIPAA compliance risk. "
                f"Decision: {decision}, User: {ctx.user_id}, Patient: {ctx.patient_id}, "
                f"Action: {ctx.action}, Reason: {reason}. Error: {e}"
            )

        return row_id

    async def log_async(
        self,
        ctx: "AccessContext",
        decision: str,
        reason: str,
        break_glass_token: Optional[str] = None,
    ) -> str:
        """
        Async wrapper — runs the synchronous DB insert in an executor
        so audit logging never blocks the event loop.
        """
        import asyncio

        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(
            None,
            lambda: self.log_sync(ctx, decision, reason, break_glass_token),
        )
