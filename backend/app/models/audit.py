"""
Audit log data models.
These match the Supabase audit_logs table schema exactly.
"""

from pydantic import BaseModel, Field
from typing import Optional, Any
from datetime import datetime
from enum import Enum


class EventType(str, Enum):
    """Categories of events that get logged in the audit trail."""
    LLM_CALL      = "LLM_CALL"       # Any call to an AI model
    USER_ACTION   = "USER_ACTION"     # User-initiated actions
    SYSTEM_EVENT  = "SYSTEM_EVENT"    # Automated system events
    AGENT_ACTION  = "AGENT_ACTION"    # Departmental agent actions
    AUTH_EVENT    = "AUTH_EVENT"      # Login, logout, access denied
    DATA_ACCESS   = "DATA_ACCESS"     # Patient/clinical data reads
    API_CALL      = "API_CALL"        # External API calls


class AuditLogEntry(BaseModel):
    """
    A single entry in the immutable audit trail.
    Once created, entries are never modified or deleted.
    """
    id:             Optional[str]       = None
    timestamp:      Optional[datetime]  = None
    event_type:     EventType
    actor_id:       Optional[str]       = None   # User ID or 'system'
    actor_role:     Optional[str]       = None   # Doctor, Nurse, Admin etc.
    action:         str                          # What happened
    resource_type:  Optional[str]       = None   # e.g. 'patient', 'bed'
    resource_id:    Optional[str]       = None   # ID of the resource
    department:     Optional[str]       = None   # Which department
    details:        dict                = Field(default_factory=dict)
    model_used:     Optional[str]       = None   # LLM model name if applicable
    model_tier:     Optional[str]       = None   # 'high_reasoning' or 'low_reasoning'
    latency_ms:     Optional[float]     = None   # Response time in milliseconds
    ip_address:     Optional[str]       = None
    session_id:     Optional[str]       = None
    previous_hash:  Optional[str]       = None   # Hash of previous entry
    entry_hash:     str                 = ""     # Hash of this entry


class AuditLogCreate(BaseModel):
    """Data needed to create a new audit log entry."""
    event_type:     EventType
    action:         str
    actor_id:       Optional[str]   = "system"
    actor_role:     Optional[str]   = None
    resource_type:  Optional[str]   = None
    resource_id:    Optional[str]   = None
    department:     Optional[str]   = None
    details:        dict            = Field(default_factory=dict)
    model_used:     Optional[str]   = None
    model_tier:     Optional[str]   = None
    latency_ms:     Optional[float] = None
    ip_address:     Optional[str]   = None
    session_id:     Optional[str]   = None
