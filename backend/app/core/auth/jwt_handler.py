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


def _safe_department(value: str) -> Department:
    """
    Convert a department slug string to a Department enum value.
    Falls back to Department.GENERAL for any custom/dynamic department
    slug not yet in the enum (e.g. 'clinical', 'cardiology', etc.).
    This prevents ValueError from crashing authentication for users
    whose department was created dynamically after deployment.
    """
    try:
        return Department(value)
    except ValueError:
        logger.debug(
            "Unknown department slug '%s' — falling back to GENERAL. "
            "Add it to the Department enum if it is a permanent department.",
            value,
        )
        return Department.GENERAL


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
        department=_safe_department(payload["department"]),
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
        department=_safe_department(row["department"]),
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
    """
    Pre-populate a warm in-memory cache from Supabase at startup.
    NO hardcoded credentials — all hashes come from the live DB.
    If Supabase is unreachable at startup the cache stays empty;
    get_user_by_email() will try the live DB on every request.
    """
    try:
        from app.services.supabase_client import get_supabase
        sb = get_supabase()
        rows = sb.table("users").select("*").eq("is_active", True).execute().data or []
        for row in rows:
            try:
                user = _row_to_user(row)
                _SEED_STORE[user.email] = user
            except Exception as parse_err:
                logger.debug(f"Skipping user row during seed build: {parse_err}")
        logger.info(f"Seed store populated with {len(_SEED_STORE)} users from Supabase.")
    except Exception as e:
        logger.warning(
            f"Could not pre-populate user cache from Supabase: {e}. "
            "Login will always require a live Supabase connection."
        )


_build_seed_store()
