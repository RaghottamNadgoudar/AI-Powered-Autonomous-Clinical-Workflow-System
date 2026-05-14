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
    session_id: Optional[str] = Field(None, description="Session ID for conversation context")
    conversation_history: Optional[list[dict]] = Field(None, description="Previous messages in conversation")


class ChatResponse(BaseModel):
    """Response from the AI system with routing metadata."""
    response: str
    model_used: str
    tier: str
    complexity_score: float
    latency_ms: float
    usage: dict
    timestamp: str


def _should_route_to_query_agent(message: str, conversation_history: Optional[list[dict]] = None) -> bool:
    """
    Return True if this is a data-lookup query that should go to the
    QueryAgent (live DB) instead of a raw LLM call.
    
    Also checks conversation context for follow-up queries.
    """
    import re
    q = message.lower()

    # Check if this is a follow-up to a previous query
    if conversation_history and _is_followup_query(message, conversation_history):
        # If previous message was routed to query agent, this might be too
        last_msg = conversation_history[-1] if conversation_history else None
        if last_msg and last_msg.get("routed_to") == "query_agent":
            # Check if this is a follow-up like "yes", "show me all", "tell me more"
            followup_phrases = ["yes", "yeah", "sure", "ok", "okay", "show me", 
                              "tell me more", "all visits", "full details", "more info"]
            if any(p in q for p in followup_phrases) and len(q.split()) <= 5:
                return True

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

    # ICU/ER operational data — bed availability, capacity, status
    icu_er_data = [
        "how many icu", "icu beds", "icu capacity", "icu status",
        "icu available", "icu occupancy", "icu patients",
        "icu bed", "how many beds", "beds available",
        "er beds", "er capacity", "er patients", "er status",
        "er available", "emergency room bed", "er occupancy",
        "bed availability", "bed status", "bed count",
        "ventilator", "available beds", "occupied beds",
    ]
    if any(p in q for p in icu_er_data):
        return True

    return False


def _is_followup_query(message: str, conversation_history: list[dict]) -> bool:
    """Check if this message is a follow-up to a previous query."""
    if not conversation_history:
        return False
    
    q = message.lower().strip()
    
    # Very short responses are likely follow-ups
    if len(q.split()) <= 3:
        followup_words = ["yes", "yeah", "yep", "sure", "ok", "okay", "no", "nope"]
        if any(q.startswith(w) for w in followup_words):
            return True
    
    return False


def _build_context_aware_query(message: str, conversation_history: Optional[list[dict]]) -> str:
    """
    Build a context-aware query by combining current message with relevant conversation history.
    
    Example:
    - Previous: "Who is attending physician for P-0381?" (found 2 visits)
    - Current: "yes" 
    - Result: "Show me all ER visits for patient P-0381"
    """
    if not conversation_history or not _is_followup_query(message, conversation_history):
        return message
    
    # Get the last query and response
    last_exchange = conversation_history[-1] if conversation_history else None
    if not last_exchange:
        return message
    
    last_query = last_exchange.get("user_message", "")
    last_response = last_exchange.get("assistant_message", "")
    
    # Check if last response asked "Would you like to see details of all visits?"
    if "would you like to see details of all visits" in last_response.lower():
        # Extract patient ID from last query
        import re
        patient_match = re.search(r'P-\d+', last_query, re.IGNORECASE)
        if patient_match:
            patient_id = patient_match.group()
            # User said "yes" - expand to full query
            if message.lower().strip() in ["yes", "yeah", "yep", "sure", "ok", "okay"]:
                return f"Show me all ER visits for patient {patient_id} with full details"
    
    return message


@router.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest):
    """
    Send a message to the clinical AI system.

    Data-lookup queries are routed to the QueryAgent for fast,
    accurate live database results. All other queries go to the LLM.
    
    Supports conversation context for follow-up queries.
    """
    import time
    start = time.time()

    try:
        # Build context-aware query from conversation history
        context_aware_message = _build_context_aware_query(
            request.message, 
            request.conversation_history
        )
        
        # ── DATA QUERY PATH: QueryAgent ───────────────────────────────────────
        if _should_route_to_query_agent(context_aware_message, request.conversation_history):
            from app.core.orchestrator.dispatcher import get_agent
            query_agent = get_agent("query")

            if query_agent:
                task = {
                    "action":          context_aware_message,  # Use context-aware query
                    "user_role":       request.user_role or "board",
                    "user_department": request.user_department or "administration",
                    "user_id":         request.user_id or "chat-user",
                    "context":         {
                        "original_message": request.message,
                        "conversation_history": request.conversation_history,
                    },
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
                        "context_aware_query": context_aware_message[:200],
                        "status": result.get("status"),
                        "has_context": bool(request.conversation_history),
                    },
                )

                return ChatResponse(
                    response=response_text,
                    model_used=f"query_agent/{path}",
                    tier="query",
                    complexity_score=1.0,
                    latency_ms=round(elapsed_ms, 2),
                    usage={"routed_to": "query_agent"},  # Mark for conversation history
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
