"""
Notification Service — DB-backed + email notification layer.

Design:
  - Writes to 'notifications' table for in-app delivery (high/critical only by default,
    but all severities when explicitly called).
  - Supabase Realtime auto-broadcasts INSERT events → receiver's browser picks it up instantly.
  - Email dispatch uses the existing Gmail SMTP email_service.py.
  - Personal email (contact_email column) is used for outgoing emails.

Key functions:
  save_notification()     — write one DB row (used internally)
  notify_one()            — save DB row for one recipient + optional email
  notify_department()     — fan-out to all dept staff + optional email
  get_user_notifications() — read inbox from DB
  get_unread_count()      — badge count
  acknowledge_notification() — mark one read
  acknowledge_all()       — mark all read for a user

Used by:
  - admission_agent.py   → notify dept doctors on patient admission
  - billing_agent.py     → notify billing staff on new invoice/charge
  - emergency_overrides  → always notify CMO/Board on break-glass
  - /api/notifications   → cross-persona custom messages
"""

import logging
import uuid as _uuid
from datetime import datetime, timezone
from typing import Optional
from app.services.email_service import send_email
from app.services.supabase_client import get_supabase
from app.config import settings

logger = logging.getLogger(__name__)

# ─── Severity rank (for gating) ──────────────────────────────────────────────
SEVERITY_RANK = {"low": 0, "medium": 1, "high": 2, "critical": 3}


# ─── Email HTML template builder ─────────────────────────────────────────────

def _build_notification_email_html(
    title: str,
    body_lines: list[str],
    severity: str = "high",
    action_url: str = "",
) -> str:
    color_map = {
        "critical": "#dc2626",
        "high":     "#ea580c",
        "medium":   "#d97706",
        "low":      "#2563eb",
    }
    header_color = color_map.get(severity, "#2563eb")
    action_btn = ""
    if action_url:
        action_btn = f"""
        <div style="text-align:center;margin:20px 0;">
            <a href="{action_url}" style="display:inline-block;background-color:{header_color};color:white;
               padding:12px 24px;text-decoration:none;border-radius:6px;font-weight:bold;">
               🔗 Open Dashboard
            </a>
        </div>"""
    lines_html = "".join(f"<p style='margin:6px 0;'>{l}</p>" for l in body_lines)
    return f"""<!DOCTYPE html>
<html>
<head><style>
  body{{font-family:Arial,sans-serif;line-height:1.6;color:#333;}}
  .container{{max-width:580px;margin:0 auto;padding:20px;}}
  .header{{background-color:{header_color};color:white;padding:20px;text-align:center;border-radius:8px 8px 0 0;}}
  .content{{background-color:#f9fafb;padding:24px;border:1px solid #e5e7eb;border-radius:0 0 8px 8px;}}
  .footer{{text-align:center;color:#9ca3af;font-size:11px;margin-top:20px;}}
</style></head>
<body>
  <div class="container">
    <div class="header"><h2 style="margin:0;">🏥 {title}</h2></div>
    <div class="content">
      {lines_html}
      {action_btn}
      <p style="font-size:12px;color:#6b7280;margin-top:16px;">
        ⚠️ For patient details, log in to your secure dashboard.
        This email contains no protected health information (PHI).
      </p>
    </div>
    <div class="footer">
      <p>Automated message from the Clinical Workflow System — do not reply.</p>
    </div>
  </div>
</body>
</html>"""


# ─── DB helpers — read-only from existing tables ──────────────────────────────

def get_department_staff(
    department: str,
    roles: Optional[list[str]] = None,
) -> list[dict]:
    """
    Fetch active staff in a department from the existing 'users' table.
    Returns list of dicts with: id, full_name, email (login), contact_email, role, department.
    Personal email is in 'contact_email' column — used for notifications.
    """
    try:
        sb = get_supabase()
        query = (
            sb.table("users")
            .select("id, full_name, email, contact_email, role, department")
            .eq("department", department)
            .eq("is_active", True)
        )
        if roles:
            query = query.in_("role", roles)
        result = query.execute()
        return result.data or []
    except Exception as e:
        logger.error("[NotificationService] get_department_staff error: %s", e)
        return []


def get_all_staff(roles: Optional[list[str]] = None) -> list[dict]:
    """
    Fetch all active staff. Optionally filter by role list.
    Used for the cross-persona send-notification dropdown.
    """
    try:
        sb = get_supabase()
        query = (
            sb.table("users")
            .select("id, full_name, email, contact_email, role, department")
            .eq("is_active", True)
        )
        if roles:
            query = query.in_("role", roles)
        result = query.execute()
        return result.data or []
    except Exception as e:
        logger.error("[NotificationService] get_all_staff error: %s", e)
        return []


def get_user_personal_email(user_id: str) -> Optional[str]:
    """
    Look up a specific user's personal email (contact_email column).
    Falls back to login email if contact_email is absent.
    """
    try:
        sb = get_supabase()
        res = (
            sb.table("users")
            .select("contact_email, email, full_name")
            .eq("id", user_id)
            .execute()
        )
        if res.data:
            row = res.data[0]
            return row.get("contact_email") or row.get("email")
    except Exception as e:
        logger.error("[NotificationService] get_user_personal_email error: %s", e)
    return None


# ─── DB write functions ────────────────────────────────────────────────────────

def save_notification(
    recipient_id: str,
    title: str,
    description: str,
    severity: str = "medium",
    category: str = "system",
    sender_id: Optional[str] = None,
    department: Optional[str] = None,
    patient_id: Optional[str] = None,
    source_event_id: Optional[str] = None,
    email_sent: bool = False,
) -> Optional[str]:
    """
    Write one notification row to the DB.
    Returns the new notification UUID, or None on failure.
    Dedup: if source_event_id is set and a row already exists for this
    (recipient_id, source_event_id) pair, the conflict is silently ignored.
    """
    try:
        sb = get_supabase()
        row = {
            "recipient_id":    recipient_id,
            "sender_id":       sender_id,
            "severity":        severity,
            "category":        category,
            "title":           title,
            "description":     description,
            "department":      department,
            "patient_id":      patient_id,
            "source_event_id": source_event_id,
            "email_sent":      email_sent,
        }
        # Always use plain INSERT. If source_event_id is set and a row already exists
        # for this (recipient_id, source_event_id) pair, Postgres raises 23505 (unique
        # violation) — we catch that and silently return None (dedup hit, not an error).
        res = sb.table("notifications").insert(row).execute()
        return res.data[0].get("id") if res.data else None
    except Exception as e:
        err_str = str(e)
        # 23505 = unique_violation — silent dedup, not a real error
        if "23505" in err_str or "duplicate key" in err_str.lower():
            logger.debug("[NotificationService] save_notification dedup hit for source_event_id=%s", source_event_id)
            return None
        logger.error("[NotificationService] save_notification error: %s", e)
        return None



def notify_one(
    recipient_id: str,
    title: str,
    description: str,
    severity: str = "high",
    category: str = "system",
    sender_id: Optional[str] = None,
    department: Optional[str] = None,
    patient_id: Optional[str] = None,
    source_event_id: Optional[str] = None,
    send_email_flag: bool = False,
    email_subject: Optional[str] = None,
    email_body_lines: Optional[list[str]] = None,
) -> dict:
    """
    Save a notification for one specific recipient + optionally dispatch email.
    Returns {"notif_id": ..., "email_sent": bool}
    """
    notif_id = save_notification(
        recipient_id=recipient_id,
        title=title,
        description=description,
        severity=severity,
        category=category,
        sender_id=sender_id,
        department=department,
        patient_id=patient_id,
        source_event_id=source_event_id,
        email_sent=False,
    )
    email_sent = False
    if send_email_flag:
        personal_email = get_user_personal_email(recipient_id)
        if personal_email:
            frontend_url = getattr(settings, "frontend_url", "http://localhost:3000")
            html = _build_notification_email_html(
                title=email_subject or title,
                body_lines=email_body_lines or [description],
                severity=severity,
                action_url=frontend_url,
            )
            ok = send_email(
                to_email=personal_email,
                subject=email_subject or f"🔔 {title}",
                body_text=description,
                body_html=html,
            )
            if ok:
                email_sent = True
                # Update DB row to mark email_sent = true
                if notif_id:
                    try:
                        sb = get_supabase()
                        sb.table("notifications").update({"email_sent": True}).eq("id", notif_id).execute()
                    except Exception:
                        pass
    return {"notif_id": notif_id, "email_sent": email_sent}


def notify_department(
    department: str,
    title: str,
    description: str,
    severity: str = "high",
    category: str = "system",
    sender_id: Optional[str] = None,
    patient_id: Optional[str] = None,
    source_event_id_prefix: Optional[str] = None,
    roles: Optional[list[str]] = None,
    send_email_flag: bool = False,
) -> list[str]:
    """
    Fan-out notification to ALL active staff in a department.
    Optionally also emails them.
    Returns list of recipient_ids that got a DB row inserted.
    """
    staff = get_department_staff(department=department, roles=roles)
    if not staff:
        logger.info("[NotificationService] notify_department: no staff found in '%s'", department)
        return []

    notified = []
    for member in staff:
        mid = member.get("id")
        if not mid:
            continue
        # Build a per-recipient dedup key so retries don't double-notify
        src_evt_id = f"{source_event_id_prefix}:{mid}" if source_event_id_prefix else None
        notif_id = save_notification(
            recipient_id=mid,
            title=title,
            description=description,
            severity=severity,
            category=category,
            sender_id=sender_id,
            department=department,
            patient_id=patient_id,
            source_event_id=src_evt_id,
        )
        if notif_id:
            notified.append(mid)
        # Optional email
        if send_email_flag:
            personal_email = member.get("contact_email") or member.get("email")
            if personal_email:
                frontend_url = getattr(settings, "frontend_url", "http://localhost:3000")
                html = _build_notification_email_html(
                    title=title,
                    body_lines=[description],
                    severity=severity,
                    action_url=frontend_url,
                )
                send_email(
                    to_email=personal_email,
                    subject=f"🔔 {title}",
                    body_text=description,
                    body_html=html,
                )
    logger.info(
        "[NotificationService] notify_department '%s': %d notified (category=%s, severity=%s)",
        department, len(notified), category, severity,
    )
    return notified


# ─── DB read / acknowledge functions ──────────────────────────────────────────

def get_user_notifications(user_id: str, limit: int = 50) -> list[dict]:
    """
    Fetch the latest `limit` notifications for a user (newest first).
    """
    try:
        sb = get_supabase()
        res = (
            sb.table("notifications")
            .select("*")
            .eq("recipient_id", user_id)
            .order("created_at", desc=True)
            .limit(limit)
            .execute()
        )
        return res.data or []
    except Exception as e:
        logger.error("[NotificationService] get_user_notifications error: %s", e)
        return []


def get_unread_count(user_id: str) -> int:
    """
    Return count of unacknowledged notifications for a user.
    """
    try:
        sb = get_supabase()
        res = (
            sb.table("notifications")
            .select("id", count="exact")
            .eq("recipient_id", user_id)
            .eq("acknowledged", False)
            .execute()
        )
        return res.count or 0
    except Exception as e:
        logger.error("[NotificationService] get_unread_count error: %s", e)
        return 0


def acknowledge_notification(notification_id: str, user_id: str) -> bool:
    """
    Mark one notification as acknowledged (only if it belongs to this user).
    """
    try:
        sb = get_supabase()
        sb.table("notifications").update({
            "acknowledged": True,
            "acknowledged_at": datetime.now(timezone.utc).isoformat(),
        }).eq("id", notification_id).eq("recipient_id", user_id).execute()
        return True
    except Exception as e:
        logger.error("[NotificationService] acknowledge_notification error: %s", e)
        return False


def acknowledge_all(user_id: str) -> int:
    """
    Mark ALL unacknowledged notifications for a user as read.
    Returns number of rows updated (approximate).
    """
    try:
        sb = get_supabase()
        sb.table("notifications").update({
            "acknowledged": True,
            "acknowledged_at": datetime.now(timezone.utc).isoformat(),
        }).eq("recipient_id", user_id).eq("acknowledged", False).execute()
        return 1  # Supabase Python client doesn't return exact count from UPDATE
    except Exception as e:
        logger.error("[NotificationService] acknowledge_all error: %s", e)
        return 0


# ─── High-level email dispatchers (existing, kept for backwards compat) ───────

def send_admission_email(
    admission_id: str,
    patient_name: str,
    department: str,
    acuity_score: int,
    chief_complaint: str,
    recipient_emails: list[str],
    admitted_by_role: str = "staff",
) -> list[str]:
    """
    Send admission notification emails to selected doctors/nurses.

    HIPAA note: Email does NOT include patient ID or full PHI.
    Only department, acuity level, and a login link are included.

    Returns list of emails that were successfully sent.
    """
    frontend_url = getattr(settings, "frontend_url", "http://localhost:3000")
    subject = f"🏥 New Patient Admission Alert — {department.upper()}"

    body_lines = [
        f"<strong>A new patient has been admitted to {department.upper()}.</strong>",
        f"Admission ID  : <code>{admission_id}</code>",
        f"Acuity Level  : <strong>{acuity_score}/10</strong>",
        f"Admitted by   : {admitted_by_role}",
        "<em>Log in to the dashboard to view full patient details and assign care.</em>",
    ]
    body_text = (
        f"New patient admission in {department.upper()}.\n"
        f"Admission ID: {admission_id}\n"
        f"Acuity Level: {acuity_score}/10\n"
        f"Admitted by: {admitted_by_role}\n"
        f"Log in to view full details: {frontend_url}"
    )
    html_body = _build_notification_email_html(
        title=subject,
        body_lines=body_lines,
        severity="critical" if acuity_score >= 8 else "high",
        action_url=frontend_url,
    )

    sent_to = []
    for email in recipient_emails:
        if not email:
            continue
        ok = send_email(
            to_email=email,
            subject=subject,
            body_text=body_text,
            body_html=html_body,
        )
        if ok:
            sent_to.append(email)
            logger.info("[NotificationService] Admission email sent to %s", email)
        else:
            logger.warning("[NotificationService] Failed to send admission email to %s", email)

    return sent_to


def send_billing_notification_email(
    invoice_id: str,
    encounter_id: str,
    patient_id: str,
    total_amount: float,
    recipient_emails: list[str],
) -> list[str]:
    """
    Notify billing staff when a new invoice is generated.
    No PHI included — only invoice/encounter IDs and total.
    """
    frontend_url = getattr(settings, "frontend_url", "http://localhost:3000")
    subject = f"💰 New Invoice Generated — {invoice_id}"

    body_lines = [
        f"<strong>A new billing invoice has been generated.</strong>",
        f"Invoice ID    : <code>{invoice_id}</code>",
        f"Encounter     : <code>{encounter_id}</code>",
        f"Total Amount  : <strong>₹{total_amount:,.2f}</strong>",
        "<em>Log in to the Finance dashboard to review and process this invoice.</em>",
    ]
    body_text = (
        f"New invoice generated.\n"
        f"Invoice ID: {invoice_id}\n"
        f"Encounter: {encounter_id}\n"
        f"Total: ₹{total_amount:,.2f}\n"
        f"Log in: {frontend_url}"
    )
    html_body = _build_notification_email_html(
        title=subject,
        body_lines=body_lines,
        severity="medium",
        action_url=f"{frontend_url}/finance",
    )

    sent_to = []
    for email in recipient_emails:
        if not email:
            continue
        ok = send_email(
            to_email=email,
            subject=subject,
            body_text=body_text,
            body_html=html_body,
        )
        if ok:
            sent_to.append(email)
    return sent_to


def send_custom_message_email(
    sender_name: str,
    sender_role: str,
    recipient_email: str,
    recipient_name: str,
    title: str,
    message: str,
    severity: str = "medium",
) -> bool:
    """
    Send a custom cross-persona notification email.
    Used when any persona sends a manual notification to another.
    """
    frontend_url = getattr(settings, "frontend_url", "http://localhost:3000")
    subject = f"📬 Message from {sender_name} ({sender_role.title()}) — {title}"

    body_lines = [
        f"<strong>You have a new message from {sender_name} ({sender_role.replace('_', ' ').title()}).</strong>",
        f"<blockquote style='border-left:4px solid #6366f1;padding-left:12px;margin:12px 0;color:#374151;'>"
        f"{message}</blockquote>",
        "<em>Log in to your dashboard to respond or take action.</em>",
    ]
    body_text = (
        f"Message from {sender_name} ({sender_role}):\n\n"
        f"{message}\n\n"
        f"Log in: {frontend_url}"
    )
    html_body = _build_notification_email_html(
        title=f"Message from {sender_name}",
        body_lines=body_lines,
        severity=severity,
        action_url=frontend_url,
    )

    return send_email(
        to_email=recipient_email,
        subject=subject,
        body_text=body_text,
        body_html=html_body,
    )


def send_emergency_override_email(
    override_id: str,
    granted_to_name: str,
    granted_to_dept: str,
    granted_by_name: str,
    justification: str,
    duration_hours: int,
) -> list[str]:
    """
    ALWAYS send email to CMO + Board members when break-glass override is activated.
    This is mandatory — no opt-in.
    """
    frontend_url = getattr(settings, "frontend_url", "http://localhost:3000")

    # Fetch all CMO + Board personal emails
    authority_staff = get_all_staff(roles=["cmo", "board"])
    authority_emails = [
        s.get("contact_email") or s.get("email")
        for s in authority_staff
        if s.get("contact_email") or s.get("email")
    ]

    if not authority_emails:
        logger.warning("[NotificationService] No CMO/Board emails found for override alert.")
        return []

    subject = f"🚨 EMERGENCY OVERRIDE ACTIVATED — Review Required [{override_id}]"
    body_lines = [
        "<strong style='color:#dc2626;'>⚠️ An emergency break-glass override has been activated.</strong>",
        f"Override ID     : <code>{override_id}</code>",
        f"Granted To      : {granted_to_name} ({granted_to_dept.upper()})",
        f"Granted By      : {granted_by_name}",
        f"Duration        : {duration_hours} hours",
        f"Justification   : <em>{justification}</em>",
        "<strong>Mandatory review is required. Log in to complete the post-incident review.</strong>",
    ]
    body_text = (
        f"EMERGENCY OVERRIDE ACTIVATED\n"
        f"Override ID: {override_id}\n"
        f"Granted To: {granted_to_name} ({granted_to_dept})\n"
        f"Granted By: {granted_by_name}\n"
        f"Duration: {duration_hours} hours\n"
        f"Justification: {justification}\n"
        f"Log in for mandatory review: {frontend_url}"
    )
    html_body = _build_notification_email_html(
        title="Emergency Override Activated — Review Required",
        body_lines=body_lines,
        severity="critical",
        action_url=f"{frontend_url}/compliance",
    )

    sent_to = []
    for email in authority_emails:
        ok = send_email(
            to_email=email,
            subject=subject,
            body_text=body_text,
            body_html=html_body,
        )
        if ok:
            sent_to.append(email)
            logger.info("[NotificationService] Override alert sent to %s", email)

    return sent_to
