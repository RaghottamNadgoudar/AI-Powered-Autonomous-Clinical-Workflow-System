"""
Tests for email_service.py — password generation and email delivery.

Email sending tests use mocking to avoid real SMTP calls.
Password generation tests verify cryptographic properties.
"""

import pytest
import re
import string
from unittest.mock import patch, MagicMock


# ── Password Generation Tests ─────────────────────────────────────────────────

def test_generate_secure_password_length():
    from app.services.email_service import generate_secure_password
    pwd = generate_secure_password(12)
    assert len(pwd) == 12


def test_generate_secure_password_custom_length():
    from app.services.email_service import generate_secure_password
    for length in [8, 12, 16, 20]:
        pwd = generate_secure_password(length)
        assert len(pwd) == length


def test_generate_secure_password_has_uppercase():
    from app.services.email_service import generate_secure_password
    pwd = generate_secure_password(12)
    assert any(c in string.ascii_uppercase for c in pwd), "Password must contain uppercase"


def test_generate_secure_password_has_lowercase():
    from app.services.email_service import generate_secure_password
    pwd = generate_secure_password(12)
    assert any(c in string.ascii_lowercase for c in pwd), "Password must contain lowercase"


def test_generate_secure_password_has_digit():
    from app.services.email_service import generate_secure_password
    pwd = generate_secure_password(12)
    assert any(c in string.digits for c in pwd), "Password must contain digit"


def test_generate_secure_password_has_symbol():
    from app.services.email_service import generate_secure_password
    pwd = generate_secure_password(12)
    assert any(c in "!@#$%^&*" for c in pwd), "Password must contain symbol"


def test_generate_secure_password_is_random():
    """Two generated passwords should not be identical (with overwhelming probability)."""
    from app.services.email_service import generate_secure_password
    passwords = {generate_secure_password(12) for _ in range(20)}
    assert len(passwords) > 1, "Passwords should be random, not all identical"


def test_generate_secure_password_no_default_password():
    """Must never generate the old insecure default password."""
    from app.services.email_service import generate_secure_password
    for _ in range(50):
        pwd = generate_secure_password(12)
        assert pwd != "Welcome@1234", "Must not generate the old default password"


# ── Email Sending Tests (mocked SMTP) ─────────────────────────────────────────

@patch("app.services.email_service.smtplib.SMTP_SSL")
def test_send_credentials_email_success(mock_smtp_cls):
    """Email sends successfully when credentials are configured."""
    from app.services.email_service import send_credentials_email

    mock_server = MagicMock()
    mock_smtp_cls.return_value.__enter__ = MagicMock(return_value=mock_server)
    mock_smtp_cls.return_value.__exit__ = MagicMock(return_value=False)

    with patch("app.services.email_service.ssl.create_default_context"):
        with patch("app.config.settings") as mock_settings:
            mock_settings.gmail_address = "hospital@gmail.com"
            mock_settings.gmail_app_password = "test-app-password"
            mock_settings.frontend_url = "http://localhost:3000"

            result = send_credentials_email(
                recipient_email="john.doe@gmail.com",
                full_name="John Doe",
                login_email="john.doe@hospital.com",
                temp_password="SecureP@ss1",
                role="doctor",
                department="icu",
            )

    assert result is True


def test_send_credentials_email_no_config():
    """Returns False gracefully when email credentials are not configured."""
    from app.services.email_service import send_credentials_email

    with patch("app.config.settings") as mock_settings:
        mock_settings.gmail_address = ""
        mock_settings.gmail_app_password = ""
        mock_settings.frontend_url = "http://localhost:3000"

        result = send_credentials_email(
            recipient_email="john.doe@gmail.com",
            full_name="John Doe",
            login_email="john.doe@hospital.com",
            temp_password="SecureP@ss1",
            role="doctor",
            department="icu",
        )

    assert result is False


@patch("app.services.email_service.smtplib.SMTP_SSL")
def test_send_credentials_email_auth_failure(mock_smtp_cls):
    """Returns False on SMTP authentication error."""
    import smtplib
    from app.services.email_service import send_credentials_email

    mock_smtp_cls.return_value.__enter__ = MagicMock(
        side_effect=smtplib.SMTPAuthenticationError(535, b"Auth failed")
    )
    mock_smtp_cls.return_value.__exit__ = MagicMock(return_value=False)

    with patch("app.services.email_service.ssl.create_default_context"):
        with patch("app.config.settings") as mock_settings:
            mock_settings.gmail_address = "hospital@gmail.com"
            mock_settings.gmail_app_password = "wrong-password"
            mock_settings.frontend_url = "http://localhost:3000"

            result = send_credentials_email(
                recipient_email="john.doe@gmail.com",
                full_name="John Doe",
                login_email="john.doe@hospital.com",
                temp_password="SecureP@ss1",
                role="doctor",
                department="icu",
            )

    assert result is False


# ── HR Agent Security Tests ───────────────────────────────────────────────────

def test_hr_agent_no_password_in_response():
    """
    HR Agent must never include a password in its response dict.
    This is the core security property: passwords are emailed, never returned.
    """
    from app.agents.hr_agent import HRAgent, _HR_SESSIONS
    import uuid

    agent = HRAgent()
    sid = str(uuid.uuid4())

    # Simulate a completed session with mocked DB + email
    with patch("app.agents.hr_agent.HRAgent._create_staff_in_db") as mock_create:
        mock_create.return_value = {
            "id": "test-uuid",
            "system_email": "john.doe@hospital.com",
            "full_name": "John Doe",
            "role": "doctor",
            "department": "icu",
            "employee_id": "EMP-ABC123",
            "email_sent": True,
        }

        _HR_SESSIONS[sid] = {
            "stage": "confirm",
            "data": {
                "full_name": "John Doe",
                "personal_email": "john.doe@gmail.com",
                "role": "doctor",
                "department": "icu",
                "allowed_departments": ["icu"],
                "restricted_departments": [],
                "custom_instructions": "",
                "role_type": "standard",
            },
            "created_by": "board-user",
        }

        result = agent.handle({
            "action": "add_staff",
            "user_role": "board",
            "user_id": "board-user",
            "context": {"session_id": sid, "message": "yes"},
        })

    # Verify no password anywhere in the response
    result_str = str(result)
    assert "Welcome@1234" not in result_str, "Old default password must not appear"
    assert "password" not in result_str.lower() or "email_sent" in result_str, \
        "Password value must not be in response"

    # Verify user_created dict does not have a password key
    user_created = result.get("result", {}).get("user_created", {})
    assert "password" not in user_created
    assert "default_password" not in user_created
    assert "temp_password" not in user_created


def test_hr_agent_collects_email_stage():
    """HR Agent must ask for email after collecting name."""
    from app.agents.hr_agent import HRAgent, _HR_SESSIONS, STAGE_COLLECT_EMAIL
    import uuid

    agent = HRAgent()
    sid = str(uuid.uuid4())

    # Start session
    _HR_SESSIONS[sid] = {
        "stage": "collect_name",
        "data": {},
        "created_by": "board-user",
    }

    result = agent.handle({
        "action": "add_staff",
        "user_role": "board",
        "user_id": "board-user",
        "context": {"session_id": sid, "message": "John Doe"},
    })

    assert result["status"] == "conversation"
    assert result["stage"] == STAGE_COLLECT_EMAIL
    assert "email" in result["message"].lower()


def test_hr_agent_validates_email_format():
    """HR Agent must reject invalid email addresses."""
    from app.agents.hr_agent import HRAgent, _HR_SESSIONS, STAGE_COLLECT_EMAIL
    import uuid

    agent = HRAgent()
    sid = str(uuid.uuid4())

    _HR_SESSIONS[sid] = {
        "stage": STAGE_COLLECT_EMAIL,
        "data": {"full_name": "John Doe"},
        "created_by": "board-user",
    }

    # Invalid email
    result = agent.handle({
        "action": "add_staff",
        "user_role": "board",
        "user_id": "board-user",
        "context": {"session_id": sid, "message": "not-an-email"},
    })

    assert result["status"] == "conversation"
    assert result["stage"] == STAGE_COLLECT_EMAIL  # stays on same stage


def test_hr_agent_accepts_valid_email():
    """HR Agent must accept valid email and advance to role stage."""
    from app.agents.hr_agent import HRAgent, _HR_SESSIONS, STAGE_COLLECT_ROLE
    import uuid

    agent = HRAgent()
    sid = str(uuid.uuid4())

    _HR_SESSIONS[sid] = {
        "stage": "collect_email",
        "data": {"full_name": "John Doe"},
        "created_by": "board-user",
    }

    result = agent.handle({
        "action": "add_staff",
        "user_role": "board",
        "user_id": "board-user",
        "context": {"session_id": sid, "message": "john.doe@gmail.com"},
    })

    assert result["status"] == "conversation"
    assert result["stage"] == STAGE_COLLECT_ROLE
