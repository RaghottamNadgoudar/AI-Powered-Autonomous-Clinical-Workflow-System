"""
Access Audit Logger Service

This service handles logging of all access control decisions for compliance and security auditing.
All logs are written to the access_audit_logs table which is immutable (no updates or deletes allowed).
"""

import asyncio
from datetime import datetime
from typing import Optional, Dict, Any
from uuid import UUID

from app.services.supabase_client import get_supabase as get_supabase_client
from app.models.user import TokenPayload
from app.core.access_control.engine import AccessDecision, AccessLevel


class AccessAuditLogger:
    """
    Service for logging access control decisions.
    
    Features:
    - Async logging (fire-and-forget) to avoid blocking requests
    - Immutable audit trail
    - Captures user context, resource info, and decision details
    - HIPAA compliant (7-year retention)
    """
    
    def __init__(self):
        self._sb = get_supabase_client()
    
    async def log_access_granted(
        self,
        user: TokenPayload,
        target_department: str,
        resource_type: str,
        access_level: AccessLevel,
        resource_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None
    ):
        """
        Log successful access grant.
        
        Args:
            user: User who accessed the resource
            target_department: Department accessed
            resource_type: Type of resource accessed
            access_level: Level of access granted
            resource_id: Specific resource ID (optional)
            metadata: Additional context (optional)
            ip_address: User's IP address (optional)
            user_agent: User's browser/client (optional)
        """
        await self._write_log(
            user_id=user.id,
            user_role=user.role.value,
            user_department=user.department.value,
            action="access_granted",
            resource_type=resource_type,
            resource_id=resource_id,
            target_department=target_department,
            access_level=access_level.value,
            granted=True,
            denial_reason=None,
            ip_address=ip_address,
            user_agent=user_agent,
            metadata=metadata
        )
    
    async def log_access_denied(
        self,
        user: TokenPayload,
        target_department: str,
        resource_type: str,
        denial_reason: str,
        resource_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None
    ):
        """
        Log access denial.
        
        Args:
            user: User who was denied access
            target_department: Department access was denied to
            resource_type: Type of resource access was denied to
            denial_reason: Reason for denial
            resource_id: Specific resource ID (optional)
            metadata: Additional context (optional)
            ip_address: User's IP address (optional)
            user_agent: User's browser/client (optional)
        """
        await self._write_log(
            user_id=user.id,
            user_role=user.role.value,
            user_department=user.department.value,
            action="access_denied",
            resource_type=resource_type,
            resource_id=resource_id,
            target_department=target_department,
            access_level="none",
            granted=False,
            denial_reason=denial_reason,
            ip_address=ip_address,
            user_agent=user_agent,
            metadata=metadata
        )
    
    async def log_emergency_override(
        self,
        user: TokenPayload,
        target_department: str,
        resource_type: str,
        access_level: AccessLevel,
        justification: str,
        resource_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None
    ):
        """
        Log emergency override usage.
        
        Args:
            user: User who used emergency override
            target_department: Department accessed via override
            resource_type: Type of resource accessed
            access_level: Level of access granted
            justification: Reason for emergency override
            resource_id: Specific resource ID (optional)
            metadata: Additional context (optional)
            ip_address: User's IP address (optional)
            user_agent: User's browser/client (optional)
        """
        if metadata is None:
            metadata = {}
        metadata["justification"] = justification
        
        await self._write_log(
            user_id=user.id,
            user_role=user.role.value,
            user_department=user.department.value,
            action="emergency_override",
            resource_type=resource_type,
            resource_id=resource_id,
            target_department=target_department,
            access_level=access_level.value,
            granted=True,
            denial_reason=None,
            ip_address=ip_address,
            user_agent=user_agent,
            metadata=metadata
        )
    
    async def _write_log(
        self,
        user_id: str,
        user_role: str,
        user_department: str,
        action: str,
        resource_type: str,
        target_department: str,
        access_level: str,
        granted: bool,
        resource_id: Optional[str] = None,
        denial_reason: Optional[str] = None,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None
    ):
        """
        Write audit log entry to database (async, fire-and-forget).
        
        This method runs in the background and does not block the request.
        Errors are silently caught to avoid impacting user experience.
        """
        try:
            log_entry = {
                "user_id": user_id,
                "user_role": user_role,
                "user_department": user_department,
                "action": action,
                "resource_type": resource_type,
                "resource_id": resource_id,
                "target_department": target_department,
                "access_level": access_level,
                "granted": granted,
                "denial_reason": denial_reason,
                "ip_address": ip_address,
                "user_agent": user_agent,
                "timestamp": datetime.now().isoformat(),
                "metadata": metadata
            }
            
            # Fire and forget - don't wait for response
            asyncio.create_task(self._insert_log(log_entry))
        except Exception as e:
            # Log error but don't raise (audit logging should never break the app)
            print(f"Error writing audit log: {e}")
    
    async def _insert_log(self, log_entry: Dict[str, Any]):
        """Insert log entry into database"""
        try:
            self._sb.table("access_audit_logs").insert(log_entry).execute()
        except Exception as e:
            print(f"Failed to insert audit log: {e}")
    
    def log_access_granted_sync(
        self,
        user: TokenPayload,
        target_department: str,
        resource_type: str,
        access_level: AccessLevel,
        resource_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None
    ):
        """Synchronous wrapper for log_access_granted"""
        asyncio.create_task(
            self.log_access_granted(
                user, target_department, resource_type, access_level,
                resource_id, metadata, ip_address, user_agent
            )
        )
    
    def log_access_denied_sync(
        self,
        user: TokenPayload,
        target_department: str,
        resource_type: str,
        denial_reason: str,
        resource_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None
    ):
        """Synchronous wrapper for log_access_denied"""
        asyncio.create_task(
            self.log_access_denied(
                user, target_department, resource_type, denial_reason,
                resource_id, metadata, ip_address, user_agent
            )
        )


# Global instance
_audit_logger: Optional[AccessAuditLogger] = None


def get_audit_logger() -> AccessAuditLogger:
    """Get or create the global audit logger instance"""
    global _audit_logger
    if _audit_logger is None:
        _audit_logger = AccessAuditLogger()
    return _audit_logger
