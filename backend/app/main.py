"""
FastAPI application entry point for the Clinical Workflow System.
Sets up CORS, middleware, routes, and application lifespan events.
"""

from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.api.routes import health, chat, audit, auth, orchestrate
from app.api.middleware.audit_middleware import AuditMiddleware
from app.core.orchestrator.dispatcher import register_agent
from app.agents.icu_agent import icu_agent


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Handle application startup and shutdown events."""
    # Register departmental agents with the dispatcher
    register_agent("icu", icu_agent)

    print(f"Starting {settings.app_name} v{settings.app_version}")
    print(f"Environment: {settings.app_env}")
    print(f"High reasoning model: {settings.high_reasoning_model}")
    print(f"Low reasoning model:  {settings.low_reasoning_model}")
    print(f"Agents registered:    icu")
    yield
    print("Shutting down Clinical Workflow System...")


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="AI-Orchestrated Autonomous Clinical Workflow System with dual-model routing",
    lifespan=lifespan,
)

# CORS middleware - allow all origins in development
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if settings.app_debug else [],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Audit middleware — logs every API request to immutable trail
app.add_middleware(AuditMiddleware)

# Register route modules
app.include_router(health.router, prefix="/api", tags=["Health"])
app.include_router(auth.router, prefix="/api", tags=["Auth"])
app.include_router(chat.router, prefix="/api", tags=["Chat"])
app.include_router(orchestrate.router, prefix="/api", tags=["Orchestrate"])
app.include_router(audit.router, prefix="/api", tags=["Audit"])


@app.get("/", tags=["Root"])
async def root():
    """Root endpoint with system info."""
    return {
        "system": settings.app_name,
        "version": settings.app_version,
        "status": "operational",
        "docs": "/docs",
    }
