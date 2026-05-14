"""
Break-Glass Emergency Access — time-limited override for patient emergencies.

WHAT IT IS:
  Break-glass is an emergency override that lets any clinical staff access
  any patient record when normal RBAC denies them. Named after the physical
  "break glass to pull fire alarm" boxes.

RULES:
  - Any user can invoke it (but it is ALWAYS logged)
  - Requires a free-text reason (mandatory, minimum 10 characters)
  - Access expires automatically after 4 hours
  - Triggers an immediate alert to the CMO
  - Every subsequent access under break-glass is double-logged with the override token
"""

import uuid
import logging
from datetime import datetime, timedelta
from dataclasses import dataclass
from typing import Optional

logger = logging.getLogger(__name__)

BREAK_GLASS_TTL_HOURS = 4


@dataclass
class BreakGlassGrant:
    """Represents a granted break-glass override."""
    token: str
    user_id: str
    patient_id: str
    reason: str
    granted_at: datetime
    expires_at: datetime
    alerted_cmo: bool


def request_break_glass_sync(
    user_id: str,
    patient_id: str,
    reason: str,
    supabase,
) -> BreakGlassGrant:
    """
    Grant emergency access to a patient record (synchronous).

    ALWAYS call this instead of bypassing RBAC directly.
    This function:
      1. Writes a break_glass_events row immediately
      2. Returns a time-limited grant token
      3. The token must be included in subsequent AccessContext calls

    Args:
        user_id:    UUID of the user requesting override
        patient_id: UUID of the patient they need to access
        reason:     Free-text clinical reason (mandatory, min 10 chars)
        supabase:   Supabase client instance

    Returns:
        BreakGlassGrant with a token valid for 4 hours

    Raises:
        ValueError: if reason is too short
        RuntimeError: if the DB write fails (fail closed)
    """
    if not reason or len(reason.strip()) < 10:
        raise ValueError("Break-glass reason must be at least 10 characters")

    now = datetime.utcnow()
    token = str(uuid.uuid4())
    expires_at = now + timedelta(hours=BREAK_GLASS_TTL_HOURS)

    grant_row = {
        "id": token,
        "user_id": user_id,
        "patient_id": patient_id,
        "reason": reason.strip(),
        "granted_at": now.isoformat(),
        "expires_at": expires_at.isoformat(),
        "is_active": True,
    }

    # Write to DB first — if this fails, do NOT grant access
    try:
        supabase.table("break_glass_events").insert(grant_row).execute()
    except Exception as e:
        logger.error(f"Break-glass DB write failed for user {user_id}: {e}")
        raise RuntimeError("Could not log break-glass event. Access not granted.") from e

    logger.warning(
        f"BREAK-GLASS GRANTED: user={user_id}, patient={patient_id}, "
        f"reason='{reason.strip()[:80]}', expires={expires_at.isoformat()}"
    )

    return BreakGlassGrant(
        token=token,
        user_id=user_id,
        patient_id=patient_id,
        reason=reason,
        granted_at=now,
        expires_at=expires_at,
        alerted_cmo=False,  # alerting handled separately
    )


def validate_break_glass_token(
    token: str,
    user_id: str,
    patient_id: str,
    supabase,
) -> tuple[bool, str]:
    """
    Check if a break-glass token is valid for this user/patient combination.

    Returns (is_valid, reason_string).
    Called inside the access engine when normal RBAC denies access.
    """
    try:
        result = (
            supabase.table("break_glass_events")
            .select("*")
            .eq("id", token)
            .eq("user_id", user_id)
            .eq("patient_id", patient_id)
            .eq("is_active", True)
            .execute()
        )
        if not result.data:
            return False, "break-glass token not found or not active"

        row = result.data[0]
        expires_at = datetime.fromisoformat(row["expires_at"])

        if datetime.utcnow() > expires_at:
            return False, f"break-glass token expired at {expires_at.isoformat()}"

        return True, f"break-glass active until {expires_at.isoformat()}"

    except Exception as e:
        logger.error(f"Break-glass token validation error: {e}")
        return False, "break-glass validation failed"
