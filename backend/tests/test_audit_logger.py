"""
Tests for the Audit Logger — verifies hash chaining and data integrity.
Uses a mock Supabase client to avoid real DB calls.
"""

import pytest
import hashlib
import json
from unittest.mock import AsyncMock, MagicMock, patch
from app.services.audit_logger import AuditLogger
from app.models.audit import AuditLogCreate, EventType


def make_mock_supabase(last_hash="GENESIS"):
    """Create a mock Supabase client for testing."""
    mock_result = MagicMock()
    mock_result.data = [{"entry_hash": last_hash}] if last_hash != "GENESIS" else []

    mock_insert_result = MagicMock()
    mock_insert_result.data = [{"id": "test-uuid-1234"}]

    mock_table = MagicMock()
    mock_table.select.return_value.order.return_value.limit.return_value.execute.return_value = mock_result
    mock_table.insert.return_value.execute.return_value = mock_insert_result

    mock_client = MagicMock()
    mock_client.table.return_value = mock_table
    return mock_client


# ── Hash Chain Tests ──────────────────────────────────────────────────────────

def test_compute_hash_is_deterministic():
    """Same inputs must always produce the same hash."""
    logger = AuditLogger()
    record = {
        "event_type": "LLM_CALL",
        "action": "test action",
        "actor_id": "system",
        "timestamp": "2026-01-01T00:00:00Z"
    }
    hash1 = logger._compute_hash(record, "GENESIS")
    hash2 = logger._compute_hash(record, "GENESIS")
    assert hash1 == hash2


def test_different_actions_produce_different_hashes():
    """Different actions must produce different hashes."""
    logger = AuditLogger()
    record1 = {"event_type": "LLM_CALL", "action": "action A", "actor_id": "u1", "timestamp": "t"}
    record2 = {"event_type": "LLM_CALL", "action": "action B", "actor_id": "u1", "timestamp": "t"}
    hash1 = logger._compute_hash(record1, "GENESIS")
    hash2 = logger._compute_hash(record2, "GENESIS")
    assert hash1 != hash2


def test_different_previous_hash_changes_entry_hash():
    """Changing previous_hash must change the entry hash (chain property)."""
    logger = AuditLogger()
    record = {"event_type": "LLM_CALL", "action": "test", "actor_id": "u1", "timestamp": "t"}
    hash_a = logger._compute_hash(record, "HASH_A")
    hash_b = logger._compute_hash(record, "HASH_B")
    assert hash_a != hash_b


def test_hash_is_sha256_hex_string():
    """Hash must be a valid 64-character hex string (SHA-256)."""
    logger = AuditLogger()
    record = {"event_type": "TEST", "action": "test", "actor_id": "u1", "timestamp": "t"}
    h = logger._compute_hash(record, "GENESIS")
    assert len(h) == 64
    assert all(c in "0123456789abcdef" for c in h)


# ── Write Tests ───────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_log_entry_returns_id_on_success():
    """Successful log write must return the new entry ID."""
    logger = AuditLogger()
    logger._client = make_mock_supabase()

    entry_id = await logger.log(AuditLogCreate(
        event_type=EventType.LLM_CALL,
        action="Called DeepSeek-R1 for diagnosis support",
        model_used="deepseek/deepseek-r1",
        model_tier="high_reasoning",
        latency_ms=2300.0,
    ))
    assert entry_id == "test-uuid-1234"


@pytest.mark.asyncio
async def test_log_entry_never_crashes_on_db_error():
    """Audit logger must swallow errors — never crash the main app."""
    logger = AuditLogger()

    # Simulate a broken DB client
    bad_client = MagicMock()
    bad_client.table.side_effect = Exception("DB connection lost")
    logger._client = bad_client

    # This should NOT raise an exception
    result = await logger.log(AuditLogCreate(
        event_type=EventType.SYSTEM_EVENT,
        action="System test",
    ))
    assert result is None  # Returns None on failure


@pytest.mark.asyncio
async def test_llm_call_convenience_method():
    """log_llm_call helper must create a properly typed LLM_CALL entry."""
    logger = AuditLogger()
    logger._client = make_mock_supabase()

    entry_id = await logger.log_llm_call(
        action="Routed query to low reasoning",
        model_used="google/gemini-2.0-flash-lite-001",
        model_tier="low_reasoning",
        latency_ms=120.0,
    )
    assert entry_id is not None


@pytest.mark.asyncio
async def test_genesis_hash_used_on_first_entry():
    """First audit entry must use GENESIS as previous hash."""
    logger = AuditLogger()
    # Mock: no existing entries
    logger._client = make_mock_supabase(last_hash="GENESIS")

    last_hash = await logger._get_last_hash()
    assert last_hash == "GENESIS"
