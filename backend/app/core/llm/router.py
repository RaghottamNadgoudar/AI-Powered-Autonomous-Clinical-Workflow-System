"""
LLM Client Manager — manages the Gemini Flash-Lite and DeepSeek R1 clients.

Routing is now handled by SemanticRouter (app/core/llm/semantic_router.py).
This module is responsible only for initializing and providing the model
clients used throughout the system.

  - Gemini Flash-Lite  : conversational responses, routing (via SemanticRouter)
  - DeepSeek R1        : SQL generation inside department agents
"""

import json
from typing import Optional
from app.core.llm.base_client import LLMResponse
from app.core.llm.deepseek_client import DeepSeekClient
from app.core.llm.gemini_client import GeminiClient
from app.config import settings


class IntentRouter:
    """
    LLM client manager for the clinical workflow system.

    Provides initialized Gemini Flash-Lite and DeepSeek R1 clients.
    Query routing decisions are made by SemanticRouter, not here.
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
