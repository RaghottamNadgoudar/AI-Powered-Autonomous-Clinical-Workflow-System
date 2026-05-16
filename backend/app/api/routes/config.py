"""
Config API Routes — hospital first-run setup endpoints.

All routes except /status require the Board role JWT.
The /upload-csv endpoint accepts multipart form data and streams
CSV content into Supabase via the CsvImporter service.

Endpoints:
  GET  /api/config/status        — current setup phase + registered depts
  POST /api/config/chat          — conversational dept setup (Phase 1)
  POST /api/config/upload-csv    — upload CSV for a department (Phase 2)
  POST /api/config/finalize-depts — lock departments, advance to data_import
  POST /api/config/finalize-setup — mark system as configured (Phase 3 done)
  GET  /api/config/departments   — list all registered departments
"""

import logging
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel

from app.core.auth.jwt_handler import decode_token
from app.core.auth.rbac import HospitalRole
from app.agents.config_agent import config_agent

logger = logging.getLogger(__name__)
router = APIRouter()
security = HTTPBearer(auto_error=False)


# ── Request / Response Models ──────────────────────────────────────────────────

class ConfigChatRequest(BaseModel):
    message: str
    session_id: str | None = None


class SetHospitalRequest(BaseModel):
    hospital_name: str
    hospital_domain: str  # e.g. "aiims.gov.in" or "aiims.com"


# ── Auth Helper ────────────────────────────────────────────────────────────────

def _get_board_user(credentials: HTTPAuthorizationCredentials | None):
    """Validate JWT and enforce Board-only access. Returns token payload."""
    if not credentials:
        raise HTTPException(status_code=401, detail="Authorization required")
    try:
        payload = decode_token(credentials.credentials)
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    if payload.role != HospitalRole.BOARD:
        raise HTTPException(
            status_code=403,
            detail=f"Board role required. Your role: {payload.role.value}",
        )
    return payload


# ── Routes ─────────────────────────────────────────────────────────────────────

@router.get("/config/status")
async def get_config_status(
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
):
    """
    Public-ish endpoint: returns setup phase and is_configured flag.
    No auth required so the frontend can check on load.
    If auth provided and Board role, returns full details.
    """
    try:
        from app.services.supabase_client import get_supabase
        sb = get_supabase()
        cfg = sb.table("system_config").select("*").execute()
        depts = sb.table("departments").select("slug, display_name, agent_type").eq("is_active", True).execute()

        config_row = cfg.data[0] if cfg.data else {"is_configured": False, "phase": "bootstrap"}
        return {
            "is_configured": config_row.get("is_configured", False),
            "phase": config_row.get("phase", "bootstrap"),
            "hospital_name": config_row.get("hospital_name", ""),
            "hospital_domain": config_row.get("hospital_domain", ""),
            "departments": depts.data or [],
            "board_email": config_row.get("board_email") if credentials else None,
        }
    except Exception as e:
        logger.error(f"Config status error: {e}")
        return {"is_configured": False, "phase": "bootstrap", "departments": []}


@router.post("/config/set-hospital")
async def set_hospital(
    body: SetHospitalRequest,
    credentials: HTTPAuthorizationCredentials = Depends(security),
):
    """
    Persist the hospital name and email domain to system_config.
    Called from the Setup Wizard UI immediately after the Board logs in.
    Requires Board role.
    """
    payload = _get_board_user(credentials)
    try:
        from app.services.supabase_client import get_supabase
        sb = get_supabase()

        hospital_name = body.hospital_name.strip()
        hospital_domain = body.hospital_domain.strip().lower().lstrip("@")

        if not hospital_name:
            raise HTTPException(status_code=400, detail="Hospital name cannot be empty.")
        if not hospital_domain or "." not in hospital_domain:
            raise HTTPException(
                status_code=400,
                detail="Please provide a valid domain (e.g. aiims.gov.in or myhospital.com)."
            )

        sb.table("system_config").update({
            "hospital_name": hospital_name,
            "hospital_domain": hospital_domain,
        }).neq("phase", "bootstrap").execute()

        logger.info(f"Hospital configured: '{hospital_name}' → domain '{hospital_domain}' by {payload.sub}")
        return {
            "status": "success",
            "hospital_name": hospital_name,
            "hospital_domain": hospital_domain,
            "message": f"Hospital set to '{hospital_name}'. Login emails will be firstname.lastname@{hospital_domain}",
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"set_hospital error: {e}")
        raise HTTPException(status_code=500, detail=str(e))



@router.post("/config/chat")
async def config_chat(
    body: ConfigChatRequest,
    credentials: HTTPAuthorizationCredentials = Depends(security),
):
    """
    Conversational endpoint for Phase 1 (dept setup).
    Detects deletion intent automatically and routes accordingly.
    """
    payload = _get_board_user(credentials)
    msg_lower = body.message.lower()
    action = "delete_department_by_nlp" if any(
        kw in msg_lower for kw in ["remove", "delete", "drop", "get rid", "don't need"]
    ) else "setup_departments"

    result = config_agent.handle({
        "action": action,
        "context": {"message": body.message, "session_id": body.session_id},
        "user_role": payload.role.value,
        "user_id": str(payload.sub),
    })
    return result


class CreateDepartmentRequest(BaseModel):
    display_name: str
    slug: str | None = None  # auto-derived if not provided


@router.post("/config/departments")
async def create_department(
    body: CreateDepartmentRequest,
    credentials: HTTPAuthorizationCredentials = Depends(security),
):
    """
    Create a new department directly (Board only).
    Works in any phase — bypasses NLP to use exact display_name provided.
    """
    import re
    payload = _get_board_user(credentials)
    display_name = body.display_name.strip()
    if not display_name:
        raise HTTPException(status_code=400, detail="display_name cannot be empty.")

    # Derive slug from display_name directly — no LLM involved
    slug = body.slug or re.sub(r"[^a-z0-9_]", "", display_name.lower().replace(" ", "_"))[:30]
    if not slug:
        raise HTTPException(status_code=400, detail="Could not derive a valid slug.")

    try:
        from app.services.supabase_client import get_supabase
        sb = get_supabase()

        # Idempotent — skip if already exists
        existing = sb.table("departments").select("slug").eq("slug", slug).execute()
        if existing.data:
            return {
                "status": "ok",
                "message": f"Department '{display_name}' already exists.",
                "result": {"slug": slug, "display_name": display_name},
            }

        sb.table("departments").insert({
            "slug": slug,
            "display_name": display_name,
            "description": f"{display_name} department",
            "agent_type": "dynamic",
            "created_by": str(payload.sub),
            "is_active": True,
        }).execute()

        # Spawn the dynamic agent in-process
        try:
            from app.agents.dynamic_dept_agent import DynamicDeptAgent
            from app.core.orchestrator.dispatcher import register_agent
            agent = DynamicDeptAgent(dept_slug=slug, dept_display_name=display_name, tables=[])
            register_agent(slug, agent)
        except Exception as spawn_err:
            logger.warning("Could not spawn dynamic dept agent for %s: %s", slug, spawn_err)

        # Bust QueryAgent caches so the new dept is visible immediately
        try:
            from app.agents.query_agent import bust_query_agent_cache
            bust_query_agent_cache()
        except Exception:
            pass

        return {
            "status": "success",
            "message": f"Department '{display_name}' created successfully.",
            "result": {"slug": slug, "display_name": display_name, "agent_type": "dynamic"},
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error("create_department error: %s", e)
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/config/upload-csv")
async def upload_csv(
    department_slug: str = Form(...),
    file: UploadFile = File(...),
    credentials: HTTPAuthorizationCredentials = Depends(security),
):
    """
    Phase 2: Upload a CSV file for a department.
    Streams the CSV into a new Supabase table using CsvImporter.
    Multiple CSVs can be uploaded for the same department.
    """
    payload = _get_board_user(credentials)

    # Validate dept exists
    try:
        from app.services.supabase_client import get_supabase
        sb = get_supabase()
        dept = sb.table("departments").select("slug, display_name").eq("slug", department_slug).execute()
        if not dept.data:
            raise HTTPException(status_code=404, detail=f"Department '{department_slug}' not registered.")
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

    # Validate file type
    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="Only CSV files are accepted.")

    # Read file content
    content = await file.read()
    if len(content) == 0:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    # Stream import
    from app.services.csv_importer import import_csv
    result = import_csv(
        dept_slug=department_slug,
        csv_filename=file.filename,
        csv_bytes=content,
    )

    if not result.get("success", False):
        raise HTTPException(status_code=422, detail=result.get("error", "Import failed"))

    return {
        "status": "success",
        "department": department_slug,
        "table_name": result["table_name"],
        "row_count": result["row_count"],
        "columns": result.get("columns", []),
        "column_types": result.get("column_types", {}),
        "errors": result.get("errors", []),
        "message": (
            f"Imported {result['row_count']:,} rows into '{result['table_name']}'. "
            f"The {dept.data[0]['display_name']} Agent can now query this data."
        ),
    }


@router.post("/config/finalize-depts")
async def finalize_departments(
    credentials: HTTPAuthorizationCredentials = Depends(security),
):
    """
    Advance from dept_setup → data_import phase.
    Called when Board says 'done with departments'.
    """
    payload = _get_board_user(credentials)
    result = config_agent.handle({
        "action": "finalize_departments",
        "context": {},
        "user_role": payload.role.value,
        "user_id": str(payload.sub),
    })
    return result


@router.post("/config/finalize-setup")
async def finalize_setup(
    credentials: HTTPAuthorizationCredentials = Depends(security),
):
    """
    Phase 3 complete — mark system as fully configured.
    Transitions system_config.is_configured = true.
    After this, the setup wizard will not appear again.
    """
    payload = _get_board_user(credentials)
    result = config_agent.handle({
        "action": "finalize_setup",
        "context": {},
        "user_role": payload.role.value,
        "user_id": str(payload.sub),
    })
    return result


@router.get("/config/departments")
async def list_departments(
    credentials: HTTPAuthorizationCredentials = Depends(security),
):
    """List all departments registered in the system."""
    _get_board_user(credentials)
    result = config_agent.handle({
        "action": "list_departments",
        "context": {},
        "user_role": HospitalRole.BOARD.value,
        "user_id": "system",
    })
    return result


@router.delete("/config/departments/{slug}")
async def delete_department(
    slug: str,
    credentials: HTTPAuthorizationCredentials = Depends(security),
):
    """Remove a department during setup (before finalize)."""
    payload = _get_board_user(credentials)
    result = config_agent.handle({
        "action": "delete_department",
        "context": {"slug": slug},
        "user_role": payload.role.value,
        "user_id": str(payload.sub),
    })
    return result


@router.post("/config/board-password-changed")
async def board_password_changed(
    credentials: HTTPAuthorizationCredentials = Depends(security),
):
    """Mark board password as changed during setup."""
    _get_board_user(credentials)
    result = config_agent.handle({
        "action": "mark_password_changed",
        "context": {},
        "user_role": HospitalRole.BOARD.value,
        "user_id": "system",
    })
    return result


@router.post("/config/bootstrap")
async def trigger_bootstrap():
    """Internal: trigger Phase 0 bootstrap. Called by main.py on startup."""
    result = config_agent.bootstrap()
    return result
