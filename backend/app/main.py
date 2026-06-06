"""
FastAPI application entry point for the Clinical Workflow System.
Sets up CORS, middleware, routes, and application lifespan events.
"""

import logging
import asyncio
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.api.routes import health, chat, audit, auth, orchestrate, dashboard
from app.api.middleware.audit_middleware import AuditMiddleware
from app.core.orchestrator.dispatcher import register_agent
# System agents only - all departments are dynamic
from app.agents.db_agent import db_agent
from app.agents.config_agent import config_agent
from app.agents.query_agent import query_agent
from app.agents.hr_agent import hr_agent  # Keep for conversational staff creation wizard
from app.agents.admission_agent import admission_agent  # Conversational patient admission wizard
from app.agents.encounter_agent import encounter_agent      # Clinical visit lifecycle agent
from app.agents.billing_agent import billing_agent          # Billing, claims, and payments agent
from app.agents.prescription_agent import prescription_agent  # Conversational prescription wizard
from app.agents.dynamic_dept_agent import load_dynamic_dept_agents
from app.api.routes import hr as hr_routes
from app.api.routes import config as config_routes
from app.api.routes import emergency_overrides
from app.api.routes import notifications as notification_routes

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
        logger.debug(f"Could not load dynamic agents from Supabase (non-critical): {e}")


def _check_and_bootstrap() -> bool:
    """
    Check system_config.phase on startup.
    If phase == 'bootstrap', auto-run Phase 0 to create the Board user.
    Returns True if system is fully configured.
    """
    try:
        from app.services.supabase_client import get_supabase
        sb = get_supabase()
        cfg = sb.table("system_config").select("phase, is_configured").execute()
        if not cfg.data:
            # No row at all — seed it then bootstrap
            sb.table("system_config").insert({
                "is_configured": False,
                "phase": "bootstrap",
                "hospital_name": "My Hospital",
            }).execute()
            result = config_agent.bootstrap()
            logger.info(f"Auto-bootstrap result: {result.get('message', '')}")
            return False

        row = cfg.data[0]
        phase = row.get("phase", "bootstrap")
        is_configured = row.get("is_configured", False)

        if phase == "bootstrap":
            result = config_agent.bootstrap()
            logger.info(f"Auto-bootstrap result: {result.get('message', '')}")

        return is_configured
    except Exception as e:
        logger.warning(f"Could not check system config: {e}")
        return False


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Handle application startup and shutdown events."""
    # Register system agents only (db, config, query, hr)
    # All departments (ICU, Pharmacy, Surgery, Finance, etc.) are loaded dynamically
    register_agent("db",        db_agent)
    register_agent("config",    config_agent)
    register_agent("query",     query_agent)
    register_agent("hr",        hr_agent)       # Conversational staff creation wizard
    register_agent("admission",  admission_agent)  # Conversational patient admission wizard
    register_agent("encounter",     encounter_agent)    # Clinical visit lifecycle
    register_agent("billing",       billing_agent)      # Billing, claims, and payments
    register_agent("prescription",  prescription_agent) # Conversational prescription wizard

    # Restore Admin-created dynamic DB agents from Supabase
    _load_dynamic_agents()

    # Load ALL hospital-defined departments from departments table
    # This includes ICU, ER, Pharmacy, Surgery, Finance, and any custom departments
    dynamic_dept_slugs = load_dynamic_dept_agents()

    # Check system config and auto-bootstrap if first run
    is_configured = _check_and_bootstrap()

    # Log model configuration (local vs cloud)
    from app.config import log_model_configuration
    log_model_configuration()

    registered = ["db", "config", "query", "hr", "admission", "encounter", "billing", "prescription"] + dynamic_dept_slugs
    print(f"Starting {settings.app_name} v{settings.app_version}")
    print(f"Environment:          {settings.app_env}")
    print(f"High reasoning model: {settings.active_high_reasoning_model}")
    print(f"Low reasoning model:  {settings.active_low_reasoning_model}")
    print(f"Config model:         {settings.active_config_model}")
    if settings.use_groq_for_wizard:
        print(f"Wizard model:         {settings.groq_config_model} (GROQ — tool-calling)")
    else:
        print(f"Wizard model:         {settings.active_wizard_model} (OpenRouter fallback)")
    print(f"Agents registered:    {', '.join(registered)}")
    print(f"Supabase project:     {settings.supabase_project_id}")
    if not is_configured:
        print(f"[!] SETUP MODE: System not yet configured. Board must complete setup wizard.")
    else:
        print(f"[OK] System configured and operational.")

    # MCP HTTP client — connect to Supabase Edge Function.
    # No subprocess, no event loop registration needed.
    # set_main_loop is a no-op stub in the HTTP client.
    from app.services.supabase_mcp_client import (
        set_main_loop as _set_mcp_loop,
        startup_mcp_client,
        shutdown_mcp_client,
    )
    _set_mcp_loop(asyncio.get_running_loop())  # no-op, kept for API compat

    # Verify Edge Function connectivity at startup
    await startup_mcp_client()

    yield
    print("Shutting down Clinical Workflow System...")
    # Cleanly stop the Supabase MCP server subprocess
    await shutdown_mcp_client()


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
app.include_router(health.router,                    prefix="/api", tags=["Health"])
app.include_router(auth.router,                      prefix="/api", tags=["Auth"])
app.include_router(chat.router,                      prefix="/api", tags=["Chat"])
app.include_router(orchestrate.router,               prefix="/api", tags=["Orchestrate"])
app.include_router(audit.router,                     prefix="/api", tags=["Audit"])
app.include_router(dashboard.router,                 prefix="/api", tags=["Dashboard"])
app.include_router(hr_routes.router,                 prefix="/api", tags=["HR"])
app.include_router(config_routes.router,             prefix="/api", tags=["Setup"])
from app.api.routes import prescriptions as rx_routes
app.include_router(rx_routes.router,                 prefix="/api/prescriptions", tags=["Prescriptions"])
from app.api.routes import patients as patient_routes
app.include_router(patient_routes.router,            prefix="/api/patients", tags=["Patients"])
from app.api.routes import wizard as wizard_routes
app.include_router(wizard_routes.router,             prefix="/api/wizard", tags=["Wizard"])
app.include_router(emergency_overrides.router,       tags=["Emergency Overrides"])
from app.api.routes import billing_forms as billing_form_routes
app.include_router(billing_form_routes.router,       tags=["Billing Forms"])
from app.api.routes import pharmacy as pharmacy_routes
app.include_router(pharmacy_routes.router,           prefix="/api/pharmacy", tags=["Pharmacy"])
app.include_router(notification_routes.router,       tags=["Notifications"])


@app.get("/", tags=["Root"])
async def root():
    return {
        "system": settings.app_name,
        "version": settings.app_version,
        "status": "operational",
        "docs": "/docs",
    }
