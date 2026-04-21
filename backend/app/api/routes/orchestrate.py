"""
Orchestrate endpoint — the main clinical workflow entry point.
Requires authentication. Routes through the full two-tier LLM pipeline:
  Gemini Flash-Lite (routing) → DeepSeek-R1 (planning) → Agent

Also handles:
  - HR conversational staff creation (Board only)
  - DB Agent conversational agent spawning (Admin/Board)
  - Personalized greeting on first_session=True
"""

from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime, timezone

from app.core.orchestrator.orchestrator import orchestrator
from app.core.orchestrator.dispatcher import dispatch
from app.api.routes.auth import get_current_user
from app.models.user import TokenPayload
from app.services.audit_logger import audit_logger
from app.models.audit import AuditLogCreate, EventType

router = APIRouter()


class OrchestrateRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=5000)
    force_complex: bool = Field(default=False)
    first_session: bool = Field(
        default=False,
        description="Set true on first load to receive a personalized greeting",
    )
    # For HR / DB Agent conversational flows
    session_id: Optional[str] = Field(
        default=None,
        description="Conversation session ID for multi-turn HR or DB agent flows",
    )


@router.post("/orchestrate")
async def orchestrate_endpoint(
    request: OrchestrateRequest,
    current_user: TokenPayload = Depends(get_current_user),
):
    """
    Process a clinical workflow query through the full agent pipeline.
    Requires a valid JWT. Role and department from token are used for RBAC.

    Special flows:
    - "add staff" / "create agent" queries are routed directly to HR/DB agents
      as multi-turn conversations (session_id tracks state).
    - first_session=True returns a personalized greeting alongside the response.
    """
    try:
        query_lower = request.query.lower().strip()

        # ── Active conversation session passthrough ───────────────────────────
        # If a session_id is provided, check if it's an active HR or DB session
        # and route directly without keyword matching
        if request.session_id:
            from app.agents.hr_agent import _HR_SESSIONS
            from app.agents.db_agent import _DB_SESSIONS
            if request.session_id in _HR_SESSIONS:
                task = {
                    "action": "add_staff",
                    "user_role": current_user.role.value,
                    "user_id": current_user.sub,
                    "context": {
                        "session_id": request.session_id,
                        "message": request.query,
                    },
                }
                result = dispatch("hr", task)
                return _wrap(result, current_user, request)
            if request.session_id in _DB_SESSIONS:
                task = {
                    "action": "create agent",
                    "user_role": current_user.role.value,
                    "user_id": current_user.sub,
                    "context": {
                        "session_id": request.session_id,
                        "message": request.query,
                    },
                }
                result = dispatch("db", task)
                return _wrap(result, current_user, request)

        # ── Direct HR conversation routing ────────────────────────────────────
        hr_triggers = (
            "add staff", "create staff", "onboard", "hire staff", "new employee",
            "create doctor", "add doctor", "create nurse", "add nurse",
            "create a doctor", "add a doctor", "new doctor", "new staff",
            "register staff", "register doctor", "create user",
        )
        if any(t in query_lower for t in hr_triggers):
            task = {
                "action": "add_staff",
                "user_role": current_user.role.value,
                "user_id": current_user.sub,
                "context": {
                    "session_id": request.session_id,
                    "message": request.query,
                },
            }
            result = dispatch("hr", task)
            return _wrap(result, current_user, request)

        # ── Direct DB Agent conversation routing ──────────────────────────────
        db_triggers = ("create agent", "new agent", "spawn agent", "create db agent")
        if any(t in query_lower for t in db_triggers):
            task = {
                "action": "create agent",
                "user_role": current_user.role.value,
                "user_id": current_user.sub,
                "context": {
                    "session_id": request.session_id,
                    "message": request.query,
                },
            }
            result = dispatch("db", task)
            return _wrap(result, current_user, request)

        # ── Standard orchestrator path ────────────────────────────────────────
        result = await orchestrator.process(
            query=request.query,
            user=current_user,
            force_complex=request.force_complex,
            first_session=request.first_session,
        )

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

        return _wrap(result, current_user, request)

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


def _wrap(result: dict, user: TokenPayload, request: OrchestrateRequest) -> dict:
    """Attach metadata to every orchestrator response."""
    return {
        **result,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "requested_by": {
            "user_id": user.sub,
            "role": user.role.value,
            "department": user.department.value,
            "full_name": user.full_name,
        },
    }
