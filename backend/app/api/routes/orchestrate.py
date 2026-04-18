"""
Orchestrate endpoint — the main clinical workflow entry point.
Requires authentication. Routes through the full two-tier LLM pipeline:
  Gemini Flash-Lite (routing) → DeepSeek-R1 (planning) → Agent
"""

from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime, timezone

from app.core.orchestrator.orchestrator import orchestrator
from app.api.routes.auth import get_current_user
from app.models.user import TokenPayload
from app.services.audit_logger import audit_logger
from app.models.audit import AuditLogCreate, EventType

router = APIRouter()


class OrchestrateRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=5000)
    force_complex: bool = Field(
        default=False,
        description="Force DeepSeek-R1 reasoning path (skip complexity check)"
    )


@router.post("/orchestrate")
async def orchestrate(
    request: OrchestrateRequest,
    current_user: TokenPayload = Depends(get_current_user),
):
    """
    Process a clinical workflow query through the full agent pipeline.
    Requires a valid JWT. Role and department from token are used for RBAC.
    """
    try:
        result = await orchestrator.process(
            query=request.query,
            user=current_user,
            force_complex=request.force_complex,
        )

        # Audit log the orchestration event
        await audit_logger.log(AuditLogCreate(
            event_type=EventType.AGENT_ACTION,
            action=f"Orchestrator processed query via {result.get('path', 'unknown')} path",
            actor_id=current_user.sub,
            actor_role=current_user.role.value,
            department=current_user.department.value,
            model_used=result.get("model_used"),
            model_tier=result.get("tier"),
            details={
                "query_length": len(request.query),
                "department_dispatched": result.get("department_dispatched"),
                "escalated": result.get("escalated", False),
                "complexity_score": result.get("complexity_score"),
            },
        ))

        return {
            **result,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "requested_by": {
                "user_id": current_user.sub,
                "role": current_user.role.value,
                "department": current_user.department.value,
            },
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
