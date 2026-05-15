"""
AccessContext — single object capturing everything needed for one access decision.

Build once per request at the API boundary and pass through the decision engine.

HOW TO BUILD IT:
    ctx = AccessContext(user_id=..., roles=[...], department=...)

WHERE TO BUILD IT:
    In your FastAPI dependency: get_current_user_context()
    Inject it into every route that touches patient data.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

from app.core.auth.rbac import HospitalRole


@dataclass
class AccessContext:
    """
    Everything the access decision engine needs to make a decision.
    Build this once per request at the API boundary and pass it through.
    """

    # --- Who is acting ---
    user_id: str                          # UUID of the acting user
    roles: list[HospitalRole]             # All active roles (see user_roles table)
    department: str                       # User's primary department slug
    shift_id: Optional[str] = None       # Current active shift UUID (None if not on shift)
    valid_until: Optional[datetime] = None  # Account expiry / suspension timestamp

    # --- What they are doing ---
    action: str = ""                      # Permission string e.g. "write:medication_order"
    resource_type: str = ""              # "patient", "schedule", "billing_claim", etc.

    # --- What they are accessing ---
    patient_id: Optional[str] = None     # UUID of target patient (if applicable)
    target_department: Optional[str] = None  # Department of the resource being accessed

    # --- Environment ---
    timestamp: datetime = field(default_factory=datetime.utcnow)
    ip_address: str = ""
    request_id: str = ""                 # Trace ID for correlating audit logs

    # --- Break-glass ---
    break_glass_reason: Optional[str] = None  # If set, attempt emergency override
    break_glass_token: Optional[str] = None   # Pre-issued token from break_glass table

    @classmethod
    def from_request(
        cls,
        user_id: str,
        roles: list[HospitalRole],
        department: str,
        **kwargs,
    ) -> "AccessContext":
        """Factory method to build from a request's extracted user context."""
        return cls(user_id=user_id, roles=roles, department=department, **kwargs)
