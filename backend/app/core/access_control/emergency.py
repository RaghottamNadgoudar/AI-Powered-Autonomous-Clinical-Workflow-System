"""
Emergency Access Override Management

This module handles emergency access overrides that allow temporary elevated
access to departments during critical situations (e.g., code blue, mass casualty).

Key features:
- Grant temporary access with justification
- Automatic expiration (24 hours default)
- Revocation by authorized personnel
- Post-incident review requirement
- Comprehensive audit trail
"""

import uuid
import logging
from datetime import datetime, timedelta, timezone
from typing import Optional, List, Dict, Any

from app.models.user import TokenPayload
from app.services.supabase_client import get_supabase as get_supabase_client

logger = logging.getLogger(__name__)


class EmergencyOverrideManager:
    """
    Manages emergency access overrides for the RBAC system.
    
    Only CMO and Department Heads can grant overrides.
    All overrides require justification and post-incident review.
    """
    
    def __init__(self):
        self._sb = get_supabase_client()
    
    def grant_override(
        self,
        granted_to_user_id: str,
        granted_by_user: TokenPayload,
        department: str,
        justification: str,
        duration_hours: int = 24
    ) -> Dict[str, Any]:
        """
        Grant an emergency access override.
        
        Args:
            granted_to_user_id: UUID of user receiving override
            granted_by_user: TokenPayload of user granting override (must be CMO or Dept Head)
            department: Department to grant access to
            justification: Required justification for override
            duration_hours: Duration in hours (default 24, max 48)
            
        Returns:
            Dict with override details
            
        Raises:
            PermissionError: If granting user lacks permission
            ValueError: If justification is missing or duration invalid
        """
        # Validate granting user has permission
        if granted_by_user.role.value not in ["cmo", "dept_head"]:
            raise PermissionError(
                f"Only CMO or Department Heads can grant emergency overrides. "
                f"Your role: {granted_by_user.role.value}"
            )
        
        # Validate justification
        if not justification or len(justification.strip()) < 10:
            raise ValueError("Justification must be at least 10 characters")
        
        # Validate duration
        if duration_hours < 1 or duration_hours > 48:
            raise ValueError("Duration must be between 1 and 48 hours")
        
        # Check if user already has active override for this department
        existing = self._sb.table("emergency_access_overrides").select("id").eq(
            "granted_to_user_id", granted_to_user_id
        ).eq(
            "department", department
        ).is_(
            "revoked_at", "null"
        ).gt(
            "expires_at", datetime.now(timezone.utc).isoformat()
        ).execute()
        
        if existing.data:
            raise ValueError(
                f"User already has an active emergency override for {department} department"
            )
        
        # Create override
        expires_at = datetime.now(timezone.utc) + timedelta(hours=duration_hours)
        
        override_data = {
            "id": str(uuid.uuid4()),
            "granted_to_user_id": granted_to_user_id,
            "granted_by_user_id": granted_by_user.sub,
            "department": department,
            "justification": justification.strip(),
            "granted_at": datetime.now(timezone.utc).isoformat(),
            "expires_at": expires_at.isoformat(),
            "requires_review": True,
        }
        
        result = self._sb.table("emergency_access_overrides").insert(override_data).execute()
        
        if not result.data:
            raise RuntimeError("Failed to create emergency override")
        
        logger.warning(
            f"Emergency override granted: {granted_by_user.full_name} granted "
            f"{department} access to user {granted_to_user_id} for {duration_hours}h. "
            f"Reason: {justification[:100]}"
        )
        
        return {
            "id": result.data[0]["id"],
            "granted_to_user_id": granted_to_user_id,
            "department": department,
            "expires_at": expires_at.isoformat(),
            "duration_hours": duration_hours,
            "justification": justification,
            "granted_by": granted_by_user.full_name,
        }
    
    def revoke_override(
        self,
        override_id: str,
        revoked_by_user: TokenPayload,
        reason: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Revoke an active emergency override.
        
        Args:
            override_id: UUID of override to revoke
            revoked_by_user: TokenPayload of user revoking (must be CMO or Dept Head)
            reason: Optional reason for revocation
            
        Returns:
            Dict with revocation details
            
        Raises:
            PermissionError: If revoking user lacks permission
            ValueError: If override not found or already revoked
        """
        # Validate revoking user has permission
        if revoked_by_user.role.value not in ["cmo", "dept_head"]:
            raise PermissionError(
                f"Only CMO or Department Heads can revoke emergency overrides. "
                f"Your role: {revoked_by_user.role.value}"
            )
        
        # Check override exists and is active
        override = self._sb.table("emergency_access_overrides").select("*").eq(
            "id", override_id
        ).single().execute()
        
        if not override.data:
            raise ValueError(f"Override {override_id} not found")
        
        if override.data.get("revoked_at"):
            raise ValueError(f"Override {override_id} is already revoked")
        
        # Revoke override
        revocation_data = {
            "revoked_at": datetime.now(timezone.utc).isoformat(),
            "revoked_by_user_id": revoked_by_user.sub,
        }
        
        result = self._sb.table("emergency_access_overrides").update(
            revocation_data
        ).eq("id", override_id).execute()
        
        logger.warning(
            f"Emergency override revoked: {revoked_by_user.full_name} revoked "
            f"override {override_id} for {override.data['department']} department. "
            f"Reason: {reason or 'Not specified'}"
        )
        
        return {
            "id": override_id,
            "revoked_at": revocation_data["revoked_at"],
            "revoked_by": revoked_by_user.full_name,
            "reason": reason,
        }
    
    def check_active_override(
        self,
        user_id: str,
        department: str
    ) -> bool:
        """
        Check if user has an active emergency override for department.
        
        Args:
            user_id: User UUID
            department: Department name
            
        Returns:
            True if active override exists, False otherwise
        """
        try:
            result = self._sb.table("emergency_access_overrides").select("id").eq(
                "granted_to_user_id", user_id
            ).eq(
                "department", department
            ).is_(
                "revoked_at", "null"
            ).gt(
                "expires_at", datetime.now(timezone.utc).isoformat()
            ).execute()
            
            return len(result.data) > 0
        except Exception as e:
            logger.error(f"Error checking emergency override: {e}")
            return False
    
    def list_active_overrides(
        self,
        requesting_user: TokenPayload,
        department: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """
        List all active emergency overrides.
        
        Args:
            requesting_user: User requesting the list (must be CMO or Dept Head)
            department: Optional department filter
            
        Returns:
            List of active overrides
            
        Raises:
            PermissionError: If requesting user lacks permission
        """
        # Validate requesting user has permission
        if requesting_user.role.value not in ["cmo", "dept_head", "board"]:
            raise PermissionError(
                f"Only Board, CMO, or Department Heads can list emergency overrides. "
                f"Your role: {requesting_user.role.value}"
            )
        
        query = self._sb.table("emergency_access_overrides").select(
            "*, granted_to:users!granted_to_user_id(full_name, email, role), "
            "granted_by:users!granted_by_user_id(full_name, role)"
        ).is_(
            "revoked_at", "null"
        ).gt(
            "expires_at", datetime.now(timezone.utc).isoformat()
        )
        
        if department:
            query = query.eq("department", department)
        
        result = query.order("granted_at", desc=True).execute()
        
        return result.data or []
    
    def list_pending_review(
        self,
        requesting_user: TokenPayload
    ) -> List[Dict[str, Any]]:
        """
        List all overrides requiring post-incident review.
        
        Args:
            requesting_user: User requesting the list (must be CMO or Dept Head)
            
        Returns:
            List of overrides pending review
            
        Raises:
            PermissionError: If requesting user lacks permission
        """
        # Validate requesting user has permission
        if requesting_user.role.value not in ["cmo", "dept_head", "board"]:
            raise PermissionError(
                f"Only Board, CMO, or Department Heads can view pending reviews. "
                f"Your role: {requesting_user.role.value}"
            )
        
        # Get expired or revoked overrides that require review
        result = self._sb.table("emergency_access_overrides").select(
            "*, granted_to:users!granted_to_user_id(full_name, email, role), "
            "granted_by:users!granted_by_user_id(full_name, role)"
        ).eq(
            "requires_review", True
        ).is_(
            "reviewed_at", "null"
        ).or_(
            f"expires_at.lt.{datetime.now(timezone.utc).isoformat()},"
            f"revoked_at.not.is.null"
        ).order("granted_at", desc=True).execute()
        
        return result.data or []
    
    def complete_review(
        self,
        override_id: str,
        reviewed_by_user: TokenPayload,
        review_notes: str
    ) -> Dict[str, Any]:
        """
        Complete post-incident review for an override.
        
        Args:
            override_id: UUID of override to review
            reviewed_by_user: User completing review (must be CMO or Dept Head)
            review_notes: Review notes/findings
            
        Returns:
            Dict with review completion details
            
        Raises:
            PermissionError: If reviewing user lacks permission
            ValueError: If override not found or already reviewed
        """
        # Validate reviewing user has permission
        if reviewed_by_user.role.value not in ["cmo", "dept_head", "board"]:
            raise PermissionError(
                f"Only Board, CMO, or Department Heads can complete reviews. "
                f"Your role: {reviewed_by_user.role.value}"
            )
        
        # Validate review notes
        if not review_notes or len(review_notes.strip()) < 10:
            raise ValueError("Review notes must be at least 10 characters")
        
        # Check override exists
        override = self._sb.table("emergency_access_overrides").select("*").eq(
            "id", override_id
        ).single().execute()
        
        if not override.data:
            raise ValueError(f"Override {override_id} not found")
        
        if override.data.get("reviewed_at"):
            raise ValueError(f"Override {override_id} has already been reviewed")
        
        # Complete review
        review_data = {
            "reviewed_at": datetime.now(timezone.utc).isoformat(),
            "reviewed_by_user_id": reviewed_by_user.sub,
            "review_notes": review_notes.strip(),
        }
        
        result = self._sb.table("emergency_access_overrides").update(
            review_data
        ).eq("id", override_id).execute()
        
        logger.info(
            f"Emergency override review completed: {reviewed_by_user.full_name} "
            f"reviewed override {override_id} for {override.data['department']} department"
        )
        
        return {
            "id": override_id,
            "reviewed_at": review_data["reviewed_at"],
            "reviewed_by": reviewed_by_user.full_name,
            "review_notes": review_notes,
        }
    
    def get_override_history(
        self,
        user_id: str,
        requesting_user: TokenPayload
    ) -> List[Dict[str, Any]]:
        """
        Get emergency override history for a user.
        
        Args:
            user_id: User UUID to get history for
            requesting_user: User requesting history (must be CMO, Dept Head, or Board)
            
        Returns:
            List of all overrides for user
            
        Raises:
            PermissionError: If requesting user lacks permission
        """
        # Validate requesting user has permission
        if requesting_user.role.value not in ["cmo", "dept_head", "board"]:
            raise PermissionError(
                f"Only Board, CMO, or Department Heads can view override history. "
                f"Your role: {requesting_user.role.value}"
            )
        
        result = self._sb.table("emergency_access_overrides").select(
            "*, granted_by:users!granted_by_user_id(full_name, role)"
        ).eq(
            "granted_to_user_id", user_id
        ).order("granted_at", desc=True).execute()
        
        return result.data or []


# Global instance
_emergency_manager: Optional[EmergencyOverrideManager] = None


def get_emergency_manager() -> EmergencyOverrideManager:
    """Get or create the global emergency override manager instance"""
    global _emergency_manager
    if _emergency_manager is None:
        _emergency_manager = EmergencyOverrideManager()
    return _emergency_manager
