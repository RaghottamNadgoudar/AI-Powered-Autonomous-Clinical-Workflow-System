"""
User data models for JWT-based authentication.
These store user identity, role, and department in the token payload,
enabling zero-trust validation at every layer without DB lookups.
"""

from pydantic import BaseModel, Field, EmailStr
from typing import Optional
from datetime import datetime
from app.core.auth.rbac import HospitalRole, Department


class UserBase(BaseModel):
    """Fields common to all user representations."""
    email: str
    full_name: str
    role: HospitalRole
    department: Department = Department.GENERAL
    employee_id: Optional[str] = None


class UserCreate(UserBase):
    """Data needed to register a new user."""
    password: str = Field(min_length=8)


class UserLogin(BaseModel):
    """Login credentials."""
    email: str
    password: str


class UserInDB(UserBase):
    """Internal user record stored in the database."""
    id: str
    hashed_password: str
    is_active: bool = True
    created_at: Optional[datetime] = None


class UserPublic(UserBase):
    """Public user info returned by the API (no password)."""
    id: str
    is_active: bool


class TokenPayload(BaseModel):
    """
    JWT token payload — embedded in every auth token.
    Contains enough context for zero-trust validation at each service
    without needing a DB lookup on every request.
    """
    sub: str              # User ID
    email: str
    role: HospitalRole
    department: Department
    full_name: str
    restrictions: list[str] = []   # Departments/actions this user cannot access
    exp: Optional[int] = None      # Expiry Unix timestamp


class AuthResponse(BaseModel):
    """Response from login — contains the JWT access token."""
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserPublic
