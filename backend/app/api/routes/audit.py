"""
Audit log endpoint — lets authorized users view the audit trail.
In production this would require Admin or CMO role.
"""

from fastapi import APIRouter, Query
from app.services.audit_logger import audit_logger

router = APIRouter()


@router.get("/audit/logs")
async def get_audit_logs(limit: int = Query(default=50, ge=1, le=500)):
    """
    Retrieve recent audit log entries.
    Shows what models were called, who did what, and when.
    """
    logs = await audit_logger.get_recent_logs(limit=limit)
    return {
        "count": len(logs),
        "logs": logs,
    }
