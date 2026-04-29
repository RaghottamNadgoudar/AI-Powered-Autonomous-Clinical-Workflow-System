"""
Tests for Auth — login, JWT validation, and RBAC.
"""

import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.core.auth.jwt_handler import create_access_token, decode_token, hash_password
from app.core.auth.rbac import HospitalRole, Department, has_permission, can_access_department

client = TestClient(app)


# ── RBAC Unit Tests ────────────────────────────────────────────────────────────

def test_cmo_has_all_departments_access():
    """CMO can access any department (vertical visibility)."""
    assert can_access_department(HospitalRole.CMO, "general", "icu") is True
    assert can_access_department(HospitalRole.CMO, "general", "pharmacy") is True


def test_board_has_all_departments_access():
    """Board can access any department."""
    assert can_access_department(HospitalRole.BOARD, "general", "icu") is True


def test_doctor_locked_to_own_department():
    """Doctor can only access their own department (horizontal isolation)."""
    assert can_access_department(HospitalRole.DOCTOR, "icu", "icu") is True
    assert can_access_department(HospitalRole.DOCTOR, "icu", "pharmacy") is False


def test_nurse_locked_to_own_department():
    """Nurse cannot access another department's data."""
    assert can_access_department(HospitalRole.NURSE, "icu", "surgery") is False


def test_cmo_has_escalation_permission():
    """CMO must have the escalation override permission."""
    assert has_permission(HospitalRole.CMO, "write:escalation_override") is True


def test_nurse_cannot_override_escalation():
    """Nurse should not have escalation override permission."""
    assert has_permission(HospitalRole.NURSE, "write:escalation_override") is False


def test_admin_has_no_clinical_data_access():
    """Admin must not be able to read clinical patient data."""
    assert has_permission(HospitalRole.ADMIN, "read:own_patients") is False


def test_doctor_can_write_medication_orders():
    assert has_permission(HospitalRole.DOCTOR, "write:medication_order") is True


# ── JWT Tests ──────────────────────────────────────────────────────────────────

def test_create_and_decode_token():
    """Token created should decode to correct identity."""
    token = create_access_token(
        user_id="u-test-01",
        email="test@hospital.com",
        role=HospitalRole.DOCTOR,
        department=Department.ICU,
        full_name="Dr. Test",
    )
    payload = decode_token(token)
    assert payload.sub == "u-test-01"
    assert payload.role == HospitalRole.DOCTOR
    assert payload.department == Department.ICU


def test_invalid_token_raises_error():
    """Tampered or random token must raise InvalidTokenError."""
    import jwt
    with pytest.raises(jwt.InvalidTokenError):
        decode_token("this.is.not.a.valid.jwt")


def test_password_hashing_is_deterministic():
    """bcrypt hashes are salted — same password verifies correctly but produces different hashes."""
    from app.core.auth.jwt_handler import verify_password
    h1 = hash_password("MyPassword123")
    h2 = hash_password("MyPassword123")
    # Hashes differ (bcrypt salting) but both verify correctly
    assert verify_password("MyPassword123", h1)
    assert verify_password("MyPassword123", h2)


def test_different_passwords_have_different_hashes():
    h1 = hash_password("Password1")
    h2 = hash_password("Password2")
    assert h1 != h2


# ── Login API Tests ────────────────────────────────────────────────────────────

def test_login_with_valid_cmo_credentials():
    """CMO should be able to login with seeded credentials."""
    response = client.post("/api/auth/login", json={
        "email": "cmo@hospital.com",
        "password": "CMO@1234",
    })
    assert response.status_code == 200
    data = response.json()
    assert "access_token" in data
    assert data["user"]["role"] == "cmo"


def test_login_with_valid_doctor_credentials():
    response = client.post("/api/auth/login", json={
        "email": "doctor@hospital.com",
        "password": "Doctor@1234",
    })
    assert response.status_code == 200
    assert response.json()["user"]["role"] == "doctor"


def test_login_with_wrong_password_returns_401():
    response = client.post("/api/auth/login", json={
        "email": "cmo@hospital.com",
        "password": "WrongPassword",
    })
    assert response.status_code == 401


def test_login_with_unknown_email_returns_401():
    response = client.post("/api/auth/login", json={
        "email": "nobody@hospital.com",
        "password": "SomePass@1234",
    })
    assert response.status_code == 401


def test_protected_route_requires_token():
    """Calling /auth/me without token must return 403."""
    response = client.get("/api/auth/me")
    assert response.status_code == 403


def test_protected_route_works_with_valid_token():
    """Calling /auth/me with a valid token returns user profile."""
    login = client.post("/api/auth/login", json={
        "email": "nurse@hospital.com",
        "password": "Nurse@1234",
    })
    token = login.json()["access_token"]
    response = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    assert response.json()["role"] == "nurse"


def test_verify_endpoint_returns_valid_true():
    login = client.post("/api/auth/login", json={
        "email": "admin@hospital.com",
        "password": "Admin@1234",
    })
    token = login.json()["access_token"]
    response = client.get("/api/auth/verify", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    assert response.json()["valid"] is True
