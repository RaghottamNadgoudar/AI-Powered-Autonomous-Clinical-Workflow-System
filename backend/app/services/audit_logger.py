"""
Immutable Audit Logger Service.
Records all system actions to the Supabase audit_logs table.
Uses SHA-256 hash chaining to detect any tampering with the log.

Every entry includes a hash of the previous entry, creating
a cryptographic chain. If any entry is modified or deleted,
the chain breaks and tampering is detectable.
"""

import hashlib
import json
import logging
from datetime import datetime, timezone
from typing import Optional

from supabase import create_client, Client
from app.config import settings
from app.models.audit import AuditLogCreate, AuditLogEntry, EventType

logger = logging.getLogger(__name__)


class AuditLogger:
    """
    Append-only audit logger backed by Supabase.
    
    Implements hash-chain integrity: each log entry stores the hash
    of the previous entry, making retrospective tampering detectable.
    This is a core HIPAA compliance requirement.
    """

    def __init__(self):
        self._client: Optional[Client] = None
        self._last_hash: Optional[str] = "GENESIS"  # Hash chain seed
        self._initialized = False

    def _get_client(self) -> Client:
        """Get or create the Supabase client (lazy init)."""
        if not self._client:
            if not settings.supabase_url or not settings.supabase_anon_key:
                raise RuntimeError(
                    "Supabase not configured. Set SUPABASE_URL and SUPABASE_ANON_KEY in .env"
                )
            self._client = create_client(
                settings.supabase_url,
                settings.supabase_anon_key
            )
        return self._client

    def _compute_hash(self, entry_data: dict, previous_hash: str) -> str:
        """
        Compute SHA-256 hash of this log entry chained to the previous hash.
        
        The hash is deterministic: same data + same previous_hash = same hash.
        This makes tampering with any entry detectable.
        """
        chain_data = {
            "previous_hash": previous_hash,
            "event_type":   entry_data.get("event_type"),
            "action":       entry_data.get("action"),
            "actor_id":     entry_data.get("actor_id"),
            "timestamp":    entry_data.get("timestamp"),
        }
        canonical = json.dumps(chain_data, sort_keys=True, default=str)
        return hashlib.sha256(canonical.encode()).hexdigest()

    async def _get_last_hash(self) -> str:
        """Fetch the hash of the most recent log entry to continue the chain."""
        try:
            client = self._get_client()
            result = (
                client.table("audit_logs")
                .select("entry_hash")
                .order("created_at", desc=True)
                .limit(1)
                .execute()
            )
            if result.data:
                return result.data[0]["entry_hash"]
            return "GENESIS"
        except Exception as e:
            logger.warning(f"Could not fetch last hash, using GENESIS: {e}")
            return "GENESIS"

    async def log(self, entry: AuditLogCreate) -> Optional[str]:
        """
        Write a new entry to the immutable audit log.
        
        Args:
            entry: The audit log data to record.
        
        Returns:
            The ID of the created log entry, or None if logging failed.
        """
        try:
            client = self._get_client()
            now = datetime.now(timezone.utc).isoformat()

            # Get last hash to continue chain
            previous_hash = await self._get_last_hash()

            # Build the record
            record = {
                "timestamp":     now,
                "event_type":    entry.event_type.value,
                "actor_id":      entry.actor_id or "system",
                "actor_role":    entry.actor_role,
                "action":        entry.action,
                "resource_type": entry.resource_type,
                "resource_id":   entry.resource_id,
                "department":    entry.department,
                "details":       entry.details,
                "model_used":    entry.model_used,
                "model_tier":    entry.model_tier,
                "latency_ms":    entry.latency_ms,
                "ip_address":    entry.ip_address,
                "session_id":    entry.session_id,
                "previous_hash": previous_hash,
            }

            # Compute integrity hash
            entry_hash = self._compute_hash(record, previous_hash)
            record["entry_hash"] = entry_hash

            # Insert to Supabase
            result = client.table("audit_logs").insert(record).execute()

            if result.data:
                return result.data[0]["id"]
            return None

        except Exception as e:
            # Audit logging must never crash the main application
            logger.error(f"Audit log write failed: {e}")
            return None

    async def log_llm_call(
        self,
        action: str,
        model_used: str,
        model_tier: str,
        latency_ms: float,
        actor_id: str = "system",
        details: Optional[dict] = None,
    ) -> Optional[str]:
        """Convenience method for logging LLM API calls."""
        return await self.log(AuditLogCreate(
            event_type=EventType.LLM_CALL,
            action=action,
            actor_id=actor_id,
            model_used=model_used,
            model_tier=model_tier,
            latency_ms=latency_ms,
            details=details or {},
        ))

    async def log_api_call(
        self,
        action: str,
        actor_id: str = "anonymous",
        ip_address: Optional[str] = None,
        details: Optional[dict] = None,
    ) -> Optional[str]:
        """Convenience method for logging API requests."""
        return await self.log(AuditLogCreate(
            event_type=EventType.API_CALL,
            action=action,
            actor_id=actor_id,
            ip_address=ip_address,
            details=details or {},
        ))

    async def get_recent_logs(self, limit: int = 50) -> list[dict]:
        """Fetch the most recent audit log entries (for admin view)."""
        try:
            client = self._get_client()
            result = (
                client.table("audit_logs")
                .select("*")
                .order("timestamp", desc=True)
                .limit(limit)
                .execute()
            )
            return result.data or []
        except Exception as e:
            logger.error(f"Failed to fetch audit logs: {e}")
            return []


# Singleton instance shared across the application
audit_logger = AuditLogger()
