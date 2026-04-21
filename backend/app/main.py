"""
FastAPI application entry point for the Clinical Workflow System.
Sets up CORS, middleware, routes, and application lifespan events.
"""

import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.api.routes import health, chat, audit, auth, orchestrate
from app.api.middleware.audit_middleware import AuditMiddleware
from app.core.orchestrator.dispatcher import register_agent
from app.agents.icu_agent import icu_agent
from app.agents.hr_agent import hr_agent
from app.agents.pharmacy_agent import pharmacy_agent
from app.agents.surgery_agent import surgery_agent
from app.agents.finance_agent import finance_agent
from app.agents.db_agent import db_agent
from app.api.routes import hr as hr_routes

logger = logging.getLogger(__name__)


def _load_dynamic_agents():
    """
    On startup, load any previously created dynamic agents from Supabase
    and register them with the dispatcher so the orchestrator can route to them.
    """
    try:
        from app.services.supabase_client import get_supabase
        from app.agents.db_agent import _DynamicDBAgentInstance
        sb = get_supabase()
        res = sb.table("dynamic_agents").select("*").eq("is_active", True).execute()
        for row in (res.data or []):
            cfg = row.get("config", {})
            url = cfg.get("url", "")
            # Key hint only stored — skip if no real key available
            if url and row.get("department"):
                agent = _DynamicDBAgentInstance(
                    department=row["department"],
                    url=url,
                    key="",  # Key not persisted for security; re-create via Admin if needed
                    description=cfg.get("description", ""),
                )
                register_agent(row["department"], agent)
                logger.info(f"Restored dynamic agent: {row['department']}")
    except Exception as e:
        logger.warning(f"Could not load dynamic agents from Supabase: {e}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Handle application startup and shutdown events."""
    # Register all departmental agents
    register_agent("icu",      icu_agent)
    register_agent("hr",       hr_agent)
    register_agent("pharmacy", pharmacy_agent)
    register_agent("surgery",  surgery_agent)
    register_agent("finance",  finance_agent)
    register_agent("db",       db_agent)

    # Restore any Admin-created dynamic agents from Supabase
    _load_dynamic_agents()

    registered = ["icu", "hr", "pharmacy", "surgery", "finance", "db"]
    print(f"Starting {settings.app_name} v{settings.app_version}")
    print(f"Environment:          {settings.app_env}")
    print(f"High reasoning model: {settings.high_reasoning_model}")
    print(f"Low reasoning model:  {settings.low_reasoning_model}")
    print(f"Agents registered:    {', '.join(registered)}")
    print(f"Supabase project:     {settings.supabase_project_id}")
    yield
    print("Shutting down Clinical Workflow System...")


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="AI-Orchestrated Autonomous Clinical Workflow System with dual-model routing",
    lifespan=lifespan,
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if settings.app_debug else [],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Audit middleware — logs every API request
app.add_middleware(AuditMiddleware)

# Routes
app.include_router(health.router,      prefix="/api", tags=["Health"])
app.include_router(auth.router,        prefix="/api", tags=["Auth"])
app.include_router(chat.router,        prefix="/api", tags=["Chat"])
app.include_router(orchestrate.router, prefix="/api", tags=["Orchestrate"])
app.include_router(audit.router,       prefix="/api", tags=["Audit"])
app.include_router(hr_routes.router,   prefix="/api", tags=["HR"])


@app.get("/", tags=["Root"])
async def root():
    return {
        "system": settings.app_name,
        "version": settings.app_version,
        "status": "operational",
        "docs": "/docs",
    }
