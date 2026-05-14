# Hospital RBAC — Full Upgrade Plan for Coding Agent

> **File this replaces / extends:** `backend/app/core/auth/rbac.py`
> **Scope:** This document tells you exactly what to build, in what order, with what data structures, what function signatures, and what database schema changes are required. Follow it top to bottom.

---

## Table of Contents

1. [What the current system does](#1-what-the-current-system-does)
2. [What is wrong with it](#2-what-is-wrong-with-it)
3. [Target architecture overview](#3-target-architecture-overview)
4. [Priority 1 — Multi-role user support](#4-priority-1--multi-role-user-support)
5. [Priority 2 — AccessContext dataclass](#5-priority-2--accesscontext-dataclass)
6. [Priority 3 — Patient ownership enforcement](#6-priority-3--patient-ownership-enforcement)
7. [Priority 4 — Break-glass emergency access](#7-priority-4--break-glass-emergency-access)
8. [Priority 5 — VIP / restricted patient flag](#8-priority-5--vip--restricted-patient-flag)
9. [Priority 6 — HIPAA audit logging](#9-priority-6--hipaa-audit-logging)
10. [Priority 7 — Temporal / shift-based access](#10-priority-7--temporal--shift-based-access)
11. [Database schema changes](#11-database-schema-changes)
12. [Revised rbac.py — full rewrite](#12-revised-rbacpy--full-rewrite)
13. [New file: access_context.py](#13-new-file-access_contextpy)
14. [New file: access_engine.py](#14-new-file-access_enginepy)
15. [New file: audit_logger.py](#15-new-file-audit_loggerpy)
16. [New file: break_glass.py](#16-new-file-break_glasspy)
17. [Integration checklist](#17-integration-checklist)

---

## 1. What the current system does

`backend/app/core/auth/rbac.py` is the foundational dictionary for RBAC. It defines:

- `HospitalRole` enum — all staff roles from `BOARD` (level 100) down to `BILLING_READONLY` (level 10)
- `Department` enum — standard hospital wings (ICU, ER, Surgery, etc.) plus a dynamic DB loader
- `ROLE_LEVELS` dict — numeric privilege scores per role for ordinal comparison
- `ROLE_PERMISSIONS` dict — maps each role to a `set` of `"action:resource"` permission strings
- Three helper functions:
  - `has_permission(role, permission)` — checks if a role's permission set contains the requested string
  - `can_access_department(role, user_dept, target_dept)` — enforces horizontal isolation; Board/CMO bypass
  - `get_role_level(role)` — returns the numeric level for a role

### How these are used (current flow)

```
User sends request
    → Orchestrator extracts user.role and user.department
    → Calls has_permission(user.role, "write:medication_order")
    → Calls can_access_department(user.role, user.dept, patient.dept)
    → If both pass → execute query
    → If either fails → return 403
```

This is a clean, correct starting point. But it is missing several layers that real hospital systems (Epic, Cerner, HL7 SMART on FHIR) require.

---

## 2. What is wrong with it

Here is every gap, ordered by severity:

### Gap 1 — Single role per user (CRITICAL)
**Problem:** The current system assumes `user.role: HospitalRole` — one role. Real staff hold multiple roles. A senior nurse may also handle billing. A department head is also a doctor. Forcing one role per user means you either over-privilege or under-privilege.

**Impact:** Access denials for legitimate staff, or you assign `CMO`-level roles to get around it.

### Gap 2 — `read:own_patients` is never enforced (CRITICAL)
**Problem:** The Doctor role has the permission string `read:own_patients`, but nothing in the codebase checks *which* patients are "own". The string exists in the set — `has_permission()` returns `True` — but there is no database lookup verifying the doctor is actually assigned to that patient.

**Impact:** Any doctor can read any patient record in their department. This violates HIPAA minimum necessary standard.

### Gap 3 — No ABAC layer (HIGH)
**Problem:** Access control only checks `role` and `department`. It does not check:
- Is the user on shift right now?
- Is this patient flagged as restricted (VIP, abuse victim, celebrity)?
- Is it outside business hours and this is a non-emergency action?
- Is the user's account currently suspended?

**Impact:** A doctor on leave can still log in and read records. A nurse off-shift can read any patient in their department.

### Gap 4 — No break-glass mechanism (HIGH)
**Problem:** In real hospitals, an ER doctor must be able to access any patient record in a life-threatening emergency, even if they are not assigned. This override must be: logged immediately, time-limited (typically 4 hours), require a stated reason, and trigger an alert to the CMO.

**Impact:** In an emergency, staff are blocked by the system or (worse) the system is bypassed entirely with no audit trail.

### Gap 5 — No audit log (HIGH / HIPAA REQUIRED)
**Problem:** `has_permission()` returns a `bool` silently. Nothing is written when access is granted or denied. HIPAA requires a complete access audit trail: who accessed what, when, and why.

**Impact:** HIPAA violation. No forensics after a breach. No way to detect suspicious access patterns.

### Gap 6 — No VIP / restricted patient flag (MEDIUM)
**Problem:** High-profile patients (executives, abuse victims, celebrities) require an extra access layer. Even a CMO should not be able to casually browse their records without being in an explicit allow-list.

**Impact:** Privacy violations for sensitive patients.

### Gap 7 — No temporal / shift-based access (MEDIUM)
**Problem:** Permissions do not expire. A doctor on a 3-month sabbatical still has full access. Night nurses can access patients from the day shift they were never assigned to.

**Impact:** Stale access accumulates over time. This is the most common real-world breach vector in healthcare.

### Gap 8 — Department cache has no invalidation (LOW)
**Problem:** `get_active_departments()` queries Supabase on every call with no caching. Under load, this becomes a bottleneck. More importantly, there is no TTL-based invalidation if a department is deactivated mid-session.

**Impact:** Performance degradation and stale department data after admin changes.

---

## 3. Target architecture overview

Build three layers plus a cross-cutting audit system:

```
┌─────────────────────────────────────────────────────┐
│  LAYER 1 — Identity & Context                        │
│  AccessContext(user_id, roles[], dept, shift,        │
│               patient_id, action, timestamp, ip)     │
└──────────────────────┬──────────────────────────────┘
                       │
┌──────────────────────▼──────────────────────────────┐
│  LAYER 2 — Decision Engine (access_engine.py)        │
│  Step 1: RBAC check  → has_permission(roles, action) │
│  Step 2: Dept scope  → horizontal isolation          │
│                         + patient ownership          │
│  Step 3: ABAC check  → shift active? restricted?    │
│                         time window? suspended?      │
│  Step 4: Break-glass → if denied, is override valid? │
│  Output: AccessDecision(allowed, reason, log_ref)    │
└──────────────────────┬──────────────────────────────┘
                       │
┌──────────────────────▼──────────────────────────────┐
│  LAYER 3 — Enforcement                               │
│  ALLOW → return data                                 │
│  DENY  → return 403 with reason                      │
│  BREAK_GLASS → grant 4h token, alert CMO             │
│  ESCALATE → freeze account, alert Security           │
└──────────────────────┬──────────────────────────────┘
                       │
┌──────────────────────▼──────────────────────────────┐
│  CROSS-CUTTING — Audit Logger (audit_logger.py)      │
│  Every decision → insert row (append-only table)     │
│  Columns: user_id, action, resource, patient_id,     │
│           decision, reason, timestamp, ip, roles     │
└─────────────────────────────────────────────────────┘
```

**Files to create:**
```
backend/app/core/auth/
├── rbac.py              ← rewrite (multi-role support)
├── access_context.py    ← NEW: AccessContext dataclass
├── access_engine.py     ← NEW: 4-step decision engine
├── audit_logger.py      ← NEW: HIPAA audit log writer
└── break_glass.py       ← NEW: emergency override handler
```

---

## 4. Priority 1 — Multi-role user support

### Change in `rbac.py`

**Before:**
```python
def has_permission(role: HospitalRole, permission: str) -> bool:
    return permission in ROLE_PERMISSIONS.get(role, set())
```

**After:**
```python
def has_permission_multi(roles: list[HospitalRole], permission: str) -> bool:
    """
    Union all permission sets across all active roles.
    A user with [NURSE, BILLING_STAFF] gets the union of both sets.
    """
    effective_permissions: set[str] = set()
    for role in roles:
        effective_permissions |= ROLE_PERMISSIONS.get(role, set())
    return permission in effective_permissions


def get_effective_permissions(roles: list[HospitalRole]) -> set[str]:
    """Return the full union of all permissions for a list of roles."""
    result: set[str] = set()
    for role in roles:
        result |= ROLE_PERMISSIONS.get(role, set())
    return result


def get_max_role_level(roles: list[HospitalRole]) -> int:
    """Return the highest privilege level across all roles."""
    return max((ROLE_LEVELS.get(r, 0) for r in roles), default=0)
```

### Change in user context (wherever you build the user object)

**Before:**
```python
class UserContext:
    user_id: str
    role: HospitalRole          # ← single role
    department: str
```

**After:**
```python
class UserContext:
    user_id: str
    roles: list[HospitalRole]   # ← list of roles
    primary_role: HospitalRole  # ← for display / logging only
    department: str
    shift_id: str | None
    valid_until: datetime | None
```

### Database change required

Add a `user_roles` junction table (see Section 11).

---

## 5. Priority 2 — AccessContext dataclass

Create a new file: `backend/app/core/auth/access_context.py`

This dataclass is the single object passed to every access check. It captures everything the decision engine needs.

```python
# backend/app/core/auth/access_context.py

from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional
from app.core.auth.rbac import HospitalRole


@dataclass
class AccessContext:
    """
    Everything the access decision engine needs to make a decision.
    Build this once per request at the API boundary and pass it through.

    HOW TO BUILD IT:
        ctx = AccessContext.from_request(request, db)

    WHERE TO BUILD IT:
        In your FastAPI dependency: get_current_user_context()
        Inject it into every route that touches patient data.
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
    def from_request(cls, user_id: str, roles: list[HospitalRole], department: str, **kwargs) -> "AccessContext":
        return cls(user_id=user_id, roles=roles, department=department, **kwargs)
```

**Usage in a FastAPI route:**
```python
@router.get("/patients/{patient_id}/records")
async def get_patient_records(
    patient_id: str,
    ctx: AccessContext = Depends(get_access_context),   # inject from dependency
    engine: AccessEngine = Depends(get_access_engine),
):
    ctx.action = "read:own_patients"
    ctx.patient_id = patient_id
    ctx.resource_type = "patient"

    decision = await engine.decide(ctx)
    if not decision.allowed:
        raise HTTPException(403, detail=decision.reason)

    return await fetch_patient_records(patient_id)
```

---

## 6. Priority 3 — Patient ownership enforcement

### The problem

`ROLE_PERMISSIONS[HospitalRole.DOCTOR]` contains `"read:own_patients"`. When `has_permission()` is called with this permission, it returns `True` for any doctor — regardless of which patients they are actually assigned to.

The string `read:own_patients` means "this role is *allowed* to read their own patients" — but the system never checks *which* patients are theirs.

### The fix

In `access_engine.py` (see Section 14), add an ownership check step:

```python
async def _check_patient_ownership(self, ctx: AccessContext) -> tuple[bool, str]:
    """
    Called when action requires patient-level ownership (read:own_patients,
    write:clinical_notes, write:medication_order, write:discharge_plan).

    Checks the patient_provider_assignments table to verify the requesting
    user is assigned to this patient.

    Returns (is_owner, reason_string).
    """
    if ctx.patient_id is None:
        return True, "no patient context required"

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

    # High-privilege roles bypass ownership (CMO, BOARD, DEPT_HEAD)
    max_level = get_max_role_level(ctx.roles)
    if max_level >= 70:  # DEPT_HEAD and above
        return True, "high-privilege bypass"

    # Query the assignment table
    assigned_patients = await self._get_assigned_patients(ctx.user_id, ctx.shift_id)
    if ctx.patient_id in assigned_patients:
        return True, "patient is assigned to user"

    return False, f"patient {ctx.patient_id} is not assigned to user {ctx.user_id}"


async def _get_assigned_patients(self, user_id: str, shift_id: str | None) -> set[str]:
    """
    Query patient_provider_assignments for this user's current assignments.
    Optionally filter by shift if shift_id is provided.

    CACHING: cache this per (user_id, shift_id) with a 60-second TTL.
    """
    try:
        query = (
            self.supabase
            .table("patient_provider_assignments")
            .select("patient_id")
            .eq("provider_id", user_id)
            .eq("is_active", True)
        )
        if shift_id:
            query = query.eq("shift_id", shift_id)

        result = query.execute()
        return {row["patient_id"] for row in (result.data or [])}
    except Exception as e:
        logger.error(f"Failed to fetch patient assignments for {user_id}: {e}")
        return set()  # Fail closed — deny if we can't verify
```

### Database table required

```sql
CREATE TABLE patient_provider_assignments (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    patient_id      UUID NOT NULL REFERENCES patients(id),
    provider_id     UUID NOT NULL REFERENCES users(id),
    shift_id        UUID REFERENCES shifts(id),
    assigned_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    assigned_by     UUID NOT NULL REFERENCES users(id),
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    unassigned_at   TIMESTAMPTZ
);

CREATE INDEX idx_ppa_provider ON patient_provider_assignments(provider_id, is_active);
CREATE INDEX idx_ppa_patient  ON patient_provider_assignments(patient_id, is_active);
```

---

## 7. Priority 4 — Break-glass emergency access

### What it is

Break-glass is an emergency override that lets any clinical staff access any patient record when the normal RBAC check would deny them. It is named after the physical "break glass to pull fire alarm" boxes.

**Rules:**
- Any user can invoke it (but it is always logged)
- Requires a free-text reason (mandatory)
- Access expires automatically after 4 hours
- Triggers an immediate alert to the CMO and the head of the patient's department
- Every subsequent access under break-glass is double-logged with the override token

### Create `backend/app/core/auth/break_glass.py`

```python
# backend/app/core/auth/break_glass.py

import uuid
import logging
from datetime import datetime, timedelta
from dataclasses import dataclass
from typing import Optional

logger = logging.getLogger(__name__)

BREAK_GLASS_TTL_HOURS = 4


@dataclass
class BreakGlassGrant:
    token: str
    user_id: str
    patient_id: str
    reason: str
    granted_at: datetime
    expires_at: datetime
    alerted_cmo: bool


async def request_break_glass(
    user_id: str,
    patient_id: str,
    reason: str,
    supabase,
    notifier,          # your existing notification service
) -> BreakGlassGrant:
    """
    Grant emergency access to a patient record.

    ALWAYS call this instead of bypassing RBAC directly.
    This function:
      1. Writes a break_glass_events row immediately
      2. Sends a real-time alert to the CMO and dept head
      3. Returns a time-limited grant token
      4. The token must be included in subsequent AccessContext calls

    Args:
        user_id:    UUID of the user requesting override
        patient_id: UUID of the patient they need to access
        reason:     Free-text clinical reason (mandatory, min 10 chars)
        supabase:   Supabase client instance
        notifier:   Your notification/alerting service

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

    # Alert CMO and department head (non-blocking)
    alerted = False
    try:
        await notifier.alert_break_glass(
            user_id=user_id,
            patient_id=patient_id,
            reason=reason,
            expires_at=expires_at,
        )
        alerted = True
    except Exception as e:
        # Log but do not block — alerting failure should not prevent emergency care
        logger.error(f"Break-glass alert failed (access still granted): {e}")

    return BreakGlassGrant(
        token=token,
        user_id=user_id,
        patient_id=patient_id,
        reason=reason,
        granted_at=now,
        expires_at=expires_at,
        alerted_cmo=alerted,
    )


async def validate_break_glass_token(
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
```

### Database table required

```sql
CREATE TABLE break_glass_events (
    id              UUID PRIMARY KEY,             -- This IS the token
    user_id         UUID NOT NULL REFERENCES users(id),
    patient_id      UUID NOT NULL REFERENCES patients(id),
    reason          TEXT NOT NULL,
    granted_at      TIMESTAMPTZ NOT NULL,
    expires_at      TIMESTAMPTZ NOT NULL,
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    revoked_at      TIMESTAMPTZ,
    revoked_by      UUID REFERENCES users(id)
);

-- RLS: insert allowed for authenticated users, update only for admins
-- No DELETE ever
CREATE INDEX idx_bge_user_patient ON break_glass_events(user_id, patient_id, is_active);
```

---

## 8. Priority 5 — VIP / restricted patient flag

### What it is

Some patients require extra access controls regardless of role:
- Celebrities / public figures
- Domestic abuse victims (address/identity protection)
- Hospital executives (conflict of interest protection)
- Minors with specific consent restrictions

Even a CMO browsing restricted patient records without being on their care team is a HIPAA violation.

### Implementation

Add a `restricted` boolean to the `patients` table. When `restricted = true`, the ownership check becomes strict: the requesting user must be in the `patient_restricted_access` table, which is an explicit allow-list managed only by the Privacy Officer role.

**In `access_engine.py`, add this check before the ownership check:**

```python
async def _check_restricted_patient(self, ctx: AccessContext) -> tuple[bool, str]:
    """
    For restricted patients, ONLY users in the explicit allow-list can access.
    This overrides role level — even CMO is blocked unless explicitly listed.

    Returns (can_access, reason).
    """
    if ctx.patient_id is None:
        return True, "no patient context"

    try:
        result = (
            self.supabase.table("patients")
            .select("restricted")
            .eq("id", ctx.patient_id)
            .single()
            .execute()
        )
        if not result.data or not result.data.get("restricted", False):
            return True, "patient is not restricted"
    except Exception:
        return True, "could not verify restricted status, allowing"  # fail open for availability

    # Patient IS restricted — check explicit allow-list
    try:
        allow_result = (
            self.supabase.table("patient_restricted_access")
            .select("id")
            .eq("patient_id", ctx.patient_id)
            .eq("user_id", ctx.user_id)
            .eq("is_active", True)
            .execute()
        )
        if allow_result.data:
            return True, "user is in restricted access allow-list"
    except Exception as e:
        logger.error(f"Restricted patient allow-list check failed: {e}")
        return False, "could not verify restricted access allow-list"

    return False, f"patient {ctx.patient_id} is restricted — user not in allow-list"
```

### Database tables required

```sql
-- Add column to existing patients table
ALTER TABLE patients ADD COLUMN restricted BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE patients ADD COLUMN restricted_reason TEXT;  -- e.g. "VIP", "abuse-victim", "staff"

-- New allow-list table
CREATE TABLE patient_restricted_access (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    patient_id  UUID NOT NULL REFERENCES patients(id),
    user_id     UUID NOT NULL REFERENCES users(id),
    granted_by  UUID NOT NULL REFERENCES users(id),   -- Must be Privacy Officer role
    granted_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at  TIMESTAMPTZ,                           -- Optional time-limited access
    is_active   BOOLEAN NOT NULL DEFAULT TRUE
);

-- Only Privacy Officer role can insert here (enforce via RLS)
```

---

## 9. Priority 6 — HIPAA audit logging

### What HIPAA requires

45 CFR § 164.312(b) requires covered entities to implement hardware, software, and procedural mechanisms to record and examine activity in systems that contain ePHI. Every access — granted or denied — must be logged.

Your audit log must be:
- **Append-only** (no UPDATE or DELETE ever, enforced at DB level via RLS)
- **Tamper-evident** (Supabase RLS: deny UPDATE/DELETE for all roles including service role)
- **Queryable by user, patient, timerange, and decision**
- **Retained for minimum 6 years** (HIPAA standard)

### Create `backend/app/core/auth/audit_logger.py`

```python
# backend/app/core/auth/audit_logger.py

import uuid
import logging
from datetime import datetime
from dataclasses import dataclass, asdict
from typing import Optional
from app.core.auth.access_context import AccessContext

logger = logging.getLogger(__name__)


@dataclass
class AuditLogRow:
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


class AuditLogger:
    """
    Writes an audit row for every access decision.

    IMPORTANT: This must be called for EVERY decision — both ALLOW and DENY.
    Never skip logging for performance reasons. Use async fire-and-forget if
    you need to avoid blocking, but never drop the log.

    Usage:
        audit = AuditLogger(supabase)
        await audit.log(ctx, decision="ALLOW", reason="RBAC passed")
    """

    def __init__(self, supabase):
        self.supabase = supabase

    async def log(
        self,
        ctx: AccessContext,
        decision: str,
        reason: str,
        break_glass_token: Optional[str] = None,
    ) -> str:
        """
        Write one audit row. Returns the audit log row ID.

        Args:
            ctx:               The AccessContext for this request
            decision:          One of: ALLOW, DENY, BREAK_GLASS, ESCALATE
            reason:            Human-readable reason for the decision
            break_glass_token: The break-glass token if override was used

        Returns:
            The UUID of the written audit row (for correlation)
        """
        row_id = str(uuid.uuid4())
        row = AuditLogRow(
            id=row_id,
            user_id=ctx.user_id,
            roles=[r.value for r in ctx.roles],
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
```

### Database table required

```sql
CREATE TABLE access_audit_log (
    id                  UUID PRIMARY KEY,
    user_id             UUID NOT NULL,                    -- No FK — log survives user deletion
    roles               TEXT[] NOT NULL,
    department          TEXT NOT NULL,
    action              TEXT NOT NULL,
    resource_type       TEXT NOT NULL,
    patient_id          UUID,                             -- No FK — log survives patient deletion
    target_department   TEXT,
    decision            TEXT NOT NULL,                    -- ALLOW | DENY | BREAK_GLASS | ESCALATE
    reason              TEXT NOT NULL,
    break_glass_token   UUID,
    ip_address          TEXT NOT NULL DEFAULT '',
    request_id          TEXT NOT NULL DEFAULT '',
    timestamp           TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- HIPAA compliance: absolutely no updates or deletes, ever
-- Apply this via Supabase RLS:
ALTER TABLE access_audit_log ENABLE ROW LEVEL SECURITY;

CREATE POLICY audit_insert_only ON access_audit_log
    FOR INSERT TO authenticated WITH CHECK (true);

-- No SELECT policy for normal users — only compliance/security role can query
-- No UPDATE policy — ever
-- No DELETE policy — ever

CREATE INDEX idx_aal_user      ON access_audit_log(user_id, timestamp);
CREATE INDEX idx_aal_patient   ON access_audit_log(patient_id, timestamp);
CREATE INDEX idx_aal_decision  ON access_audit_log(decision, timestamp);
CREATE INDEX idx_aal_timestamp ON access_audit_log(timestamp);
```

---

## 10. Priority 7 — Temporal / shift-based access

### Why this matters

The most common real-world healthcare breach is **stale access** — staff who change roles, go on leave, or change departments but still have their old permissions. Real systems enforce:

1. **Account expiry:** `valid_until` on the user record
2. **Shift-gating:** A night nurse can only access patients on their active shift
3. **Role expiry:** A temporary DEPT_HEAD appointment expires on a date

### Changes to the decision engine

```python
def _check_temporal_validity(self, ctx: AccessContext) -> tuple[bool, str]:
    """
    Check if the user's account and roles are currently valid.
    Called as the first check in the decision engine — before any permission check.
    """
    now = datetime.utcnow()

    # Check account expiry
    if ctx.valid_until and now > ctx.valid_until:
        return False, f"user account expired at {ctx.valid_until.isoformat()}"

    # Check shift requirement for shift-gated roles
    shift_gated_roles = {HospitalRole.NURSE, HospitalRole.RECEPTIONIST}
    user_roles_set = set(ctx.roles)
    shift_gated_permissions = {
        "read:assigned_patients", "write:vitals", "write:care_notes"
    }

    if (
        user_roles_set & shift_gated_roles
        and ctx.action in shift_gated_permissions
        and ctx.shift_id is None
    ):
        return False, "action requires an active shift — user is not currently on shift"

    return True, "temporal check passed"
```

### Database change required

```sql
-- Add to users table
ALTER TABLE users ADD COLUMN valid_until TIMESTAMPTZ;     -- NULL = no expiry
ALTER TABLE users ADD COLUMN is_suspended BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE users ADD COLUMN suspended_reason TEXT;

-- Shifts table
CREATE TABLE shifts (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id     UUID NOT NULL REFERENCES users(id),
    department  TEXT NOT NULL,
    starts_at   TIMESTAMPTZ NOT NULL,
    ends_at     TIMESTAMPTZ NOT NULL,
    is_active   BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE INDEX idx_shifts_user_active ON shifts(user_id, is_active, ends_at);
```

---

## 11. Database schema changes

### Summary of all new/modified tables

```sql
-- 1. Multi-role support
CREATE TABLE user_roles (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id     UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role        TEXT NOT NULL,              -- HospitalRole enum value
    granted_by  UUID REFERENCES users(id),
    granted_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at  TIMESTAMPTZ,               -- NULL = permanent
    is_active   BOOLEAN NOT NULL DEFAULT TRUE,
    UNIQUE(user_id, role)
);

-- 2. Patient ownership
CREATE TABLE patient_provider_assignments (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    patient_id      UUID NOT NULL REFERENCES patients(id),
    provider_id     UUID NOT NULL REFERENCES users(id),
    shift_id        UUID REFERENCES shifts(id),
    assigned_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    assigned_by     UUID NOT NULL REFERENCES users(id),
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    unassigned_at   TIMESTAMPTZ
);

-- 3. Break-glass
CREATE TABLE break_glass_events (
    id              UUID PRIMARY KEY,
    user_id         UUID NOT NULL REFERENCES users(id),
    patient_id      UUID NOT NULL REFERENCES patients(id),
    reason          TEXT NOT NULL,
    granted_at      TIMESTAMPTZ NOT NULL,
    expires_at      TIMESTAMPTZ NOT NULL,
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    revoked_at      TIMESTAMPTZ,
    revoked_by      UUID REFERENCES users(id)
);

-- 4. Restricted patient access
ALTER TABLE patients ADD COLUMN restricted BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE patients ADD COLUMN restricted_reason TEXT;

CREATE TABLE patient_restricted_access (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    patient_id  UUID NOT NULL REFERENCES patients(id),
    user_id     UUID NOT NULL REFERENCES users(id),
    granted_by  UUID NOT NULL REFERENCES users(id),
    granted_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at  TIMESTAMPTZ,
    is_active   BOOLEAN NOT NULL DEFAULT TRUE
);

-- 5. Audit log (append-only)
CREATE TABLE access_audit_log (
    id                  UUID PRIMARY KEY,
    user_id             UUID NOT NULL,
    roles               TEXT[] NOT NULL,
    department          TEXT NOT NULL,
    action              TEXT NOT NULL,
    resource_type       TEXT NOT NULL,
    patient_id          UUID,
    target_department   TEXT,
    decision            TEXT NOT NULL,
    reason              TEXT NOT NULL,
    break_glass_token   UUID,
    ip_address          TEXT NOT NULL DEFAULT '',
    request_id          TEXT NOT NULL DEFAULT '',
    timestamp           TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 6. Temporal access
ALTER TABLE users ADD COLUMN valid_until TIMESTAMPTZ;
ALTER TABLE users ADD COLUMN is_suspended BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE users ADD COLUMN suspended_reason TEXT;

CREATE TABLE shifts (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id     UUID NOT NULL REFERENCES users(id),
    department  TEXT NOT NULL,
    starts_at   TIMESTAMPTZ NOT NULL,
    ends_at     TIMESTAMPTZ NOT NULL,
    is_active   BOOLEAN NOT NULL DEFAULT TRUE
);
```

---

## 12. Revised `rbac.py` — full rewrite

```python
# backend/app/core/auth/rbac.py
"""
RBAC (Role-Based Access Control) definitions for the hospital hierarchy.

CHANGES FROM V1:
- has_permission() now takes list[HospitalRole] (multi-role support)
- Added get_effective_permissions() for permission union
- Added get_max_role_level() for ordinal comparisons
- All original enums and dicts retained (no breaking changes to callers
  that pass a single role — wrap in a list)
"""

from enum import Enum
import logging

logger = logging.getLogger(__name__)


class HospitalRole(str, Enum):
    BOARD            = "board"
    CMO              = "cmo"
    DEPT_HEAD        = "dept_head"
    DOCTOR           = "doctor"
    NURSE            = "nurse"
    ADMIN            = "admin"
    RECEPTIONIST     = "receptionist"
    BILLING_STAFF    = "billing_staff"
    BILLING_ADMIN    = "billing_admin"
    BILLING_READONLY = "billing_readonly"


class Department(str, Enum):
    ICU         = "icu"
    ER          = "er"
    SURGERY     = "surgery"
    PHARMACY    = "pharmacy"
    RADIOLOGY   = "radiology"
    LAB         = "lab"
    HR          = "hr"
    FINANCE     = "finance"
    ADMIN       = "admin"
    GENERAL     = "general"
    CONFIG      = "config"
    BILLING     = "billing"


ROLE_LEVELS: dict[HospitalRole, int] = {
    HospitalRole.BOARD:            100,
    HospitalRole.CMO:              90,
    HospitalRole.DEPT_HEAD:        70,
    HospitalRole.DOCTOR:           50,
    HospitalRole.BILLING_ADMIN:    35,
    HospitalRole.NURSE:            30,
    HospitalRole.BILLING_STAFF:    25,
    HospitalRole.ADMIN:            20,
    HospitalRole.RECEPTIONIST:     15,
    HospitalRole.BILLING_READONLY: 10,
}

ROLE_PERMISSIONS: dict[HospitalRole, set] = {
    HospitalRole.BOARD: {
        "read:aggregate_metrics", "read:kpi_dashboard",
        "read:all_departments", "write:staff_management", "write:onboarding",
    },
    HospitalRole.CMO: {
        "read:aggregate_metrics", "read:kpi_dashboard", "read:all_departments",
        "read:patient_summary", "write:escalation_override", "read:audit_logs",
        "trigger:resource_allocation", "write:staff_management",
    },
    HospitalRole.DEPT_HEAD: {
        "read:department_data", "read:department_kpi", "read:patient_summary",
        "write:department_schedule", "write:escalation", "read:staff_roster",
    },
    HospitalRole.DOCTOR: {
        "read:department_data", "read:own_patients", "write:clinical_notes",
        "write:medication_order", "write:discharge_plan",
        "read:lab_results", "read:radiology_reports",
    },
    HospitalRole.NURSE: {
        "read:department_data", "read:assigned_patients",
        "read:vitals", "write:vitals",
        "read:medication_orders", "write:care_notes",
    },
    HospitalRole.ADMIN: {
        "read:department_data", "read:schedules", "write:schedules",
        "read:billing", "write:billing", "read:staff_roster",
    },
    HospitalRole.RECEPTIONIST: {
        "read:department_data", "write:encounter_create", "read:encounters",
        "write:admission_create", "read:patient_directory",
        "read:billing", "write:billing_charges",
        "read:assigned_patients", "read:vitals",
    },
    HospitalRole.BILLING_STAFF: {
        "read:department_data", "read:billing", "write:billing",
        "write:billing_charges", "read:encounters", "read:patient_directory",
        "write:claim_submit", "write:prior_auth", "read:billing_reports",
    },
    HospitalRole.BILLING_ADMIN: {
        "read:department_data", "read:billing", "write:billing",
        "write:billing_charges", "read:encounters", "read:patient_directory",
        "write:claim_submit", "write:prior_auth", "write:payment_post",
        "write:denial_management", "read:billing_reports", "write:write_off",
    },
    HospitalRole.BILLING_READONLY: {
        "read:department_data", "read:billing", "read:encounters",
        "read:patient_directory", "read:billing_reports",
    },
}

# --- NEW: Multi-role aware functions ---

def has_permission(roles: list[HospitalRole] | HospitalRole, permission: str) -> bool:
    """
    Check if any of the user's roles grants the requested permission.
    Accepts both a single role (backwards compat) and a list.
    """
    if isinstance(roles, HospitalRole):
        roles = [roles]
    return permission in get_effective_permissions(roles)


def get_effective_permissions(roles: list[HospitalRole]) -> set[str]:
    """Union of all permission sets across all active roles."""
    result: set[str] = set()
    for role in roles:
        result |= ROLE_PERMISSIONS.get(role, set())
    return result


def get_max_role_level(roles: list[HospitalRole] | HospitalRole) -> int:
    """Highest privilege level across all roles."""
    if isinstance(roles, HospitalRole):
        roles = [roles]
    return max((ROLE_LEVELS.get(r, 0) for r in roles), default=0)


def can_access_department(
    roles: list[HospitalRole] | HospitalRole,
    user_department: str,
    target_department: str,
) -> bool:
    """
    Horizontal isolation check.
    Board and CMO bypass — they can see all departments.
    Everyone else must match their own department.
    """
    if isinstance(roles, HospitalRole):
        roles = [roles]
    high_privilege = {HospitalRole.BOARD, HospitalRole.CMO}
    if any(r in high_privilege for r in roles):
        return True
    return user_department == target_department


def get_role_level(role: HospitalRole) -> int:
    return ROLE_LEVELS.get(role, 0)


# --- Department helpers (unchanged) ---

def get_active_departments() -> list[dict]:
    try:
        from app.services.supabase_client import get_supabase
        sb = get_supabase()
        res = sb.table("departments").select("slug, display_name, agent_type").eq("is_active", True).execute()
        if res.data:
            return res.data
    except Exception as e:
        logger.debug(f"Dynamic dept load failed, using enum fallback: {e}")
    return [
        {"slug": d.value, "display_name": d.value.upper(), "agent_type": "builtin"}
        for d in Department
    ]


def is_valid_department(slug: str) -> bool:
    if slug in {d.value for d in Department}:
        return True
    try:
        from app.services.supabase_client import get_supabase
        sb = get_supabase()
        res = sb.table("departments").select("slug").eq("slug", slug).eq("is_active", True).execute()
        return bool(res.data)
    except Exception:
        return False
```

---

## 13. New file: `access_context.py`

```python
# backend/app/core/auth/access_context.py

from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional
from app.core.auth.rbac import HospitalRole


@dataclass
class AccessContext:
    """
    Single object capturing everything needed for one access decision.
    Build once per request at the API boundary.
    """
    user_id: str
    roles: list[HospitalRole]
    department: str

    action: str = ""
    resource_type: str = ""
    patient_id: Optional[str] = None
    target_department: Optional[str] = None

    shift_id: Optional[str] = None
    valid_until: Optional[datetime] = None

    timestamp: datetime = field(default_factory=datetime.utcnow)
    ip_address: str = ""
    request_id: str = ""

    break_glass_reason: Optional[str] = None
    break_glass_token: Optional[str] = None
```

---

## 14. New file: `access_engine.py`

```python
# backend/app/core/auth/access_engine.py
"""
4-step access decision engine.
Returns an AccessDecision for every request.
All decisions are passed to AuditLogger.
"""

import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Optional

from app.core.auth.rbac import (
    HospitalRole, has_permission, can_access_department,
    get_max_role_level,
)
from app.core.auth.access_context import AccessContext
from app.core.auth.audit_logger import AuditLogger
from app.core.auth.break_glass import validate_break_glass_token

logger = logging.getLogger(__name__)


@dataclass
class AccessDecision:
    allowed: bool
    decision: str          # ALLOW | DENY | BREAK_GLASS | ESCALATE
    reason: str
    audit_log_id: Optional[str] = None


class AccessEngine:
    def __init__(self, supabase, audit_logger: AuditLogger):
        self.supabase = supabase
        self.audit = audit_logger

    async def decide(self, ctx: AccessContext) -> AccessDecision:
        """
        Run all 4 checks in order. Short-circuit on first failure.
        Always writes an audit log row before returning.
        """

        # Step 0: Temporal validity
        valid, reason = self._check_temporal_validity(ctx)
        if not valid:
            return await self._deny(ctx, reason)

        # Step 1: RBAC — does any role permit this action?
        if not has_permission(ctx.roles, ctx.action):
            return await self._deny(ctx, f"no role grants permission '{ctx.action}'")

        # Step 2: Department scope
        if ctx.target_department:
            if not can_access_department(ctx.roles, ctx.department, ctx.target_department):
                return await self._deny(ctx, f"horizontal isolation: user dept '{ctx.department}' cannot access '{ctx.target_department}'")

        # Step 3: Restricted patient check
        can_access, reason = await self._check_restricted_patient(ctx)
        if not can_access:
            return await self._deny(ctx, reason)

        # Step 4: Patient ownership
        is_owner, reason = await self._check_patient_ownership(ctx)
        if not is_owner:
            # Check for break-glass override before denying
            if ctx.break_glass_token:
                bg_valid, bg_reason = await validate_break_glass_token(
                    ctx.break_glass_token, ctx.user_id, ctx.patient_id, self.supabase
                )
                if bg_valid:
                    return await self._allow(ctx, f"break-glass override: {bg_reason}", break_glass=True)
            return await self._deny(ctx, reason)

        return await self._allow(ctx, "all checks passed")

    def _check_temporal_validity(self, ctx: AccessContext) -> tuple[bool, str]:
        now = datetime.utcnow()
        if ctx.valid_until and now > ctx.valid_until:
            return False, f"account expired at {ctx.valid_until.isoformat()}"
        shift_gated = {HospitalRole.NURSE, HospitalRole.RECEPTIONIST}
        shift_gated_actions = {"read:assigned_patients", "write:vitals", "write:care_notes"}
        if set(ctx.roles) & shift_gated and ctx.action in shift_gated_actions and not ctx.shift_id:
            return False, "action requires an active shift"
        return True, "temporal check passed"

    async def _check_restricted_patient(self, ctx: AccessContext) -> tuple[bool, str]:
        if not ctx.patient_id:
            return True, "no patient context"
        try:
            r = self.supabase.table("patients").select("restricted").eq("id", ctx.patient_id).single().execute()
            if not r.data or not r.data.get("restricted"):
                return True, "not restricted"
        except Exception:
            return True, "restriction check unavailable"
        try:
            a = (self.supabase.table("patient_restricted_access")
                 .select("id").eq("patient_id", ctx.patient_id)
                 .eq("user_id", ctx.user_id).eq("is_active", True).execute())
            if a.data:
                return True, "in restricted allow-list"
        except Exception:
            return False, "restricted allow-list check failed"
        return False, "patient is restricted and user is not in allow-list"

    async def _check_patient_ownership(self, ctx: AccessContext) -> tuple[bool, str]:
        if not ctx.patient_id:
            return True, "no patient context"
        ownership_actions = {
            "read:own_patients", "write:clinical_notes",
            "write:medication_order", "write:discharge_plan",
            "read:lab_results", "read:radiology_reports",
        }
        if ctx.action not in ownership_actions:
            return True, "ownership not required"
        if get_max_role_level(ctx.roles) >= 70:
            return True, "high-privilege bypass"
        assigned = await self._get_assigned_patients(ctx.user_id, ctx.shift_id)
        if ctx.patient_id in assigned:
            return True, "patient assigned to user"
        return False, f"patient {ctx.patient_id} not assigned to user {ctx.user_id}"

    async def _get_assigned_patients(self, user_id: str, shift_id: Optional[str]) -> set[str]:
        try:
            q = (self.supabase.table("patient_provider_assignments")
                 .select("patient_id").eq("provider_id", user_id).eq("is_active", True))
            if shift_id:
                q = q.eq("shift_id", shift_id)
            r = q.execute()
            return {row["patient_id"] for row in (r.data or [])}
        except Exception as e:
            logger.error(f"Assignment fetch failed: {e}")
            return set()

    async def _allow(self, ctx: AccessContext, reason: str, break_glass: bool = False) -> AccessDecision:
        decision = "BREAK_GLASS" if break_glass else "ALLOW"
        log_id = await self.audit.log(ctx, decision, reason,
                                      break_glass_token=ctx.break_glass_token if break_glass else None)
        return AccessDecision(allowed=True, decision=decision, reason=reason, audit_log_id=log_id)

    async def _deny(self, ctx: AccessContext, reason: str) -> AccessDecision:
        log_id = await self.audit.log(ctx, "DENY", reason)
        return AccessDecision(allowed=False, decision="DENY", reason=reason, audit_log_id=log_id)
```

---

## 15. New file: `audit_logger.py`

See full implementation in [Section 9](#9-priority-6--hipaa-audit-logging) above.

---

## 16. New file: `break_glass.py`

See full implementation in [Section 7](#7-priority-4--break-glass-emergency-access) above.

---

## 17. Integration checklist

Work through these in order. Each item is a discrete PR.

### PR 1 — Multi-role support
- [ ] Rewrite `rbac.py` with `has_permission(list[HospitalRole], ...)` signature
- [ ] Create `user_roles` table and backfill from existing `users.role` column
- [ ] Update `get_current_user` FastAPI dependency to load `roles: list[HospitalRole]` from `user_roles`
- [ ] Update all callers of `has_permission()` to pass a list (or use backwards-compat single-role form)

### PR 2 — AccessContext + Engine
- [ ] Create `access_context.py`
- [ ] Create `access_engine.py` (stub the DB calls initially — return `True` everywhere)
- [ ] Wire `AccessEngine` into FastAPI as a dependency
- [ ] Replace all direct `has_permission()` calls in routes with `engine.decide(ctx)`

### PR 3 — Audit logging
- [ ] Create `access_audit_log` table with RLS (insert-only)
- [ ] Create `audit_logger.py`
- [ ] Inject `AuditLogger` into `AccessEngine`
- [ ] Verify every `decide()` call writes a row — test with a query against the audit table

### PR 4 — Patient ownership
- [ ] Create `patient_provider_assignments` table
- [ ] Implement `_check_patient_ownership()` and `_get_assigned_patients()` in engine
- [ ] Write tests: assigned doctor can access, unassigned doctor cannot

### PR 5 — Break-glass
- [ ] Create `break_glass_events` table
- [ ] Create `break_glass.py`
- [ ] Add break-glass invocation endpoint: `POST /emergency/break-glass`
- [ ] Wire `validate_break_glass_token()` into `decide()` ownership check
- [ ] Write tests: denied → request break-glass → access granted → audit row shows BREAK_GLASS

### PR 6 — Restricted patients
- [ ] Add `restricted` column to `patients`
- [ ] Create `patient_restricted_access` table
- [ ] Add Privacy Officer role to `HospitalRole` enum
- [ ] Implement `_check_restricted_patient()` in engine

### PR 7 — Temporal access
- [ ] Add `valid_until`, `is_suspended` to `users`
- [ ] Create `shifts` table
- [ ] Implement `_check_temporal_validity()` in engine
- [ ] Add shift lookup to `get_current_user` dependency

---

*This document is the authoritative spec for the RBAC upgrade. Every section maps directly to a file, a table, or a function. Build in PR order — each PR is independently deployable and testable.*
