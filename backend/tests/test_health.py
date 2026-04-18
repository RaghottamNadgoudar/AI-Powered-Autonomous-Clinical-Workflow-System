"""
Tests for the health check endpoint.
"""

from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


def test_health_endpoint_returns_200():
    """Health endpoint must always return 200."""
    response = client.get("/api/health")
    assert response.status_code == 200


def test_health_shows_model_config():
    """Health endpoint should show which models are configured."""
    response = client.get("/api/health")
    data = response.json()
    assert "models" in data
    assert "high_reasoning" in data["models"]
    assert "low_reasoning" in data["models"]


def test_health_status_is_healthy():
    """Health status field must say 'healthy'."""
    response = client.get("/api/health")
    data = response.json()
    assert data["status"] == "healthy"


def test_root_endpoint():
    """Root endpoint returns system info."""
    response = client.get("/")
    assert response.status_code == 200
    data = response.json()
    assert "system" in data
    assert data["status"] == "operational"
