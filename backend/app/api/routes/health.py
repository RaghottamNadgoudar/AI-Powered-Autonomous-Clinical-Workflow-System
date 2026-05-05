"""
Health check endpoint for the Clinical Workflow System.
Used by monitoring tools and load balancers to verify service status.
"""

from fastapi import APIRouter
from datetime import datetime, timezone

from app.config import settings

router = APIRouter()


@router.get("/health")
async def health_check():
    """
    Returns the current health status of the system.
    Includes model configuration and environment info.
    """
    return {
        "status": "healthy",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "version": settings.app_version,
        "environment": settings.app_env,
        "models": {
            "high_reasoning": settings.active_high_reasoning_model,
            "low_reasoning": settings.active_low_reasoning_model,
            "high_reasoning_configured": bool(settings.active_high_reasoning_api_key),
            "low_reasoning_configured": bool(settings.active_low_reasoning_api_key),
            "high_reasoning_source": "local" if settings.use_local_high_reasoning else "cloud",
            "low_reasoning_source": "local" if settings.use_local_low_reasoning else "cloud",
        },
        "supabase_connected": bool(settings.supabase_url),
    }
