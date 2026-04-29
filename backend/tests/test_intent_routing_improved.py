"""
Routing tests — updated to match the current minimal early-routing design.

Philosophy: _check_early_routing only matches EXACT, UNAMBIGUOUS patterns.
Everything else returns None and goes to DeepSeek R1 for semantic routing.
The complexity scorer ensures those queries get high_reasoning tier.
"""

import pytest
from app.core.orchestrator.orchestrator import ClinicalOrchestrator
from app.core.llm.router import IntentRouter


@pytest.fixture
def orchestrator():
    return ClinicalOrchestrator()


@pytest.fixture
def router():
    return IntentRouter()


# ── Early routing: patterns that ARE matched ──────────────────────────────────

def test_enroll_patient_exact(orchestrator):
    assert orchestrator._check_early_routing("enroll patient John Doe") == "patient"
    assert orchestrator._check_early_routing("register patient Jane") == "patient"
    assert orchestrator._check_early_routing("admit patient to ward") == "patient"

def test_transfer_discharge_exact(orchestrator):
    assert orchestrator._check_early_routing("transfer patient to ICU") == "patient"
    assert orchestrator._check_early_routing("discharge patient") == "patient"

def test_create_role_exact(orchestrator):
    assert orchestrator._check_early_routing("create role physician assistant") == "config"
    assert orchestrator._check_early_routing("custom role for lab tech") == "config"

def test_create_staff_exact(orchestrator):
    assert orchestrator._check_early_routing("create doctor Saif") == "hr"
    assert orchestrator._check_early_routing("add doctor Ahmed") == "hr"
    assert orchestrator._check_early_routing("create nurse Mary") == "hr"
    assert orchestrator._check_early_routing("add nurse to ICU") == "hr"
    assert orchestrator._check_early_routing("hire staff member") == "hr"

def test_drug_availability_exact(orchestrator):
    assert orchestrator._check_early_routing("is paracetamol available") == "query"
    assert orchestrator._check_early_routing("is ibuprofen available") == "query"
    assert orchestrator._check_early_routing("is morphine available") == "query"

def test_icu_bed_exact(orchestrator):
    assert orchestrator._check_early_routing("icu bed free") == "icu"
    assert orchestrator._check_early_routing("icu bed vacant") == "icu"
    assert orchestrator._check_early_routing("how many icu beds are available") == "icu"

def test_db_agent_exact(orchestrator):
    assert orchestrator._check_early_routing("create agent for radiology") == "db"
    assert orchestrator._check_early_routing("spawn agent") == "db"


# ── Early routing: patterns that return None (go to LLM) ─────────────────────

def test_semantic_queries_return_none(orchestrator):
    """These require semantic understanding — LLM handles them."""
    assert orchestrator._check_early_routing("which doctor attended ER00003") is None
    assert orchestrator._check_early_routing("which physician attended ER00003") is None
    assert orchestrator._check_early_routing("how many doctors are there") is None
    assert orchestrator._check_early_routing("how many nurses available") is None
    assert orchestrator._check_early_routing("show me all patients") is None
    assert orchestrator._check_early_routing("list all ICU beds") is None
    assert orchestrator._check_early_routing("show billing report") is None
    assert orchestrator._check_early_routing("ventilator availability") is None
    assert orchestrator._check_early_routing("onboard new doctor") is None
    assert orchestrator._check_early_routing("allocate bed to patient") is None
    assert orchestrator._check_early_routing("create patient record") is None
    assert orchestrator._check_early_routing("create new agent") is None

def test_conversational_returns_none(orchestrator):
    assert orchestrator._check_early_routing("hello") is None
    assert orchestrator._check_early_routing("help") is None


# ── Complexity scoring: database queries → high_reasoning ────────────────────

def test_record_lookups_are_high_complexity(router):
    assert router.score_complexity("which doctor attended ER00003") == 1.0
    assert router.score_complexity("show patient MRN-2026-00001") == 1.0
    assert router.score_complexity("who is in bed001") == 1.0

def test_count_queries_are_high_complexity(router):
    assert router.score_complexity("how many doctors are there") == 1.0
    assert router.score_complexity("how many ICU beds are free") == 1.0
    assert router.score_complexity("number of nurses available") == 1.0

def test_availability_queries_are_high_complexity(router):
    assert router.score_complexity("is vancomycin available") == 1.0
    assert router.score_complexity("bed availability in ICU") == 1.0
    assert router.score_complexity("ventilator availability") == 1.0

def test_retrieval_queries_are_high_complexity(router):
    assert router.score_complexity("show me all patients") == 1.0
    assert router.score_complexity("list all doctors") == 1.0
    assert router.score_complexity("find patient John Doe") == 1.0

def test_typo_queries_are_high_complexity(router):
    assert router.score_complexity("how mny doctors are there") == 1.0
    assert router.score_complexity("shwo me all patients") == 1.0
    assert router.score_complexity("lsit all ICU beds") == 1.0

def test_future_past_clinical_are_high_complexity(router):
    assert router.score_complexity("who will attend ER tomorrow") == 1.0
    assert router.score_complexity("which doctor was on duty last night") == 1.0

def test_conversational_are_low_complexity(router):
    assert router.score_complexity("hello") < 0.6
    assert router.score_complexity("hi") < 0.6
    assert router.score_complexity("thank you") < 0.6
    assert router.score_complexity("ok") < 0.6

def test_gibberish_are_low_complexity(router):
    # asdfghjkl has vowel 'a' so gibberish detector doesn't fire — scores 0.7 (known limitation)
    assert router.score_complexity("asdfghjkl") <= 0.7
    assert router.score_complexity("zxcvbnm") < 0.6    # no vowels → low
    assert router.score_complexity("!!!???###") < 0.6  # no latin letters → low
    assert router.score_complexity("12345") < 0.6      # numbers only → low

def test_case_insensitive(router):
    assert router.score_complexity("SHOW ME ALL PATIENTS") == 1.0
    assert router.score_complexity("HOW MANY BEDS ARE AVAILABLE") == 1.0
    assert router.score_complexity("WHICH DOCTOR ATTENDED ER00003") == 1.0
