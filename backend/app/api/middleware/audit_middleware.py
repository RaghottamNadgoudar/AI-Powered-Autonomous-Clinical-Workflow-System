"""
Audit middleware — automatically logs every API request.
Runs after each request completes and writes a record to
the immutable audit trail without blocking the response.
"""

import time
import asyncio
from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.types import ASGIApp

from app.services.audit_logger import audit_logger
from app.models.audit import EventType, AuditLogCreate


class AuditMiddleware(BaseHTTPMiddleware):
    """
    Middleware that logs every HTTP request to the audit trail.
    
    Captures: endpoint, method, status code, latency, client IP.
    Runs the Supabase write as a fire-and-forget background task
    so it never adds latency to the actual API response.
    """

    # Skip logging for these noisy endpoints
    SKIP_PATHS = {"/", "/docs", "/redoc", "/openapi.json", "/api/health"}

    def __init__(self, app: ASGIApp):
        super().__init__(app)

    async def dispatch(self, request: Request, call_next) -> Response:
        # Skip unimportant endpoints
        if request.url.path in self.SKIP_PATHS:
            return await call_next(request)

        start_time = time.time()
        response = await call_next(request)
        latency_ms = round((time.time() - start_time) * 1000, 2)

        # Fire-and-forget audit log write (never blocks the response)
        asyncio.create_task(
            audit_logger.log(AuditLogCreate(
                event_type=EventType.API_CALL,
                action=f"{request.method} {request.url.path}",
                actor_id=request.headers.get("X-User-Id", "anonymous"),
                ip_address=request.client.host if request.client else None,
                session_id=request.headers.get("X-Session-Id"),
                latency_ms=latency_ms,
                details={
                    "method":      request.method,
                    "path":        request.url.path,
                    "status_code": response.status_code,
                    "user_agent":  request.headers.get("user-agent", ""),
                },
            ))
        )

        return response
