"""
Notifications API — DB-backed notification endpoints.

Endpoints:
  GET  /api/notifications                      → inbox (newest first, limit 50)
  GET  /api/notifications/unread-count         → badge count
  PATCH /api/notifications/{id}/acknowledge    → mark one read
  POST /api/notifications/acknowledge-all      → mark all read
  POST /api/notifications/send                 → send custom notification (saves to DB + optional email)
  GET  /api/notifications/staff-list           → staff list for "send to" dropdown
"""

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from typing import Optional, List

from app.api.routes.auth import get_current_user
from app.models.user import TokenPayload
from app.services import notification_service as ns

router = APIRouter(prefix="/api/notifications", tags=["Notifications"])


# ── Pydantic models ───────────────────────────────────────────────────────────

class NotificationOut(BaseModel):
    id: str
    recipient_id: str
    sender_id: Optional[str] = None
    severity: str
    category: str
    title: str
    description: str
    department: Optional[str] = None
    patient_id: Optional[str] = None
    source_event_id: Optional[str] = None
    acknowledged: bool
    acknowledged_at: Optional[str] = None
    email_sent: bool
    created_at: str


class UnreadCountOut(BaseModel):
    count: int


class AcknowledgeResponse(BaseModel):
    success: bool
    message: str


class StaffEntry(BaseModel):
    id: str
    full_name: str
    role: str
    department: str
    contact_email: Optional[str] = None
    email: Optional[str] = None


class SendNotificationRequest(BaseModel):
    recipient_id: Optional[str] = Field(
        default=None,
        description="Specific user UUID to send to. Mutually exclusive with recipient_department."
    )
    recipient_department: Optional[str] = Field(
        default=None,
        description="Send to all staff in this department (when recipient_id is None)."
    )
    recipient_roles: Optional[List[str]] = Field(
        default=None,
        description="Filter by roles when sending to a department."
    )
    title: str = Field(..., min_length=1, max_length=120)
    message: str = Field(..., min_length=1, max_length=2000)
    severity: str = Field(default="medium")   # low | medium | high | critical
    send_email: bool = Field(default=False, description="Also dispatch email to recipient(s).")


class SendNotificationResponse(BaseModel):
    success: bool
    emails_sent_to: List[str] = []
    recipients_notified: int = 0
    message: str


# ── Endpoints ─────────────────────────────────────────────────────────────────

@router.get("", response_model=List[NotificationOut])
async def get_inbox(
    limit: int = 50,
    current_user: TokenPayload = Depends(get_current_user),
):
    """
    Return the current user's latest notifications (newest first).
    Used to populate the notification bell panel on load.
    """
    rows = ns.get_user_notifications(user_id=current_user.sub, limit=limit)
    return [
        NotificationOut(
            id=r["id"],
            recipient_id=r["recipient_id"],
            sender_id=r.get("sender_id"),
            severity=r.get("severity", "medium"),
            category=r.get("category", "system"),
            title=r.get("title", ""),
            description=r.get("description", ""),
            department=r.get("department"),
            patient_id=r.get("patient_id"),
            source_event_id=r.get("source_event_id"),
            acknowledged=r.get("acknowledged", False),
            acknowledged_at=r.get("acknowledged_at"),
            email_sent=r.get("email_sent", False),
            created_at=r.get("created_at", ""),
        )
        for r in rows
    ]


@router.get("/unread-count", response_model=UnreadCountOut)
async def get_unread_count(
    current_user: TokenPayload = Depends(get_current_user),
):
    """Return the number of unacknowledged notifications for the current user."""
    count = ns.get_unread_count(user_id=current_user.sub)
    return UnreadCountOut(count=count)


@router.patch("/{notification_id}/acknowledge", response_model=AcknowledgeResponse)
async def acknowledge_notification(
    notification_id: str,
    current_user: TokenPayload = Depends(get_current_user),
):
    """Mark a specific notification as acknowledged (read)."""
    ok = ns.acknowledge_notification(
        notification_id=notification_id,
        user_id=current_user.sub,
    )
    if not ok:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Notification not found or does not belong to this user.",
        )
    return AcknowledgeResponse(success=True, message="Notification acknowledged.")


@router.post("/acknowledge-all", response_model=AcknowledgeResponse)
async def acknowledge_all(
    current_user: TokenPayload = Depends(get_current_user),
):
    """Mark all of the current user's notifications as read."""
    ns.acknowledge_all(user_id=current_user.sub)
    return AcknowledgeResponse(success=True, message="All notifications acknowledged.")


@router.get("/staff-list", response_model=List[StaffEntry])
async def get_staff_list(
    department: Optional[str] = None,
    role: Optional[str] = None,
    current_user: TokenPayload = Depends(get_current_user),
):
    """
    Return the list of active staff for the send-notification dropdown.
    Filters by department and/or role if provided.
    """
    roles = [role] if role else None
    if department:
        staff = ns.get_department_staff(department=department, roles=roles)
    else:
        staff = ns.get_all_staff(roles=roles)

    return [
        StaffEntry(
            id=s.get("id", ""),
            full_name=s.get("full_name", "Unknown"),
            role=s.get("role", ""),
            department=s.get("department", ""),
            contact_email=s.get("contact_email"),
            email=s.get("email"),
        )
        for s in staff
    ]


@router.post("/send", response_model=SendNotificationResponse)
async def send_custom_notification(
    request: SendNotificationRequest,
    current_user: TokenPayload = Depends(get_current_user),
):
    """
    Send a custom notification from the current user to another staff member or department.
    - Always saves a DB row (for in-app bell delivery via Supabase Realtime).
    - Optionally dispatches email if send_email=True.
    """
    sender_name = current_user.full_name or "A colleague"
    sender_role = current_user.role.value
    sender_id   = current_user.sub

    emails_sent_to: list[str] = []
    recipients_notified: int = 0

    if request.recipient_id:
        # ── Single recipient ──────────────────────────────────────────────────
        result = ns.notify_one(
            recipient_id=request.recipient_id,
            title=request.title,
            description=request.message,
            severity=request.severity,
            category="custom_message",
            sender_id=sender_id,
            send_email_flag=request.send_email,
            email_subject=f"📬 Message from {sender_name} — {request.title}",
            email_body_lines=[
                f"<strong>Message from {sender_name} ({sender_role.replace('_', ' ').title()}):</strong>",
                f"<blockquote style='border-left:4px solid #6366f1;padding-left:12px;'>{request.message}</blockquote>",
            ],
        )
        if result.get("notif_id"):
            recipients_notified = 1
        if result.get("email_sent"):
            personal_email = ns.get_user_personal_email(request.recipient_id)
            if personal_email:
                emails_sent_to.append(personal_email)

    elif request.recipient_department:
        # ── Department broadcast ──────────────────────────────────────────────
        notified_ids = ns.notify_department(
            department=request.recipient_department,
            title=request.title,
            description=request.message,
            severity=request.severity,
            category="custom_message",
            sender_id=sender_id,
            roles=request.recipient_roles,
            send_email_flag=request.send_email,
            source_event_id_prefix=f"custom-{sender_id}-{request.title[:20]}",
        )
        recipients_notified = len(notified_ids)
        if request.send_email:
            # Collect actual emails sent
            staff_list = ns.get_department_staff(
                department=request.recipient_department,
                roles=request.recipient_roles,
            )
            emails_sent_to = [
                s.get("contact_email") or s.get("email")
                for s in staff_list
                if s.get("id") in notified_ids and (s.get("contact_email") or s.get("email"))
            ]

    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Provide either recipient_id or recipient_department.",
        )

    email_summary = (
        f"Notified {recipients_notified} recipient(s). Email sent to {len(emails_sent_to)}."
        if emails_sent_to
        else f"In-app notification delivered to {recipients_notified} recipient(s)."
    )

    return SendNotificationResponse(
        success=True,
        emails_sent_to=emails_sent_to,
        recipients_notified=recipients_notified,
        message=email_summary,
    )
