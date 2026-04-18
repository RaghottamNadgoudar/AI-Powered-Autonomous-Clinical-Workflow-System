"""
JWT handler for creating and validating auth tokens.
The token payload carries role + department so every microservice
can validate access without hitting the database (zero-trust principle).
"""

import hashlib
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

import jwt
from app.config import settings
from app.core.auth.rbac import HospitalRole, Department
from app.models.user import TokenPayload, UserInDB


def hash_password(password: str) -> str:
    """Hash a password using SHA-256 (simple for POC, use bcrypt in production)."""
    return hashlib.sha256(password.encode()).hexdigest()


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plain password against its hash."""
    return hash_password(plain_password) == hashed_password


def create_access_token(
    user_id: str,
    email: str,
    role: HospitalRole,
    department: Department,
    full_name: str,
    expires_delta: Optional[timedelta] = None,
) -> str:
    """
    Create a signed JWT access token with user identity and RBAC context.

    The token contains role + department so downstream services can make
    access-control decisions without a DB call on every request.
    """
    if expires_delta is None:
        expires_delta = timedelta(minutes=settings.jwt_expiry_minutes)

    expire = datetime.now(timezone.utc) + expires_delta

    payload = {
        "sub":        user_id,
        "email":      email,
        "role":       role.value,
        "department": department.value,
        "full_name":  full_name,
        "exp":        expire,
        "iat":        datetime.now(timezone.utc),
        "jti":        str(uuid.uuid4()),   # Unique token ID for revocation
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
        exp=payload.get("exp"),
    )


# ---------------------------------------------------------------------------
# In-memory user store (POC only — replace with Supabase in Phase 2)
# ---------------------------------------------------------------------------
_USER_STORE: dict[str, UserInDB] = {}


def seed_demo_users():
    """
    Seed a set of demo users representing the hospital governance hierarchy.
    Covers all roles from the DAG: Board → CMO → DeptHead → Doctor → Nurse → Admin
    """
    demo_users = [
        UserInDB(
            id="u-board-001",
            email="board@hospital.com",
            full_name="Board Director",
            role=HospitalRole.BOARD,
            department=Department.GENERAL,
            hashed_password=hash_password("Board@1234"),
            employee_id="EMP-001",
        ),
        UserInDB(
            id="u-cmo-001",
            email="cmo@hospital.com",
            full_name="Dr. Sarah CMO",
            role=HospitalRole.CMO,
            department=Department.GENERAL,
            hashed_password=hash_password("CMO@1234"),
            employee_id="EMP-002",
        ),
        UserInDB(
            id="u-icu-head-001",
            email="icu.head@hospital.com",
            full_name="Dr. James ICU Head",
            role=HospitalRole.DEPT_HEAD,
            department=Department.ICU,
            hashed_password=hash_password("ICUHead@1234"),
            employee_id="EMP-003",
        ),
        UserInDB(
            id="u-doctor-001",
            email="doctor@hospital.com",
            full_name="Dr. Priya Sharma",
            role=HospitalRole.DOCTOR,
            department=Department.ICU,
            hashed_password=hash_password("Doctor@1234"),
            employee_id="EMP-004",
        ),
        UserInDB(
            id="u-nurse-001",
            email="nurse@hospital.com",
            full_name="Nurse Anita Roy",
            role=HospitalRole.NURSE,
            department=Department.ICU,
            hashed_password=hash_password("Nurse@1234"),
            employee_id="EMP-005",
        ),
        UserInDB(
            id="u-admin-001",
            email="admin@hospital.com",
            full_name="Admin Staff",
            role=HospitalRole.ADMIN,
            department=Department.ADMIN,
            hashed_password=hash_password("Admin@1234"),
            employee_id="EMP-006",
        ),
    ]
    for user in demo_users:
        _USER_STORE[user.email] = user


def get_user_by_email(email: str) -> Optional[UserInDB]:
    """Fetch user by email from the in-memory store."""
    return _USER_STORE.get(email)


def get_user_by_id(user_id: str) -> Optional[UserInDB]:
    """Fetch user by ID from the in-memory store."""
    for user in _USER_STORE.values():
        if user.id == user_id:
            return user
    return None


# Seed demo users on module import
seed_demo_users()
