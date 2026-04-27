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
        self._initialized = False

    def initialize(self):
        """Set up model clients with API keys from config."""
        if self._initialized:
            return

        if settings.high_reasoning_api_key:
            self.high_reasoning_client = DeepSeekClient(
                api_key=settings.high_reasoning_api_key,
                model_id=settings.high_reasoning_model,
                max_tokens=settings.max_tokens_reasoning,
                timeout=settings.llm_timeout_seconds,
            )

        if settings.low_reasoning_api_key:
            self.low_reasoning_client = GeminiClient(
                api_key=settings.low_reasoning_api_key,
                model_id=settings.low_reasoning_model,
                max_tokens=settings.max_tokens_simple,
                timeout=settings.llm_timeout_seconds,
            )

        self._initialized = True

    def score_complexity(self, query: str) -> float:
        """
        Score query complexity from 0.0 (simple) to 1.0 (complex).
        
        Uses keyword matching as a fast first pass. In production,
        this would be replaced with a fine-tuned classifier.
        
        Args:
            query: The user's input text.
        
        Returns:
            Float between 0.0 and 1.0 indicating complexity.
        """
        query_lower = query.lower()
        
        # Force high complexity for staff/personnel queries to route to HR Agent
        # so it can query the database instead of hallucinating.
        personnel_keywords = ["doctor", "nurse", "staff", "personnel", "employee", "dept_head", "head", "specialist", "cmo", "board", "admin", "user", "member"]
        count_keywords = ["how many", "number of", "count", "available"]
        if any(p in query_lower for p in personnel_keywords) and any(c in query_lower for c in count_keywords):
            return 1.0
        
        high_score = sum(
            1 for kw in HIGH_COMPLEXITY_KEYWORDS if kw in query_lower
        )
        low_score = sum(
            1 for kw in LOW_COMPLEXITY_KEYWORDS if kw in query_lower
        )

        total = high_score + low_score
        if total == 0:
            # Default to low complexity for unknown queries
            return 0.3

        complexity = high_score / total
        return round(complexity, 3)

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
            model = settings.high_reasoning_model
            reason = f"Complexity {score} >= threshold {threshold}"
        else:
            tier = "low_reasoning"
            model = settings.low_reasoning_model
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

        # Get response with the model's system prompt
        response = await client.chat(
            messages=chat_messages,
            system_prompt=system_prompt or client.get_system_prompt(),
            use_structured_output=use_structured_output,
        )

        return response

    async def close(self):
        """Close all model client connections."""
        if self.high_reasoning_client:
            await self.high_reasoning_client.close()
        if self.low_reasoning_client:
            await self.low_reasoning_client.close()


# Singleton router instance
intent_router = IntentRouter()
