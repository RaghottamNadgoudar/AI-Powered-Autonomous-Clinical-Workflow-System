"""
Chat endpoint for the Clinical Workflow System.

DATA QUERIES (record IDs, attending physician, ER/ICU data):
  → Routed to QueryAgent (Gemini Flash SQL → Supabase → prose)
  → Fast: ~5-10s, accurate, uses live database

CONVERSATIONAL / COMPLEX QUERIES:
  → Routed to intent_router (Gemini Flash or DeepSeek-R1 LLM)
"""

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime, timezone

from app.core.llm.router import intent_router
from app.services.audit_logger import audit_logger

router = APIRouter()


def _get_user_from_request(request: Request) -> Optional[object]:
    """Try to extract JWT user from Authorization header (best-effort, no hard fail)."""
    try:
        auth = request.headers.get("Authorization", "")
        if not auth.startswith("Bearer "):
            return None
        from app.api.routes.auth import get_current_user_from_token
        return get_current_user_from_token(auth[7:])
    except Exception:
        return None


class ChatRequest(BaseModel):
    """Incoming chat request from a user."""
    message: str = Field(..., min_length=1, max_length=5000)
    force_tier: Optional[str] = Field(None)
    user_role: Optional[str] = Field(None)
    user_department: Optional[str] = Field(None)
    user_id: Optional[str] = Field(None)


class ChatResponse(BaseModel):
    """Response from the AI system with routing metadata."""
    response: str
    model_used: str
    tier: str
    complexity_score: float
    latency_ms: float
    usage: dict
    timestamp: str


def _should_route_to_query_agent(message: str) -> bool:
    """
    Return True if this is a data-lookup query that should go to the
    QueryAgent (live DB) instead of a raw LLM call.
    """
    import re
    q = message.lower()

    # Specific record IDs: ER-00001, P-0446, ICU-01, MRN-123 ...
    if re.search(r'\b(er|icu|mrn|visit|patient|p)-?\d+', q):
        return True

    # Attending / physician / nurse lookup
    attending_phrases = [
        "attending physician", "attending doctor", "who is attending",
        "who is the doctor", "who is the physician", "who treated",
        "who is the nurse", "visit_id", "visit id",
    ]
    if any(p in q for p in attending_phrases):
        return True

    # ER / ICU data fields
    er_data = ["chief complaint", "triage level", "disposition",
               "diagnosis for", "admitted at", "arrival time"]
    if any(k in q for k in er_data):
        return True

    # Generic data-retrieval phrases
    retrieval = ["show me all", "find all", "get all", "retrieve all",
                 "list all patients", "all er visits", "all icu visits",
                 "how many patients", "total patients"]
    if any(p in q for p in retrieval):
        return True

    return False


@router.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest):
    """
    Send a message to the clinical AI system.

    Data-lookup queries are routed to the QueryAgent for fast,
    accurate live database results. All other queries go to the LLM.
    """
    import time
    start = time.time()

    try:
        # ── DATA QUERY PATH: QueryAgent ───────────────────────────────────────
        if _should_route_to_query_agent(request.message):
            from app.core.orchestrator.dispatcher import get_agent
            query_agent = get_agent("query")

            if query_agent:
                task = {
                    "action":          request.message,
                    "user_role":       request.user_role or "board",
                    "user_department": request.user_department or "administration",
                    "user_id":         request.user_id or "chat-user",
                    "context":         {},
                }
                result = query_agent.handle(task)
                elapsed_ms = (time.time() - start) * 1000

                response_text = result.get("message", "No data found.")
                path = result.get("result", {}).get("path", "query_agent")

                await audit_logger.log_llm_call(
                    action=f"Chat data query → QueryAgent ({path})",
                    model_used=f"query_agent/{path}",
                    model_tier="query",
                    latency_ms=elapsed_ms,
                    details={
                        "query": request.message[:200],
                        "status": result.get("status"),
                    },
                )

                return ChatResponse(
                    response=response_text,
                    model_used=f"query_agent/{path}",
                    tier="query",
                    complexity_score=1.0,
                    latency_ms=round(elapsed_ms, 2),
                    usage={},
                    timestamp=datetime.now(timezone.utc).isoformat(),
                )

        # ── CONVERSATIONAL / LLM PATH ─────────────────────────────────────────
        classification = intent_router.classify_intent(request.message)

        llm_response = await intent_router.route_query(
            query=request.message,
            force_tier=request.force_tier,
        )

        await audit_logger.log_llm_call(
            action=f"Chat query routed to {llm_response.tier}",
            model_used=llm_response.model,
            model_tier=llm_response.tier,
            latency_ms=llm_response.latency_ms,
            details={
                "complexity_score": classification["complexity_score"],
                "tokens_used": llm_response.usage,
                "message_length": len(request.message),
            },
        )

        return ChatResponse(
            response=llm_response.content,
            model_used=llm_response.model,
            tier=llm_response.tier,
            complexity_score=classification["complexity_score"],
            latency_ms=llm_response.latency_ms,
            usage=llm_response.usage,
            timestamp=datetime.now(timezone.utc).isoformat(),
        )

    except RuntimeError as e:
        raise HTTPException(status_code=503, detail=str(e))
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"An error occurred processing your request: {str(e)}"
        )
