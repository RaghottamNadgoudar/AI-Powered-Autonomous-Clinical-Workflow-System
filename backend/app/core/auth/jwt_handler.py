"""
JWT handler for creating and validating auth tokens.
The token payload carries role + department so every microservice
can validate access without hitting the database (zero-trust principle).

Phase 3: Replaced in-memory _USER_STORE with Supabase PostgreSQL users table.
         Replaced SHA-256 with bcrypt for password hashing.
"""

import uuid
import logging
from datetime import datetime, timedelta, timezone
from typing import Optional

import bcrypt
import jwt

from app.config import settings
from app.core.auth.rbac import HospitalRole, Department
from app.models.user import TokenPayload, UserInDB

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Password hashing — bcrypt (replaces POC SHA-256)
# ---------------------------------------------------------------------------

def hash_password(password: str) -> str:
    """Hash a password using bcrypt."""
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plain password against its bcrypt hash."""
    try:
        return bcrypt.checkpw(plain_password.encode(), hashed_password.encode())
    except Exception:
        return False


# ---------------------------------------------------------------------------
# JWT creation / decoding
# ---------------------------------------------------------------------------

def create_access_token(
    user_id: str,
    email: str,
    role: HospitalRole,
    department: Department,
    full_name: str,
    expires_delta: Optional[timedelta] = None,
    restrictions: Optional[list[str]] = None,
    custom_role_id: Optional[str] = None,
    role_type: str = "standard",
) -> str:
    """
    Create a signed JWT access token with user identity and RBAC context.
    Optionally embeds persona restrictions for downstream agents.
    Includes custom role information for RBAC system.
    """
    if expires_delta is None:
        expires_delta = timedelta(minutes=settings.jwt_expiry_minutes)

    expire = datetime.now(timezone.utc) + expires_delta

    payload = {
        "sub":          user_id,
        "email":        email,
        "role":         role.value,
        "department":   department.value,
        "full_name":    full_name,
        "restrictions": restrictions or [],
        "custom_role_id": custom_role_id,
        "role_type":    role_type,
        "exp":          expire,
        "iat":          datetime.now(timezone.utc),
        "jti":          str(uuid.uuid4()),
    }

    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def decode_token(token: str) -> TokenPayload:
    """
    Decode and validate a JWT token.
    Raises jwt.InvalidTokenError if the token is invalid or expired.
    """
    payload = jwt.decode(
        token,
        settings.jwt_secret_key,
        algorithms=[settings.jwt_algorithm],
    )

    return TokenPayload(
        sub=payload["sub"],
        email=payload["email"],
        role=HospitalRole(payload["role"]),
        department=Department(payload["department"]),
        full_name=payload["full_name"],
        restrictions=payload.get("restrictions", []),
        custom_role_id=payload.get("custom_role_id"),
        role_type=payload.get("role_type", "standard"),
        exp=payload.get("exp"),
    )


# ---------------------------------------------------------------------------
# Supabase-backed user store
# ---------------------------------------------------------------------------

def _row_to_user(row: dict) -> UserInDB:
    """Convert a Supabase users row to a UserInDB model."""
    return UserInDB(
        id=row["id"],
        email=row["email"],
        full_name=row["full_name"],
        role=HospitalRole(row["role"]),
        department=Department(row["department"]),
        hashed_password=row["hashed_password"],
        employee_id=row.get("employee_id"),
        is_active=row.get("is_active", True),
        must_change_password=row.get("must_change_password", False),
        created_at=row.get("created_at"),
        custom_role_id=row.get("custom_role_id"),
        role_type=row.get("role_type", "standard"),
    )


def get_user_by_email(email: str) -> Optional[UserInDB]:
    """Fetch user by email from Supabase, fall back to in-memory seed."""
    try:
        from app.services.supabase_client import get_supabase
        sb = get_supabase()
        res = sb.table("users").select("*").eq("email", email).single().execute()
        if res.data:
            return _row_to_user(res.data)
    except Exception as e:
        logger.warning(f"Supabase lookup failed, using seed store: {e}")
        return _SEED_STORE.get(email)
    return None


def get_user_by_id(user_id: str) -> Optional[UserInDB]:
    """Fetch user by ID from Supabase."""
    try:
        from app.services.supabase_client import get_supabase
        sb = get_supabase()
        res = sb.table("users").select("*").eq("id", user_id).single().execute()
        if res.data:
            return _row_to_user(res.data)
    except Exception as e:
        logger.warning(f"Supabase lookup failed: {e}")
        for u in _SEED_STORE.values():
            if u.id == user_id:
                return u
    return None


def create_user_in_db(user_data: dict) -> UserInDB:
    """
    Insert a new user into Supabase users table.
    Called by the HR Agent after Board approval.
    """
    from app.services.supabase_client import get_supabase
    sb = get_supabase()
    res = sb.table("users").insert(user_data).execute()
    if not res.data:
        raise RuntimeError("Failed to create user in Supabase")
    return _row_to_user(res.data[0])


def set_persona_constraints(user_id: str, constraints: dict, created_by: str) -> dict:
    """
    Upsert persona constraints for a user.
    Called by HR Agent after collecting restriction info from Board.
    """
    from app.services.supabase_client import get_supabase
    sb = get_supabase()
    payload = {
        "user_id": user_id,
        "allowed_departments": constraints.get("allowed_departments", []),
        "restricted_departments": constraints.get("restricted_departments", []),
        "allowed_actions": constraints.get("allowed_actions", []),
        "restricted_actions": constraints.get("restricted_actions", []),
        "custom_instructions": constraints.get("custom_instructions", ""),
        "created_by": created_by,
    }
    
    # Check if constraint already exists
    try:
        existing = sb.table("persona_constraints").select("id").eq("user_id", user_id).execute()
        if existing.data:
            # Update existing
            res = sb.table("persona_constraints").update(payload).eq("user_id", user_id).execute()
        else:
            # Insert new
            res = sb.table("persona_constraints").insert(payload).execute()
        return res.data[0] if res.data else {}
    except Exception as e:
        logger.error(f"Failed to set persona constraints: {e}")
        raise


def get_persona_constraints(user_id: str) -> Optional[dict]:
    """Fetch persona constraints for a user."""
    try:
        from app.services.supabase_client import get_supabase
        sb = get_supabase()
        res = (
            sb.table("persona_constraints")
            .select("*")
            .eq("user_id", user_id)
            .single()
            .execute()
        )
        return res.data
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Fallback seed store (used if Supabase is unreachable during dev)
# ---------------------------------------------------------------------------

_SEED_STORE: dict[str, UserInDB] = {}


def _build_seed_store():
    """Build a minimal in-memory fallback with hashed passwords matching demo credentials."""
    demo = [
        ("board@hospital.com",    "Board Director",       HospitalRole.BOARD,     Department.GENERAL, "EMP-001", "Board@1234"),
        ("cmo@hospital.com",      "Dr. Sarah CMO",        HospitalRole.CMO,       Department.GENERAL, "EMP-002", "CMO@1234"),
        ("icu.head@hospital.com", "Dr. James ICU Head",   HospitalRole.DEPT_HEAD, Department.ICU,     "EMP-003", "ICUHead@1234"),
        ("doctor@hospital.com",   "Dr. Priya Sharma",     HospitalRole.DOCTOR,    Department.ICU,     "EMP-004", "Doctor@1234"),
        ("nurse@hospital.com",    "Nurse Anita Roy",      HospitalRole.NURSE,     Department.ICU,     "EMP-005", "Nurse@1234"),
        ("admin@hospital.com",    "Admin Staff",          HospitalRole.ADMIN,     Department.ADMIN,   "EMP-006", "Admin@1234"),
    ]
    for i, (email, name, role, dept, emp_id, password) in enumerate(demo, 1):
        uid = f"00000000-0000-0000-0000-{i:012d}"
        _SEED_STORE[email] = UserInDB(
            id=uid,
            email=email,
            full_name=name,
            role=role,
            department=dept,
            hashed_password=hash_password(password),
            employee_id=emp_id,
        )


_build_seed_store()
