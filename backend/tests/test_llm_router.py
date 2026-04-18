"""
Tests for the Intent Router and LLM complexity scoring.
Uses mocking to avoid real API calls during tests.
"""

import pytest
from unittest.mock import AsyncMock, patch
from app.core.llm.router import IntentRouter
from app.core.llm.base_client import LLMResponse


# ── Complexity Scoring Tests ─────────────────────────────────────────────────

def test_high_complexity_clinical_query():
    """Clinical diagnosis queries should score high complexity."""
    router = IntentRouter()
    query = "Analyze the patient's risk for sepsis given these vitals"
    score = router.score_complexity(query)
    assert score >= 0.6, f"Expected high score, got {score}"


def test_low_complexity_status_query():
    """Simple status lookups should score low complexity."""
    router = IntentRouter()
    query = "Show me the list of available beds"
    score = router.score_complexity(query)
    assert score < 0.6, f"Expected low score, got {score}"


def test_emergency_routes_to_high_reasoning():
    """Emergency queries must go to the high reasoning model."""
    router = IntentRouter()
    classification = router.classify_intent(
        "Patient is in critical condition, emergency escalation needed"
    )
    assert classification["tier"] == "high_reasoning"


def test_schedule_query_routes_to_low_reasoning():
    """Schedule lookups must go to the cheap fast model."""
    router = IntentRouter()
    classification = router.classify_intent(
        "When is the next available appointment slot?"
    )
    assert classification["tier"] == "low_reasoning"


def test_complexity_score_is_float_between_0_and_1():
    """Score must always be in valid range."""
    router = IntentRouter()
    queries = [
        "hello",
        "diagnose this complex multi-step medication interaction",
        "list all staff",
        "predict patient mortality risk with anomaly detection",
    ]
    for q in queries:
        score = router.score_complexity(q)
        assert 0.0 <= score <= 1.0, f"Score out of range for: {q}"


def test_classify_returns_required_fields():
    """Classification result must have all required keys."""
    router = IntentRouter()
    result = router.classify_intent("show patient status")
    assert "tier" in result
    assert "model" in result
    assert "complexity_score" in result
    assert "reason" in result


# ── Routing Tests (with mocked API) ─────────────────────────────────────────

@pytest.mark.asyncio
async def test_route_query_calls_low_model_for_simple_query():
    """Simple queries should call the low-reasoning model."""
    router = IntentRouter()

    mock_response = LLMResponse(
        content="Here are the available beds: ...",
        model="google/gemini-2.0-flash-lite-001",
        tier="low_reasoning",
        latency_ms=150.0,
    )

    mock_client = AsyncMock()
    mock_client.chat = AsyncMock(return_value=mock_response)
    mock_client.get_system_prompt = lambda: "system prompt"
    mock_client.tier = "low_reasoning"

    router.low_reasoning_client = mock_client
    router.high_reasoning_client = AsyncMock()
    router._initialized = True

    response = await router.route_query("show me available beds")

    mock_client.chat.assert_called_once()
    assert response.tier == "low_reasoning"


@pytest.mark.asyncio
async def test_route_query_calls_high_model_for_complex_query():
    """Complex clinical queries should call the high-reasoning model."""
    router = IntentRouter()

    mock_response = LLMResponse(
        content="Based on the clinical analysis...",
        model="deepseek/deepseek-r1",
        tier="high_reasoning",
        latency_ms=3200.0,
    )

    mock_client = AsyncMock()
    mock_client.chat = AsyncMock(return_value=mock_response)
    mock_client.get_system_prompt = lambda: "system prompt"
    mock_client.tier = "high_reasoning"

    router.high_reasoning_client = mock_client
    router.low_reasoning_client = AsyncMock()
    router._initialized = True

    response = await router.route_query(
        "analyze risk assessment for sepsis diagnosis in ICU patient"
    )

    mock_client.chat.assert_called_once()
    assert response.tier == "high_reasoning"


@pytest.mark.asyncio
async def test_force_tier_overrides_routing():
    """force_tier parameter should override automatic routing."""
    router = IntentRouter()

    mock_response = LLMResponse(
        content="Forced to low reasoning.",
        model="google/gemini-2.0-flash-lite-001",
        tier="low_reasoning",
        latency_ms=100.0,
    )

    mock_client = AsyncMock()
    mock_client.chat = AsyncMock(return_value=mock_response)
    mock_client.get_system_prompt = lambda: "system prompt"
    mock_client.tier = "low_reasoning"

    router.low_reasoning_client = mock_client
    router.high_reasoning_client = AsyncMock()
    router._initialized = True

    # This query would normally go to high reasoning
    response = await router.route_query(
        "diagnose sepsis risk",
        force_tier="low_reasoning"
    )

    mock_client.chat.assert_called_once()


@pytest.mark.asyncio
async def test_no_clients_raises_error():
    """Router must raise RuntimeError if no clients are configured."""
    router = IntentRouter()
    router._initialized = True
    router.high_reasoning_client = None
    router.low_reasoning_client = None

    with pytest.raises(RuntimeError, match="No LLM clients configured"):
        await router.route_query("test query")
