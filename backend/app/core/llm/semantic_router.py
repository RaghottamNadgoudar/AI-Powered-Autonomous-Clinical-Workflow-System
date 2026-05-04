"""
Semantic Router — LLM-powered query routing for the clinical workflow system.

Replaces the brittle keyword lists in _check_early_routing() and the
complexity-scoring in IntentRouter.classify_intent().

Uses Gemini Flash-Lite with a strict JSON output prompt. Its only job is
to read a user query and output a RouteDecision in ~500ms at near-zero cost
(~15 tokens of JSON output per call).

Why Gemini Flash-Lite here?
  • Cheap  — orders-of-magnitude cheaper than DeepSeek R1
  • Fast   — ~500ms vs 5-15s for DeepSeek R1
  • Smart enough for routing — understands synonyms, abbreviations, brand names
  • DeepSeek R1 is reserved for SQL generation inside agents (heavy lifting)
"""

import json
import logging
import re
from dataclasses import dataclass, field
from typing import Optional

import httpx

from app.config import settings

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Valid department names (must match dispatcher registry keys)
# ---------------------------------------------------------------------------
VALID_DEPARTMENTS = {
    "icu", "er", "pharmacy", "surgery", "finance",
    "hr", "patient", "query", "config", "db", "none",
}

VALID_COMPLEXITY = {"conversational", "data_lookup", "write_action"}

# ---------------------------------------------------------------------------
# The routing system prompt — given to Gemini Flash-Lite
# ---------------------------------------------------------------------------
_ROUTER_SYSTEM_PROMPT = """You are the routing engine for a hospital AI system.
Your ONLY job: read the user query and output a small JSON routing decision.

AVAILABLE DEPARTMENTS:
- "icu"       : ICU beds, ventilators, ward assignments, bed IDs (e.g. ICU-BED-001), patient acuity scores
- "er"        : Emergency room, triage levels, wait times, ER visit IDs (e.g. ER-00001), ER patient records
- "pharmacy"  : Drugs, medications, stock levels, availability, prescriptions, reorder, expiry
                (any brand/generic drug name → pharmacy: dolo, crocin, paracetamol, acetaminophen, diazepam, etc.)
- "surgery"   : Operating rooms, OR schedules, surgical procedures, OR availability
- "finance"   : Billing, budgets, invoices, insurance claims, cost, expenditure, spending, financial report
- "hr"        : Staff, doctors, nurses, onboarding, hiring, role creation, personnel
- "patient"   : Patient registration, admission, transfer, discharge, new patient
- "query"     : Lab results, radiology, X-ray, scan status, cross-department lookups
- "config"    : Custom roles, system configuration
- "db"        : Creating new agents, new database tables
- "none"      : Conversational (greetings, help, what can you do, general questions with no DB needed)

COMPLEXITY LEVELS:
- "conversational" : No database access needed. Pure conversation: greetings, help, how-are-you, etc.
- "data_lookup"    : Read from database. Count queries, availability checks, specific record lookups.
- "write_action"   : Modify database. Admit patient, allocate bed, create staff, schedule surgery.

ENTITY EXTRACTION — put extracted values in "context":
  - Bed IDs like "ICU-BED-001" → {"bed_id": "ICU-BED-001"}
  - Drug names like "dolo 650" or "diazepam 5mg" → {"drug_name": "dolo 650"}
  - Patient IDs like "PT-001" → {"patient_id": "PT-001"}
  - ER visit IDs like "ER-00001" → {"visit_id": "ER-00001"}
  - Ward names → {"ward": "ward_name"}

OUTPUT FORMAT — ONLY valid JSON, no markdown fences, no explanation:
{
  "department": "<one of the department names above>",
  "complexity": "<conversational|data_lookup|write_action>",
  "action": "<short plain-english description of what the user wants>",
  "context": {}
}"""


# ---------------------------------------------------------------------------
# RouteDecision — the output of the Semantic Router
# ---------------------------------------------------------------------------
@dataclass
class RouteDecision:
    """The routing decision produced by the Semantic Router LLM."""
    department: str                          # target agent (e.g. "icu", "pharmacy")
    complexity: str                          # "conversational" | "data_lookup" | "write_action"
    action: str                              # plain-english action description
    context: dict = field(default_factory=dict)  # extracted entities
    raw_response: str = ""                   # Gemini's raw output (for debugging)
    fallback_used: bool = False              # True if JSON parsing failed


# ---------------------------------------------------------------------------
# SemanticRouter
# ---------------------------------------------------------------------------
class SemanticRouter:
    """
    LLM-powered semantic router for the clinical workflow orchestrator.

    Replaces _check_early_routing() (keyword lists) and classify_intent()
    (keyword scoring) with a single fast Gemini Flash-Lite call.

    Usage:
        router = SemanticRouter()
        decision = await router.route("Is dolo 650 available?", user)
        # → RouteDecision(department="pharmacy", complexity="data_lookup",
        #                 action="check drug availability", context={"drug_name": "dolo 650"})
    """

    def __init__(self):
        self._api_key: Optional[str] = None
        self._model_id: str = "google/gemini-2.0-flash-lite-001"
        self._base_url: str = "https://openrouter.ai/api/v1"
        self._timeout: int = 10  # fast — if it takes >10s something is wrong
        self._initialized: bool = False

    def _initialize(self):
        if self._initialized:
            return
        self._api_key = settings.low_reasoning_api_key
        # Allow overriding the model via settings if present
        if hasattr(settings, "low_reasoning_model") and settings.low_reasoning_model:
            self._model_id = settings.low_reasoning_model
        self._initialized = True

    async def route(
        self,
        query: str,
        fallback_department: str = "query",
    ) -> RouteDecision:
        """
        Route a user query to the correct department + complexity level.

        Args:
            query: The raw user query string.
            fallback_department: Department to use if routing fails (usually user.department.value).

        Returns:
            RouteDecision with department, complexity, action, and extracted context.
        """
        self._initialize()

        if not self._api_key:
            logger.warning("SemanticRouter: no low_reasoning_api_key — using fallback routing")
            return self._fallback(query, fallback_department)

        try:
            raw = await self._call_gemini(query)
            decision = self._parse_response(raw, fallback_department)
            logger.info(
                f"SemanticRouter: '{query[:60]}' → dept={decision.department} "
                f"complexity={decision.complexity} action='{decision.action}'"
            )
            return decision

        except Exception as e:
            logger.warning(f"SemanticRouter failed ({e}), using fallback routing")
            return self._fallback(query, fallback_department)

    # ── Internal helpers ─────────────────────────────────────────────────────

    async def _call_gemini(self, query: str) -> str:
        """Call Gemini Flash-Lite with the routing prompt. Returns raw text."""
        payload = {
            "model": self._model_id,
            "messages": [
                {"role": "system", "content": _ROUTER_SYSTEM_PROMPT},
                {"role": "user",   "content": query},
            ],
            "max_tokens": 200,
            "temperature": 0.0,  # deterministic — routing must be consistent
        }
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://clinical-workflow-system.app",
            "X-Title": "Clinical Workflow System",
        }
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.post(
                f"{self._base_url}/chat/completions",
                json=payload,
                headers=headers,
            )
            resp.raise_for_status()
            data = resp.json()
            return data["choices"][0]["message"]["content"] or ""

    def _parse_response(self, raw: str, fallback_department: str) -> RouteDecision:
        """
        Parse Gemini's JSON output into a RouteDecision.
        Strips <think> tags and markdown fences defensively.
        Falls back gracefully if parsing fails.
        """
        # Strip <think>...</think> reasoning tags (some models include these)
        cleaned = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL | re.IGNORECASE)
        # Strip markdown fences
        cleaned = re.sub(r"```(?:json)?", "", cleaned, flags=re.IGNORECASE).replace("```", "")
        cleaned = cleaned.strip()

        try:
            # Extract the JSON object
            match = re.search(r"\{.*\}", cleaned, re.DOTALL)
            if not match:
                raise ValueError("No JSON object found in response")

            data = json.loads(match.group())

            department = data.get("department", fallback_department).lower().strip()
            complexity  = data.get("complexity", "data_lookup").lower().strip()
            action      = data.get("action", "process query").strip()
            context     = data.get("context", {})

            # Validate and sanitize
            if department not in VALID_DEPARTMENTS:
                logger.warning(f"SemanticRouter: unknown department '{department}', using fallback")
                department = fallback_department

            if complexity not in VALID_COMPLEXITY:
                logger.warning(f"SemanticRouter: unknown complexity '{complexity}', defaulting to data_lookup")
                complexity = "data_lookup"

            if not isinstance(context, dict):
                context = {}

            return RouteDecision(
                department=department,
                complexity=complexity,
                action=action,
                context=context,
                raw_response=raw,
                fallback_used=False,
            )

        except (json.JSONDecodeError, ValueError) as e:
            logger.warning(f"SemanticRouter JSON parse failed: {e}. Raw: {raw[:200]}")
            return self._fallback_from_raw(raw, fallback_department)

    def _fallback(self, query: str, fallback_department: str) -> RouteDecision:
        """Minimal keyword fallback when Gemini is unavailable."""
        q = query.lower()
        dept = fallback_department

        # Minimal keyword safety net
        if any(k in q for k in ["icu", "ventilator", "intensive care"]):
            dept = "icu"
        elif any(k in q for k in ["er-", "emergency room", "triage", "er patient"]):
            dept = "er"
        elif any(k in q for k in ["drug", "medicine", "pharmacy", "medication"]):
            dept = "pharmacy"
        elif any(k in q for k in ["doctor", "nurse", "staff", "hire", "onboard"]):
            dept = "hr"
        elif any(k in q for k in ["billing", "budget", "invoice", "finance"]):
            dept = "finance"
        elif any(k in q for k in ["operating room", "surgery", "surgical"]):
            dept = "surgery"
        elif any(k in q for k in ["hello", "hi", "help", "what can you"]):
            return RouteDecision(
                department="none",
                complexity="conversational",
                action="greet user",
                fallback_used=True,
            )

        return RouteDecision(
            department=dept,
            complexity="data_lookup",
            action=query[:120],
            fallback_used=True,
        )

    def _fallback_from_raw(self, raw: str, fallback_department: str) -> RouteDecision:
        """Fallback when JSON parsing fails — try to extract dept from raw text."""
        raw_lower = raw.lower()
        dept = fallback_department
        for d in VALID_DEPARTMENTS:
            if d != "none" and f'"{d}"' in raw_lower:
                dept = d
                break
        return RouteDecision(
            department=dept,
            complexity="data_lookup",
            action="process query",
            fallback_used=True,
        )


# Singleton — imported by the orchestrator
semantic_router = SemanticRouter()
