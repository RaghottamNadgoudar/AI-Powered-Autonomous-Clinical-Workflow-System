"""
HR API routes — staff management endpoints.
All write operations require Board role.
"""

from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel, Field
from typing import Optional

from app.api.routes.auth import get_current_user
from app.models.user import TokenPayload
from app.core.orchestrator.dispatcher import dispatch
from app.core.auth.rbac import HospitalRole

router = APIRouter()


class HRConversationRequest(BaseModel):
    """Multi-turn HR onboarding conversation message."""
    message: str = Field(..., min_length=1)
    session_id: Optional[str] = Field(default=None)


class StaffActionRequest(BaseModel):
    action: str  # list_staff | deactivate_staff
    context: dict = {}


@router.post("/hr/conversation")
async def hr_conversation(
    request: HRConversationRequest,
    current_user: TokenPayload = Depends(get_current_user),
):
    """
    Drive the HR onboarding conversation.
    Board-only: creates new staff with persona constraints.
    """
    if current_user.role != HospitalRole.BOARD:
        raise HTTPException(status_code=403, detail="Only the Hospital Board can onboard staff.")

    task = {
        "action": "add_staff",
        "user_role": current_user.role.value,
        "user_id": current_user.sub,
        "context": {
            "session_id": request.session_id,
            "message": request.message,
        },
    }
    result = dispatch("hr", task)
    if not result:
        raise HTTPException(status_code=503, detail="HR Agent unavailable.")
    return result


@router.get("/hr/staff")
async def list_staff(current_user: TokenPayload = Depends(get_current_user)):
    """List all staff. Board and CMO only."""
    if current_user.role not in (HospitalRole.BOARD, HospitalRole.CMO):
        raise HTTPException(status_code=403, detail="Insufficient permissions.")
    result = dispatch("hr", {"action": "list_staff", "user_role": current_user.role.value, "context": {}})
    return result


@router.post("/hr/staff/deactivate")
async def deactivate_staff(
    body: dict,
    current_user: TokenPayload = Depends(get_current_user),
):
    """Deactivate a staff member. Board only."""
    if current_user.role != HospitalRole.BOARD:
        raise HTTPException(status_code=403, detail="Only the Board can deactivate staff.")
    result = dispatch("hr", {
        "action": "deactivate_staff",
        "user_role": current_user.role.value,
        "context": body,
    })
    return result
