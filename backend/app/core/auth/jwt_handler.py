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
    """
    Seed store mirrors actual Supabase users so offline fallback works.
    Hashed passwords are the real bcrypt hashes from the DB — no plaintext stored.
    """
    # Real users from Supabase (hashes copied directly — no password change needed)
    real_users = [
        # (id, email, full_name, role, dept, employee_id, hashed_password)
        ("dec3ae85-8491-4b52-8656-cf6e68b1066e", "board@hospital.com",            "Hospital Board Director", HospitalRole.BOARD,     Department.GENERAL, "EMP-BOARD-001", "$2b$12$5ZhioWHo09O1G7WIBk8zaem8KRqeQvWlvwB7DLlIpSAV2nzEEepRO"),
        ("00000000-0000-0000-0000-000000000002", "rishabrajeshn.ai24@rvce.edu.in", "rajath",                  HospitalRole.CMO,       Department.ICU,     "EMP-ADFF37",    "$2b$12$s4/R7.sP5glPaK7y9W7eXudPlDbVYczsrA6k4Y87ToSc6S3/wAiKG"),
        ("00000000-0000-0000-0000-000000000003", "rishab090506@gmail.com",         "Raina",                   HospitalRole.DEPT_HEAD, Department.ICU,     "EMP-126C14",    "$2b$12$imWoH4zF1F554TQZP1fvAuEldVK6i19YY2NYT6CqyNd.Y2SXxHtky"),
        ("57efe464-068e-4ef8-b40c-4f9f1cb11751", "rohith@hospital.com",            "Rohith",                  HospitalRole.DOCTOR,    Department.ICU,     "EMP-98D29F",    "$2b$12$03m1srGjRcxqyxm0THeEhOMsxYecMBMkk0ZL3Zd8ECbUhNdA/7Yv."),
        ("caa45034-181e-4d61-91ec-37be84d67860", "rahul@hospital.com",             "rahul",                   HospitalRole.DOCTOR,    Department.ICU,     "EMP-285EB6",    "$2b$12$7B4c92wWlM1KoXjDYHOBaeZ.5URWyKZJx7r728rXVqvW6xBIG3LkG"),
        ("00000000-0000-0000-0000-000000000006", "devdutt@aiims.bengaluru.com",    "Devdutt",                 HospitalRole.DOCTOR,    Department.ER,      "EMP-C3AEC9",    "$2b$12$Y.MtqdTk9eYP2q7k0uTcleq/dSs1Psp6umiWtkRSgMey7zxZdkW5i"),
        ("00000000-0000-0000-0000-000000000007", "ramesh@aiims.bengaluru.com",     "Ramesh",                  HospitalRole.DOCTOR,    Department.ER,      "EMP-9E874F",    "$2b$12$KznW5ltNOtl087.W6WV66uwLkCYAW7B4Tx4Z5sP2sidTrDTAXqSla"),
        ("00000000-0000-0000-0000-000000000008", "rohans.cs24@rvce.edu.in",        "Rio",                     HospitalRole.NURSE,     Department.ER,      "EMP-D97991",    "$2b$12$EXu755zTaRgYWGEQKBocc.WRwdQsx8fbxFEZfOyPgiX9GIj/dsnyi"),
        ("00000000-0000-0000-0000-000000000009", "jenny@hospital.com",             "Jenny",                   HospitalRole.NURSE,     Department.ICU,     "EMP-22F930",    "$2b$12$8Jf0pLCYkhbuYj2hVPW.wuQarXgtT/Qx7JnwxZv5g8czBsTdsvPbO"),
        ("00000000-0000-0000-0000-000000000010", "rohanshreedhar19@gmail.com",     "Rohan",                   HospitalRole.NURSE,     Department.ER,      "EMP-32D698",    "$2b$12$h3q8s5Ca42zKnXPfoAYP9ONgp36WyTz037oTZdRJ2kjJM9/rCcx9S"),
        ("00000000-0000-0000-0000-000000000011", "jisha@aiims.bengaluru.com",      "Jisha",                   HospitalRole.RECEPTIONIST, Department.ADMIN, "EMP-943577",  "$2b$12$4wXhZjO4jbGrDA9.RRMnl.DJ7Vw2G4hfFAfZxQeyM.PUUVmeZpJVm"),
    ]
    for uid, email, name, role, dept, emp_id, hashed_pw in real_users:
        _SEED_STORE[email] = UserInDB(
            id=uid,
            email=email,
            full_name=name,
            role=role,
            department=dept,
            hashed_password=hashed_pw,
            employee_id=emp_id,
        )


_build_seed_store()

