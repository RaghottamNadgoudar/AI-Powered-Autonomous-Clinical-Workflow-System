"""
Orchestrate endpoint — the main clinical workflow entry point.
Requires authentication. Routes through the full two-tier LLM pipeline:
  Gemini Flash-Lite (routing) → DeepSeek-R1 (planning) → Agent

Flow:
  1. User query → Orchestrator
  2. Orchestrator uses DeepSeek-R1 to classify intent and identify department
  3. Orchestrator dispatches to appropriate agent (HR, DB, ICU, Pharmacy, etc.)
  4. Agent may return conversation status → session_id tracked by frontend
  5. Follow-up messages with session_id → routed directly to active agent
"""

import logging
import traceback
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
from app.services.markdown_formatter import get_markdown_formatter

logger = logging.getLogger(__name__)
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
    # For conversation context (follow-up queries)
    conversation_history: Optional[list[dict]] = Field(
        default=None,
        description="Previous messages in conversation for context-aware routing",
    )


@router.post("/orchestrate")
async def orchestrate_endpoint(
    request: OrchestrateRequest,
    current_user: TokenPayload = Depends(get_current_user),
):
    """
    Process a clinical workflow query through the full agent pipeline.
    Requires a valid JWT. Role and department from token are used for RBAC.

    Flow:
    1. If session_id exists → route directly to the active conversation agent
    2. Otherwise → use orchestrator's LLM to classify intent and route to agent
    3. Agent may return a conversation status → frontend tracks session_id
    4. Next message with session_id → goes back to same agent
    """
    try:
        # ── Active conversation session passthrough ───────────────────────────
        # If a session_id is provided, route directly to the active agent
        if request.session_id:
            from app.agents.hr_agent import _HR_SESSIONS
            from app.agents.db_agent import _DB_SESSIONS
            from app.agents.admission_agent import _ADMISSION_SESSIONS
            from app.agents.encounter_agent import _ENCOUNTER_SESSIONS
            from app.agents.billing_agent import _BILLING_SESSIONS
            from app.agents.prescription_agent import _PRESCRIPTION_SESSIONS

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

            if request.session_id in _ADMISSION_SESSIONS:
                task = {
                    "action": "admit",
                    "user_role": current_user.role.value,
                    "user_id": current_user.sub,
                    "user_department": current_user.department.value,
                    "context": {
                        "session_id": request.session_id,
                        "message": request.query,
                    },
                }
                result = dispatch("admission", task)
                return _wrap(result, current_user, request)

            # ── Encounter wizard session ──────────────────────────────────────
            if request.session_id in _ENCOUNTER_SESSIONS:
                task = {
                    "action": "",
                    "user_role": current_user.role.value,
                    "user_id": current_user.sub,
                    "user_department": current_user.department.value,
                    "context": {
                        "session_id": request.session_id,
                        "message": request.query,
                    },
                }
                result = dispatch("encounter", task)
                return _wrap(result, current_user, request)

            # ── Billing wizard session ────────────────────────────────────────
            if request.session_id in _BILLING_SESSIONS:
                task = {
                    "action": "",
                    "user_role": current_user.role.value,
                    "user_id": current_user.sub,
                    "user_department": current_user.department.value,
                    "context": {
                        "session_id": request.session_id,
                        "message": request.query,
                    },
                }
                result = dispatch("billing", task)
                return _wrap(result, current_user, request)

            # ── Prescription wizard session ─────────────────────────────────────
            if request.session_id in _PRESCRIPTION_SESSIONS:
                task = {
                    "action": "",
                    "user_role": current_user.role.value,
                    "user_id": current_user.sub,
                    "user_department": current_user.department.value,
                    "context": {
                        "session_id": request.session_id,
                        "message": request.query,
                    },
                }
                result = dispatch("prescription", task)
                return _wrap(result, current_user, request)

        # ── Standard orchestrator path ────────────────────────────────────────
        # Let the orchestrator's LLM classify intent and route to the right agent
        # The orchestrator already uses DeepSeek-R1 to decompose queries and
        # identify which department should handle them
        
        # Debug logging
        if request.conversation_history:
            logger.info(f"[Orchestrate] Received conversation_history with {len(request.conversation_history)} exchanges")
            logger.info(f"[Orchestrate] Last exchange: {request.conversation_history[-1] if request.conversation_history else 'None'}")
        else:
            logger.info(f"[Orchestrate] No conversation_history provided")
        
        result = await orchestrator.process(
            query=request.query,
            user=current_user,
            force_complex=request.force_complex,
            first_session=request.first_session,
            conversation_history=request.conversation_history,  # Pass conversation context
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
        tb = traceback.format_exc()
        logger.error("[Orchestrate] 500 ERROR: %s\n%s", e, tb)
        raise HTTPException(status_code=500, detail=str(e))


def _wrap(result: dict, user: TokenPayload, request: OrchestrateRequest) -> dict:
    """Attach metadata to every orchestrator response and bubble up agent path."""
    # Bubble up the agent's data path (mcp / sql_fallback) to the top level
    # so the frontend can display the correct badge without digging into agent_result
    agent_result = result.get("agent_result") or {}
    agent_inner = agent_result.get("result") or {}
    agent_path = agent_inner.get("path") or agent_result.get("path")
    
    # Top-level path: prefer the agent's data path over the orchestrator's routing path
    top_path = agent_path or result.get("path", "unknown")
    
    # ── Format response as beautiful markdown ─────────────────────────────────
    # Skip formatting entirely for wizard/conversation turns — the HR, billing,
    # and admission agents already write clean, emoji-formatted conversational
    # messages. Passing them through an LLM formatter causes it to prepend
    # unwanted ## headers (e.g. "## Welcome to Staff Onboarding 🏥").
    is_conversation_turn = result.get("status") == "conversation"

    formatter = get_markdown_formatter()

    # Determine which field contains the main response
    response_content = None
    response_key = None

    if "message" in result and result["message"]:
        response_content = result["message"]
        response_key = "message"
    elif "response" in result and result["response"]:
        response_content = result["response"]
        response_key = "response"
    elif agent_result.get("message"):
        response_content = str(agent_result["message"])
        response_key = "agent_result_message"

    # Format the response if we found content — but never for wizard turns
    if response_content and response_key and not is_conversation_turn:
        try:
            # Skip structured DB results — already formatted by QueryAgent
            is_structured_db_result = (
                response_content.startswith("Found ") and "[1]" in response_content
            )
            # Skip emoji-rich conversational messages — already user-friendly
            has_emoji_formatting = any(
                response_content.startswith(pfx)
                for pfx in ("✅", "❌", "⚠️", "📋", "🏥", "👤", "🔐", "📬", "👋", "🎉")
            )

            if not is_structured_db_result and not has_emoji_formatting:
                formatted_content = formatter.format_as_markdown(
                    content=response_content,
                    query=request.query,
                    preserve_structure=False,
                )
                if response_key == "message":
                    result["message"] = formatted_content
                elif response_key == "response":
                    result["response"] = formatted_content
                elif response_key == "agent_result_message":
                    result["agent_result"]["message"] = formatted_content

        except Exception as e:
            logger.warning(f"[Orchestrate] Markdown formatting failed: {e}")

    return {
        **result,
        "path": top_path,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "requested_by": {
            "user_id": user.sub,
            "role": user.role.value,
            "department": user.department.value,
            "full_name": user.full_name,
        },
    }
