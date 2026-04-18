"""
Chat endpoint for the Clinical Workflow System.
Receives user queries, routes them through the intent router,
and returns AI-generated responses with routing metadata.
"""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime, timezone

from app.core.llm.router import intent_router
from app.services.audit_logger import audit_logger
from app.models.audit import EventType, AuditLogCreate

router = APIRouter()


class ChatRequest(BaseModel):
    """Incoming chat request from a user."""
    message: str = Field(..., min_length=1, max_length=5000, description="User's query")
    force_tier: Optional[str] = Field(
        None,
        description="Force routing to a specific tier: 'high_reasoning' or 'low_reasoning'"
    )


class ChatResponse(BaseModel):
    """Response from the AI system with routing metadata."""
    response: str
    model_used: str
    tier: str
    complexity_score: float
    latency_ms: float
    usage: dict
    timestamp: str


@router.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest):
    """
    Send a message to the clinical AI system.
    
    The system automatically routes your query to the best model:
    - Simple questions go to the fast, cheap model (Gemini Flash-Lite)
    - Complex clinical queries go to the reasoning model (DeepSeek-R1)
    """
    try:
        # Classify and route the query
        classification = intent_router.classify_intent(request.message)

        # Get AI response from the appropriate model
        llm_response = await intent_router.route_query(
            query=request.message,
            force_tier=request.force_tier,
        )

        # Log this LLM call to the audit trail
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
