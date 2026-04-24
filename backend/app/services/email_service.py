"""
Email Service — Secure credential delivery for new staff accounts.

Uses Gmail SMTP with App Password (not regular password).
Credentials are NEVER shown in chat — only emailed to the recipient.

Setup:
  1. Enable 2FA on the Gmail account
  2. Generate an App Password: Google Account → Security → App Passwords
  3. Set GMAIL_ADDRESS and GMAIL_APP_PASSWORD in .env

For production: swap smtplib for SendGrid/AWS SES for reliability + deliverability.
"""

import smtplib
import ssl
import secrets
import string
import logging
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Optional

logger = logging.getLogger(__name__)


def generate_secure_password(length: int = 12) -> str:
    """
    Generate a cryptographically secure random password.
    Guarantees at least one uppercase, lowercase, digit, and symbol.
    Uses secrets module (CSPRNG) — never use random module for passwords.
    """
    uppercase = string.ascii_uppercase
    lowercase = string.ascii_lowercase
    digits = string.digits
    symbols = "!@#$%^&*"
    all_chars = uppercase + lowercase + digits + symbols

    # Guarantee at least one of each required character class
    password = [
        secrets.choice(uppercase),
        secrets.choice(lowercase),
        secrets.choice(digits),
        secrets.choice(symbols),
    ]
    # Fill remaining length with random chars from full set
    password += [secrets.choice(all_chars) for _ in range(length - 4)]

    # Shuffle to avoid predictable positions
    secrets.SystemRandom().shuffle(password)
    return "".join(password)


def send_credentials_email(
    recipient_email: str,
    full_name: str,
    login_email: str,
    temp_password: str,
    role: str,
    department: str,
    frontend_url: Optional[str] = None,
) -> bool:
    """
    Send account credentials to a new staff member via Gmail SMTP.

    Args:
        recipient_email: The Gmail address to send credentials to
        full_name: Staff member's full name
        login_email: Their system login email (e.g. john.doe@hospital.com)
        temp_password: The generated temporary password (plaintext, sent once)
        role: Their assigned role
        department: Their assigned department
        frontend_url: Login URL for the system

    Returns:
        True if email sent successfully, False otherwise
    """
    from app.config import settings

    gmail_address = getattr(settings, "gmail_address", None)
    gmail_app_password = getattr(settings, "gmail_app_password", None)
    login_url = frontend_url or getattr(settings, "frontend_url", "http://localhost:3000")

    if not gmail_address or not gmail_app_password:
        logger.warning(
            "Email credentials not configured (GMAIL_ADDRESS / GMAIL_APP_PASSWORD). "
            "Skipping email delivery."
        )
        return False

    subject = "Your Clinical Workflow System Account Credentials"

    # Plain text fallback
    text_body = f"""
Hi {full_name},

Your account has been created on the Clinical Workflow System.

--- LOGIN CREDENTIALS ---
System Email : {login_email}
Password     : {temp_password}
Login URL    : {login_url}/login
Role         : {role.replace('_', ' ').title()}
Department   : {department.upper()}
-------------------------

IMPORTANT:
- You must change your password on first login.
- Do not share this email or your credentials with anyone.
- If you did not expect this email, contact your IT administrator immediately.

This is an automated message. Do not reply to this email.
Clinical Workflow System — Hospital IT
"""

    # HTML version
    html_body = f"""
<!DOCTYPE html>
<html>
<head>
  <meta charset="UTF-8">
  <style>
    body {{ font-family: Arial, sans-serif; background: #f4f4f4; margin: 0; padding: 20px; }}
    .container {{ max-width: 560px; margin: 0 auto; background: white; border-radius: 8px;
                  box-shadow: 0 2px 8px rgba(0,0,0,0.1); overflow: hidden; }}
    .header {{ background: #1a56db; color: white; padding: 24px 32px; }}
    .header h1 {{ margin: 0; font-size: 20px; }}
    .header p {{ margin: 4px 0 0; font-size: 13px; opacity: 0.85; }}
    .body {{ padding: 32px; }}
    .greeting {{ font-size: 16px; color: #111; margin-bottom: 16px; }}
    .credentials {{ background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 6px;
                    padding: 20px; margin: 20px 0; }}
    .credentials table {{ width: 100%; border-collapse: collapse; }}
    .credentials td {{ padding: 6px 0; font-size: 14px; color: #374151; }}
    .credentials td:first-child {{ font-weight: 600; width: 140px; color: #6b7280; }}
    .credentials .password {{ font-family: monospace; font-size: 16px; color: #1a56db;
                               font-weight: bold; letter-spacing: 1px; }}
    .btn {{ display: inline-block; background: #1a56db; color: white; padding: 12px 24px;
            border-radius: 6px; text-decoration: none; font-size: 14px; font-weight: 600;
            margin: 16px 0; }}
    .warning {{ background: #fffbeb; border: 1px solid #fcd34d; border-radius: 6px;
                padding: 12px 16px; margin-top: 20px; font-size: 13px; color: #92400e; }}
    .footer {{ padding: 16px 32px; background: #f8fafc; font-size: 12px; color: #9ca3af;
               border-top: 1px solid #e5e7eb; }}
  </style>
</head>
<body>
  <div class="container">
    <div class="header">
      <h1>🏥 Clinical Workflow System</h1>
      <p>Your account is ready</p>
    </div>
    <div class="body">
      <p class="greeting">Hi <strong>{full_name}</strong>,</p>
      <p style="color:#374151;font-size:14px;">
        Your staff account has been created. Use the credentials below to log in.
      </p>
      <div class="credentials">
        <table>
          <tr><td>System Email</td><td>{login_email}</td></tr>
          <tr><td>Password</td><td class="password">{temp_password}</td></tr>
          <tr><td>Role</td><td>{role.replace('_', ' ').title()}</td></tr>
          <tr><td>Department</td><td>{department.upper()}</td></tr>
        </table>
      </div>
      <a href="{login_url}/login" class="btn">Login to System →</a>
      <div class="warning">
        ⚠️ <strong>You must change your password on first login.</strong><br>
        Do not share this email or your credentials with anyone.
        If you did not expect this, contact IT immediately.
      </div>
    </div>
    <div class="footer">
      This is an automated message from Clinical Workflow System. Do not reply.
    </div>
  </div>
</body>
</html>
"""

    try:
        msg = MIMEMultipart("alternative")
        msg["Subject"] = subject
        msg["From"] = gmail_address
        msg["To"] = recipient_email

        msg.attach(MIMEText(text_body, "plain"))
        msg.attach(MIMEText(html_body, "html"))

        context = ssl.create_default_context()
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=context) as server:
            server.login(gmail_address, gmail_app_password)
            server.sendmail(gmail_address, recipient_email, msg.as_string())

        logger.info(f"Credentials email sent to {recipient_email} for {full_name}")
        return True

    except smtplib.SMTPAuthenticationError:
        logger.error(
            "Gmail SMTP authentication failed. "
            "Ensure GMAIL_APP_PASSWORD is an App Password (not your regular Gmail password). "
            "Enable 2FA and generate an App Password at: "
            "Google Account → Security → 2-Step Verification → App Passwords"
        )
        return False
    except smtplib.SMTPException as e:
        logger.error(f"SMTP error sending credentials email: {e}")
        return False
    except Exception as e:
        logger.error(f"Unexpected error sending credentials email: {e}")
        return False
