"""
Emergency Override API Endpoints

REST API for managing emergency access overrides.
Only accessible to CMO, Department Heads, and Board.
"""

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from typing import Optional, List

from app.models.user import TokenPayload
from app.api.middleware.auth import get_current_user
from app.core.access_control.emergency import get_emergency_manager

router = APIRouter(prefix="/api/emergency-overrides", tags=["emergency-overrides"])


# Request/Response Models
class GrantOverrideRequest(BaseModel):
    """Request to grant emergency override"""
    granted_to_user_id: str = Field(..., description="UUID of user to grant access to")
    department: str = Field(..., description="Department to grant access to")
    justification: str = Field(..., min_length=10, description="Justification for override (min 10 chars)")
    duration_hours: int = Field(24, ge=1, le=48, description="Duration in hours (1-48)")


class RevokeOverrideRequest(BaseModel):
    """Request to revoke emergency override"""
    reason: Optional[str] = Field(None, description="Optional reason for revocation")


class CompleteReviewRequest(BaseModel):
    """Request to complete post-incident review"""
    review_notes: str = Field(..., min_length=10, description="Review notes/findings (min 10 chars)")


class OverrideResponse(BaseModel):
    """Emergency override response"""
    id: str
    granted_to_user_id: str
    department: str
    expires_at: str
    duration_hours: int
    justification: str
    granted_by: str


class RevocationResponse(BaseModel):
    """Override revocation response"""
    id: str
    revoked_at: str
    revoked_by: str
    reason: Optional[str]


class ReviewResponse(BaseModel):
    """Review completion response"""
    id: str
    reviewed_at: str
    reviewed_by: str
    review_notes: str


# Endpoints
@router.post("/", response_model=OverrideResponse, status_code=status.HTTP_201_CREATED)
async def grant_emergency_override(
    request: GrantOverrideRequest,
    current_user: TokenPayload = Depends(get_current_user)
):
    """
    Grant an emergency access override.
    
    Requires CMO or Department Head role.
    All overrides require justification and expire after specified duration.
    """
    try:
        manager = get_emergency_manager()
        result = manager.grant_override(
            granted_to_user_id=request.granted_to_user_id,
            granted_by_user=current_user,
            department=request.department,
            justification=request.justification,
            duration_hours=request.duration_hours
        )
        return result
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to grant override: {str(e)}"
        )


@router.delete("/{override_id}", response_model=RevocationResponse)
async def revoke_emergency_override(
    override_id: str,
    request: RevokeOverrideRequest,
    current_user: TokenPayload = Depends(get_current_user)
):
    """
    Revoke an active emergency override.
    
    Requires CMO or Department Head role.
    """
    try:
        manager = get_emergency_manager()
        result = manager.revoke_override(
            override_id=override_id,
            revoked_by_user=current_user,
            reason=request.reason
        )
        return result
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to revoke override: {str(e)}"
        )


@router.get("/", response_model=List[dict])
async def list_active_overrides(
    department: Optional[str] = None,
    current_user: TokenPayload = Depends(get_current_user)
):
    """
    List all active emergency overrides.
    
    Requires Board, CMO, or Department Head role.
    Optional department filter.
    """
    try:
        manager = get_emergency_manager()
        result = manager.list_active_overrides(
            requesting_user=current_user,
            department=department
        )
        return result
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to list overrides: {str(e)}"
        )


@router.get("/pending-review", response_model=List[dict])
async def list_pending_review(
    current_user: TokenPayload = Depends(get_current_user)
):
    """
    List all overrides requiring post-incident review.
    
    Requires Board, CMO, or Department Head role.
    Returns expired or revoked overrides that haven't been reviewed.
    """
    try:
        manager = get_emergency_manager()
        result = manager.list_pending_review(requesting_user=current_user)
        return result
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to list pending reviews: {str(e)}"
        )


@router.post("/{override_id}/review", response_model=ReviewResponse)
async def complete_review(
    override_id: str,
    request: CompleteReviewRequest,
    current_user: TokenPayload = Depends(get_current_user)
):
    """
    Complete post-incident review for an override.
    
    Requires Board, CMO, or Department Head role.
    Review notes are required and must be at least 10 characters.
    """
    try:
        manager = get_emergency_manager()
        result = manager.complete_review(
            override_id=override_id,
            reviewed_by_user=current_user,
            review_notes=request.review_notes
        )
        return result
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to complete review: {str(e)}"
        )


@router.get("/history/{user_id}", response_model=List[dict])
async def get_override_history(
    user_id: str,
    current_user: TokenPayload = Depends(get_current_user)
):
    """
    Get emergency override history for a user.
    
    Requires Board, CMO, or Department Head role.
    Returns all overrides (active, expired, revoked) for the specified user.
    """
    try:
        manager = get_emergency_manager()
        result = manager.get_override_history(
            user_id=user_id,
            requesting_user=current_user
        )
        return result
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to get override history: {str(e)}"
        )
