"""
Email Service — Send emails via Gmail SMTP.

Used for:
- Sending new user credentials
- Password reset links
- System notifications
"""

import smtplib
import logging
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from typing import Optional

logger = logging.getLogger(__name__)


def send_email(
    to_email: str,
    subject: str,
    body_text: str,
    body_html: Optional[str] = None,
) -> bool:
    """
    Send an email via Gmail SMTP.
    
    Args:
        to_email: Recipient email address
        subject: Email subject
        body_text: Plain text email body
        body_html: Optional HTML email body
        
    Returns:
        True if email sent successfully, False otherwise
    """
    from app.config import settings
    
    # Check if Gmail is configured
    if not settings.gmail_address or not settings.gmail_app_password:
        logger.warning("Gmail not configured - email not sent")
        return False
    
    try:
        # Create message
        msg = MIMEMultipart('alternative')
        msg['From'] = settings.gmail_address
        msg['To'] = to_email
        msg['Subject'] = subject
        
        # Attach plain text
        part1 = MIMEText(body_text, 'plain')
        msg.attach(part1)
        
        # Attach HTML if provided
        if body_html:
            part2 = MIMEText(body_html, 'html')
            msg.attach(part2)
        
        # Connect to Gmail SMTP
        with smtplib.SMTP_SSL('smtp.gmail.com', 465) as server:
            server.login(settings.gmail_address, settings.gmail_app_password)
            server.send_message(msg)
        
        logger.info(f"Email sent successfully to {to_email}")
        return True
        
    except Exception as e:
        logger.error(f"Failed to send email to {to_email}: {e}")
        return False


def send_new_user_credentials(
    to_email: str,
    full_name: str,
    role: str,
    department: str,
    employee_id: str,
    temporary_password: str,
    login_email: str | None = None,  # hospital-branded login email (may differ from to_email)
) -> bool:
    """
    Send new user credentials via email.
    
    Args:
        to_email: User's email address
        full_name: User's full name
        role: User's role
        department: User's department
        employee_id: User's employee ID
        temporary_password: Temporary password (must be changed on first login)
        
    Returns:
        True if email sent successfully, False otherwise
    """
    from app.config import settings
    
    subject = "Welcome to Clinical Workflow System - Your Account Credentials"
    
    # Use the provided login email, or fall back to to_email if not set
    effective_login_email = login_email if login_email else to_email

    # Plain text version
    body_text = f"""
Welcome to the Clinical Workflow System!

Your account has been created with the following details:

Name: {full_name}
Employee ID: {employee_id}
Role: {role}
Department: {department}

LOGIN CREDENTIALS:
Login Email (use this to sign in): {effective_login_email}
Temporary Password: {temporary_password}

IMPORTANT SECURITY NOTICE:
⚠️ You MUST change your password on first login for security reasons.
⚠️ Do not share your password with anyone.
⚠️ If you did not request this account, please contact your administrator immediately.

To access the system, visit:
{settings.frontend_url}

If you have any questions, please contact your department administrator.

---
This is an automated message from the Clinical Workflow System.
Please do not reply to this email.
"""
    
    # HTML version
    body_html = f"""
<!DOCTYPE html>
<html>
<head>
    <style>
        body {{ font-family: Arial, sans-serif; line-height: 1.6; color: #333; }}
        .container {{ max-width: 600px; margin: 0 auto; padding: 20px; }}
        .header {{ background-color: #2563eb; color: white; padding: 20px; text-align: center; border-radius: 8px 8px 0 0; }}
        .content {{ background-color: #f9fafb; padding: 30px; border: 1px solid #e5e7eb; }}
        .credentials {{ background-color: white; padding: 20px; border-radius: 8px; margin: 20px 0; border-left: 4px solid #2563eb; }}
        .warning {{ background-color: #fef3c7; border-left: 4px solid #f59e0b; padding: 15px; margin: 20px 0; border-radius: 4px; }}
        .button {{ display: inline-block; background-color: #2563eb; color: white; padding: 12px 24px; text-decoration: none; border-radius: 6px; margin: 20px 0; }}
        .footer {{ text-align: center; color: #6b7280; font-size: 12px; margin-top: 30px; padding-top: 20px; border-top: 1px solid #e5e7eb; }}
        .label {{ font-weight: bold; color: #4b5563; }}
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <h1>🏥 Welcome to Clinical Workflow System</h1>
        </div>
        <div class="content">
            <p>Hello <strong>{full_name}</strong>,</p>
            
            <p>Your account has been successfully created. Below are your login credentials:</p>
            
            <div class="credentials">
                <p><span class="label">Name:</span> {full_name}</p>
                <p><span class="label">Employee ID:</span> {employee_id}</p>
                <p><span class="label">Role:</span> {role}</p>
                <p><span class="label">Department:</span> {department}</p>
                <hr style="margin: 15px 0; border: none; border-top: 1px solid #e5e7eb;">
                <p><span class="label">Login Email:</span> <code style="background-color: #f3f4f6; padding: 4px 8px; border-radius: 4px; font-family: monospace;">{effective_login_email}</code></p>
                <p><span class="label">Temporary Password:</span> <code style="background-color: #f3f4f6; padding: 4px 8px; border-radius: 4px; font-family: monospace;">{temporary_password}</code></p>
            </div>
            
            <div class="warning">
                <p style="margin: 0;"><strong>⚠️ IMPORTANT SECURITY NOTICE:</strong></p>
                <ul style="margin: 10px 0 0 0; padding-left: 20px;">
                    <li>You <strong>MUST</strong> change your password on first login</li>
                    <li>Never share your password with anyone</li>
                    <li>If you didn't request this account, contact your administrator immediately</li>
                </ul>
            </div>
            
            <div style="text-align: center;">
                <a href="{settings.frontend_url}" class="button">Access System</a>
            </div>
            
            <p>If you have any questions, please contact your department administrator.</p>
        </div>
        <div class="footer">
            <p>This is an automated message from the Clinical Workflow System.</p>
            <p>Please do not reply to this email.</p>
        </div>
    </div>
</body>
</html>
"""
    
    return send_email(to_email, subject, body_text, body_html)


def send_password_reset(
    to_email: str,
    full_name: str,
    reset_token: str,
) -> bool:
    """
    Send password reset link via email.
    
    Args:
        to_email: User's email address
        full_name: User's full name
        reset_token: Password reset token
        
    Returns:
        True if email sent successfully, False otherwise
    """
    from app.config import settings
    
    reset_url = f"{settings.frontend_url}/reset-password?token={reset_token}"
    
    subject = "Password Reset Request - Clinical Workflow System"
    
    body_text = f"""
Hello {full_name},

We received a request to reset your password for the Clinical Workflow System.

To reset your password, click the link below:
{reset_url}

This link will expire in 1 hour for security reasons.

If you did not request a password reset, please ignore this email and contact your administrator if you have concerns.

---
This is an automated message from the Clinical Workflow System.
Please do not reply to this email.
"""
    
    body_html = f"""
<!DOCTYPE html>
<html>
<head>
    <style>
        body {{ font-family: Arial, sans-serif; line-height: 1.6; color: #333; }}
        .container {{ max-width: 600px; margin: 0 auto; padding: 20px; }}
        .header {{ background-color: #dc2626; color: white; padding: 20px; text-align: center; border-radius: 8px 8px 0 0; }}
        .content {{ background-color: #f9fafb; padding: 30px; border: 1px solid #e5e7eb; }}
        .button {{ display: inline-block; background-color: #dc2626; color: white; padding: 12px 24px; text-decoration: none; border-radius: 6px; margin: 20px 0; }}
        .footer {{ text-align: center; color: #6b7280; font-size: 12px; margin-top: 30px; padding-top: 20px; border-top: 1px solid #e5e7eb; }}
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <h1>🔒 Password Reset Request</h1>
        </div>
        <div class="content">
            <p>Hello <strong>{full_name}</strong>,</p>
            
            <p>We received a request to reset your password for the Clinical Workflow System.</p>
            
            <div style="text-align: center;">
                <a href="{reset_url}" class="button">Reset Password</a>
            </div>
            
            <p><strong>This link will expire in 1 hour</strong> for security reasons.</p>
            
            <p>If you did not request a password reset, please ignore this email and contact your administrator if you have concerns.</p>
        </div>
        <div class="footer">
            <p>This is an automated message from the Clinical Workflow System.</p>
            <p>Please do not reply to this email.</p>
        </div>
    </div>
</body>
</html>
"""
    
    return send_email(to_email, subject, body_text, body_html)
