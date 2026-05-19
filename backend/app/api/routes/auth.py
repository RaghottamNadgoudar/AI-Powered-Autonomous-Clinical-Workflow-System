"""
Authentication and authorization API endpoints.
Implements login, token validation, and user info retrieval.
Zero-trust: every endpoint re-validates the JWT, no session state.
"""

from fastapi import APIRouter, HTTPException, Depends, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from typing import Optional
from datetime import timedelta

import jwt

import re

from app.core.auth.jwt_handler import (
    verify_password, hash_password, create_access_token, decode_token,
    get_user_by_email, get_user_by_id,
)
from app.models.user import UserLogin, AuthResponse, UserPublic, TokenPayload, ChangePasswordRequest
from app.config import settings
from app.services.audit_logger import audit_logger
from app.models.audit import AuditLogCreate, EventType

router = APIRouter()
# auto_error=False → we raise a clear 401 (not 403) when the header is missing,
# so the frontend knows to redirect to login rather than show "Access Denied".
security = HTTPBearer(auto_error=False)


async def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security),
) -> TokenPayload:
    """
    Dependency that validates the JWT on every protected endpoint.
    Extracts user identity + role for RBAC checks downstream.
    Zero-trust: no cached sessions — every request is validated.

    Returns 401 (not 403) so the frontend knows to redirect to the login page
    rather than displaying an unhelpful "Access Denied" screen.
    """
    if not credentials or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated. Please log in to continue.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        token = credentials.credentials
        payload = decode_token(token)
        return payload
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired. Please log in again.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    except jwt.InvalidTokenError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token. Please log in again.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    except ValueError as e:
        # Catches Department/Role enum parse errors for users with custom departments
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Token contains an invalid role or department. Please log in again. ({e})",
            headers={"WWW-Authenticate": "Bearer"},
        )


@router.post("/auth/login", response_model=AuthResponse)
async def login(credentials: UserLogin):
    """
    Authenticate a user and return a JWT access token.

    The token contains role + department so downstream services can
    enforce RBAC without hitting the database on every request.
    """
    # Look up user
    user = get_user_by_email(credentials.email)
    if not user or not verify_password(credentials.password, user.hashed_password):
        # Log failed attempt before returning error
        await audit_logger.log(AuditLogCreate(
            event_type=EventType.AUTH_EVENT,
            action="Login failed — invalid credentials",
            actor_id=credentials.email,
            details={"email": credentials.email, "reason": "bad_credentials"},
        ))
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is deactivated. Contact HR.",
        )

    # Create the JWT token
    expires = timedelta(minutes=settings.jwt_expiry_minutes)
    token = create_access_token(
        user_id=user.id,
        email=user.email,
        role=user.role,
        department=user.department,
        full_name=user.full_name,
        expires_delta=expires,
    )

    # Log successful login to audit trail
    await audit_logger.log(AuditLogCreate(
        event_type=EventType.AUTH_EVENT,
        action="User logged in successfully",
        actor_id=user.id,
        actor_role=user.role.value,
        department=user.department.value,
        details={"email": user.email},
    ))

    return AuthResponse(
        access_token=token,
        expires_in=settings.jwt_expiry_minutes * 60,
        user=UserPublic(
            id=user.id,
            email=user.email,
            full_name=user.full_name,
            role=user.role,
            department=user.department,
            is_active=user.is_active,
            must_change_password=user.must_change_password,
        ),
    )


@router.get("/auth/me", response_model=UserPublic)
async def get_me(current_user: TokenPayload = Depends(get_current_user)):
    """Return the currently authenticated user's profile."""
    user = get_user_by_id(current_user.sub)
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")

    return UserPublic(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        department=user.department,
        is_active=user.is_active,
        must_change_password=user.must_change_password,
    )


# Strong password rules (same rules enforced on the frontend too)
_PW_RULES = [
    (r".{8,}",       "At least 8 characters"),
    (r"[A-Z]",       "At least one uppercase letter"),
    (r"[a-z]",       "At least one lowercase letter"),
    (r"[0-9]",       "At least one digit"),
    (r"[!@#$%^&*]",  "At least one special character (!@#$%^&*)"),
]


def _validate_strong_password(password: str) -> list[str]:
    """Return a list of unmet password rule messages."""
    return [msg for pattern, msg in _PW_RULES if not re.search(pattern, password)]


@router.post("/auth/change-password")
async def change_password(
    body: ChangePasswordRequest,
    current_user: TokenPayload = Depends(get_current_user),
):
    """
    Change the authenticated user's password.
    - Verifies the current password.
    - Enforces strong password rules on the new password.
    - Hashes with bcrypt and writes to Supabase.
    - Clears the must_change_password flag.
    - Logs the event to the audit trail.
    """
    from app.services.supabase_client import get_supabase_admin

    # Fetch fresh user record (not from JWT to get current hashed_password)
    user = get_user_by_id(current_user.sub)
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")

    # 1. Verify current password
    if not verify_password(body.current_password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Current password is incorrect.",
        )

    # 2. New password must differ from current
    if body.current_password == body.new_password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="New password must be different from your current password.",
        )

    # 3. Enforce strong password rules
    failed_rules = _validate_strong_password(body.new_password)
    if failed_rules:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "message": "Password does not meet strength requirements.",
                "unmet_rules": failed_rules,
            },
        )

    # 4. Hash and persist
    new_hash = hash_password(body.new_password)
    try:
        sb = get_supabase_admin()
        sb.table("users").update({
            "hashed_password": new_hash,
            "must_change_password": False,
        }).eq("id", current_user.sub).execute()
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to update password: {str(e)}",
        )

    # 5. Audit log
    await audit_logger.log(AuditLogCreate(
        event_type=EventType.AUTH_EVENT,
        action="Password changed successfully",
        actor_id=current_user.sub,
        actor_role=current_user.role.value,
        department=current_user.department.value,
        details={"email": current_user.email},
    ))

    return {"message": "Password changed successfully."}


@router.get("/auth/verify")
async def verify_token(current_user: TokenPayload = Depends(get_current_user)):
    """
    Verify that the current token is valid.
    Used by other services in the zero-trust model to validate tokens.
    """
    return {
        "valid": True,
        "user_id": current_user.sub,
        "role": current_user.role,
        "department": current_user.department,
    }
