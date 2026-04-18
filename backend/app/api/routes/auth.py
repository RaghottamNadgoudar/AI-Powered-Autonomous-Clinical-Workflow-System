"""
Authentication and authorization API endpoints.
Implements login, token validation, and user info retrieval.
Zero-trust: every endpoint re-validates the JWT, no session state.
"""

from fastapi import APIRouter, HTTPException, Depends, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from datetime import timedelta

import jwt

from app.core.auth.jwt_handler import (
    verify_password, create_access_token, decode_token,
    get_user_by_email, get_user_by_id,
)
from app.models.user import UserLogin, AuthResponse, UserPublic, TokenPayload
from app.config import settings
from app.services.audit_logger import audit_logger
from app.models.audit import AuditLogCreate, EventType

router = APIRouter()
security = HTTPBearer()


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
) -> TokenPayload:
    """
    Dependency that validates the JWT on every protected endpoint.
    Extracts user identity + role for RBAC checks downstream.
    Zero-trust: no cached sessions — every request is validated.
    """
    try:
        token = credentials.credentials
        payload = decode_token(token)
        return payload
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token has expired. Please log in again.",
        )
    except jwt.InvalidTokenError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token.",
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
    )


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
