"""
Intent Router - The core cost optimization engine.
Classifies incoming queries by complexity and routes them
to the appropriate model tier (high or low reasoning).
This ensures expensive models are only used when necessary.
"""

import json
from typing import Optional
from app.core.llm.base_client import LLMResponse
from app.core.llm.deepseek_client import DeepSeekClient
from app.core.llm.gemini_client import GeminiClient
from app.config import settings


# Keywords that signal high-complexity tasks
HIGH_COMPLEXITY_KEYWORDS = [
    "diagnos", "risk", "critical", "emergency", "escalat",
    "anomaly", "predict", "complex", "multi-department",
    "coordinate", "analyze", "assessment", "deteriorat",
    "sepsis", "ventilator", "icu", "surgery", "medication",
    "interaction", "contraindic", "adverse", "mortality",
    # Administrative/agent actions that need orchestrator routing
    "create", "add", "hire", "onboard", "register", "new staff",
    "new doctor", "new nurse", "new employee", "staff member",
    "database", "agent", "billing", "budget", "finance",
]

# Keywords that signal simple/routine tasks
LOW_COMPLEXITY_KEYWORDS = [
    "status", "schedule", "list", "show", "count",
    "hello", "help", "what is", "how many", "when",
    "where", "who", "lookup", "find", "display",
    "summary", "format", "time", "date", "available",
]


class IntentRouter:
    """
    Routes clinical queries to the right model based on complexity.
    
    This is the central cost-control mechanism. Most hospital queries
    are simple lookups or status checks that don't need expensive
    reasoning models. The router scores each query and sends it
    to the cheapest model that can handle it.
    """

    def __init__(self):
        self.high_reasoning_client: Optional[DeepSeekClient] = None
        self.low_reasoning_client: Optional[GeminiClient] = None
        self.groq_fallback_client: Optional[GeminiClient] = None
        self._initialized = False

    def initialize(self):
        """Set up model clients with API keys from config."""
        if self._initialized:
            return

        if settings.active_high_reasoning_api_key:
            self.high_reasoning_client = DeepSeekClient(
                api_key=settings.active_high_reasoning_api_key,
                model_id=settings.active_high_reasoning_model,
                max_tokens=settings.max_tokens_reasoning,
                timeout=settings.llm_timeout_seconds,
                base_url=settings.active_high_reasoning_base_url,
            )

        if settings.active_low_reasoning_api_key:
            self.low_reasoning_client = GeminiClient(
                api_key=settings.active_low_reasoning_api_key,
                model_id=settings.active_low_reasoning_model,
                max_tokens=settings.max_tokens_simple,
                timeout=settings.llm_timeout_seconds,
                base_url=settings.active_low_reasoning_base_url,
            )

        # ── Groq fallback for low-reasoning (free tier, fast LPU) ────────────
        # Used automatically when the primary low-reasoning call fails (402, timeout, etc.)
        if settings.groq_api_key:
            self.groq_fallback_client = GeminiClient(
                api_key=settings.groq_api_key,
                model_id="llama-3.1-8b-instant",   # fast & free on Groq
                max_tokens=settings.max_tokens_simple,
                timeout=settings.llm_timeout_seconds,
                base_url=settings.groq_base_url,
            )

        self._initialized = True

    def score_complexity(self, query: str) -> float:
        """
        Score query complexity from 0.0 (simple) to 1.0 (complex).

        IMPORTANT: Bias towards high complexity for database queries.
        Better to use DeepSeek R1 and get it right than use Gemini Flash and fail.
        """
        import re

        query_lower = query.lower().strip()

        # ── Empty / trivial input ──────────────────────────────────────────────
        if not query_lower or len(query_lower) <= 3:
            return 0.2

        # ── Pure conversational phrases ────────────────────────────────────────
        CONVERSATIONAL = {
            "hello", "hi", "hey", "help", "ok", "okay", "yes", "no", "bye",
            "goodbye", "thanks", "thank you", "good morning", "good afternoon",
            "good evening", "good night", "what can you do", "who are you",
            "what are you", "how are you",
        }
        if query_lower in CONVERSATIONAL:
            return 0.2

        # ── No Latin letters → pure symbols / numbers / foreign-only script ────
        if not re.search(r'[a-z]', query_lower):
            return 0.2

        # ── Gibberish: long token with no vowels (e.g. asdfghjkl, qwerty) ─────
        stripped = re.sub(r'\s+', '', query_lower)
        if len(stripped) >= 5 and not re.search(r'[aeiou]', stripped):
            return 0.2

        # ── Force high complexity for queries that need database access ────────

        # 1. Specific record IDs (ER00003, ICU00001, MRN-123, bed001, room9)
        if re.search(r'\b(er|icu|mrn|patient|visit|bed|room)\d+', query_lower):
            return 1.0

        # 2. Question words + medical context (covers typos: waht, whcih)
        if re.search(r'\b(which|whcih|who|what|waht)\b', query_lower) and \
           any(s in query_lower for s in [
               "doctor", "docter", "docktor", "docotr", "dcotor",
               "physician", "physcian", "physican", "physicain", "pyhsician",
               "nurse", "nures", "nurces", "nurss",
               "staff", "patient", "visit", "attend", "treat", "scheduled",
               "schedule", "status", "revenue", "total", "duty",
               "er", "icu", "ward", "bed", "room",
           ]):
            return 1.0

        # 3. Count queries (covers typos: how mny, numbr of)
        if re.search(r'\b(how m[a-z]*|number of|numbr of|count of|total count)\b', query_lower):
            return 1.0

        # 4. Bare "count" noun phrase
        if re.search(r'\bcount\b', query_lower):
            return 1.0

        # 5. Availability / status (covers typos: availble, availabel, avialable, availbility)
        if re.search(r'\bavail[a-z]*\b', query_lower):
            return 1.0
        if any(q in query_lower for q in [
            "status", "occupied", "free", "vacant", "utilization",
            "in stock", "on duty", "on shift", "wait time", "wait",
        ]):
            return 1.0

        # 6. Retrieval verbs (covers typos: shwo, sohw, lsit, lst, fnd, fnid)
        if re.search(
            r'\b(show|shwo|sohw|list|lsit|lst|find|fnd|fnid|get|retrieve|display|fetch)\b',
            query_lower,
        ):
            return 1.0

        # 7. Future-tense clinical queries
        if re.search(r'\b(will|tomorrow|scheduled|schedule)\b', query_lower) and \
           any(s in query_lower for s in [
               "doctor", "physician", "nurse", "staff", "patient",
               "bed", "er", "icu", "attend", "surgery", "visit",
           ]):
            return 1.0

        # 8. Past-tense clinical queries
        if re.search(r'\b(was|were|yesterday|last night|last week|this morning)\b', query_lower) and \
           any(s in query_lower for s in [
               "doctor", "physician", "nurse", "staff", "patient",
               "bed", "er", "icu", "attend", "admitted", "wait",
           ]):
            return 1.0

        # ── Standard keyword scoring for everything else ───────────────────────
        high_score = sum(1 for kw in HIGH_COMPLEXITY_KEYWORDS if kw in query_lower)
        low_score  = sum(1 for kw in LOW_COMPLEXITY_KEYWORDS  if kw in query_lower)

        total = high_score + low_score
        if total == 0:
            return 0.7  # Unknown Latin query → prefer DeepSeek R1

        complexity = high_score / total
        return round(max(complexity, 0.5), 3)  # Floor at 0.5

    def classify_intent(self, query: str) -> dict:
        """
        Classify a query and determine which model should handle it.
        
        Returns:
            Dict with tier, complexity score, and reasoning.
        """
        score = self.score_complexity(query)
        threshold = settings.complexity_threshold

        if score >= threshold:
            tier = "high_reasoning"
            model = settings.active_high_reasoning_model
            reason = f"Complexity {score} >= threshold {threshold}"
        else:
            tier = "low_reasoning"
            model = settings.active_low_reasoning_model
            reason = f"Complexity {score} < threshold {threshold}"

        return {
            "tier": tier,
            "model": model,
            "complexity_score": score,
            "reason": reason,
        }

    async def route_query(
        self,
        query: str,
        messages: Optional[list[dict]] = None,
        force_tier: Optional[str] = None,
        system_prompt: Optional[str] = None,
        use_structured_output: bool = False,
    ) -> LLMResponse:
        """
        Route a query to the appropriate model and get a response.
        
        Args:
            query: The user's input text.
            messages: Optional conversation history.
            force_tier: Force a specific tier ('high_reasoning' or 'low_reasoning').
            system_prompt: Optional custom system prompt.
            use_structured_output: If True, enforce JSON schema for structured output (DeepSeek R1 only).
        
        Returns:
            LLMResponse from the selected model.
        """
        self.initialize()

        # Classify the query
        classification = self.classify_intent(query)
        tier = force_tier or classification["tier"]

        # Build messages
        chat_messages = messages or [{"role": "user", "content": query}]

        # Route to the right model
        if tier == "high_reasoning" and self.high_reasoning_client:
            client = self.high_reasoning_client
        elif self.low_reasoning_client:
            client = self.low_reasoning_client
        else:
            raise RuntimeError("No LLM clients configured. Check API keys in .env")

        # Get response; fall back to Groq if primary fails (402, timeout, etc.)
        try:
            response = await client.chat(
                messages=chat_messages,
                system_prompt=system_prompt or client.get_system_prompt(),
                use_structured_output=use_structured_output,
            )
        except RuntimeError as primary_err:
            if self.groq_fallback_client and client is not self.groq_fallback_client:
                import logging as _log
                _log.getLogger(__name__).warning(
                    f"[Router] Primary LLM failed ({primary_err}), retrying with Groq fallback"
                )
                response = await self.groq_fallback_client.chat(
                    messages=chat_messages,
                    system_prompt=system_prompt or self.groq_fallback_client.get_system_prompt(),
                )
            else:
                raise

        return response

    async def close(self):
        """Close all model client connections."""
        if self.high_reasoning_client:
            await self.high_reasoning_client.close()
        if self.low_reasoning_client:
            await self.low_reasoning_client.close()


# Singleton router instance
intent_router = IntentRouter()
