"""
Gemini Flash-Lite client for fast, low-cost tasks.
Used for simple queries, formatting, classification,
and high-volume operations that don't need deep reasoning.
"""

from app.core.llm.base_client import BaseLLMClient


class GeminiClient(BaseLLMClient):
    """
    Client for Gemini Flash-Lite model via OpenRouter or local LM Studio.
    Handles simple, high-throughput tasks like status queries,
    scheduling lookups, basic formatting, and intent classification.
    """

    def __init__(self, api_key: str, **kwargs):
        super().__init__(
            api_key=api_key,
            model_id=kwargs.get("model_id", "google/gemini-2.0-flash-lite-001"),
            base_url=kwargs.get("base_url", "https://openrouter.ai/api/v1"),
            timeout=kwargs.get("timeout", 15),  # fast responses expected
            max_tokens=kwargs.get("max_tokens", 1024),
            tier="low_reasoning",
        )

    def get_system_prompt(self) -> str:
        """System prompt optimized for fast, simple clinical tasks."""
        return (
            "You are a helpful clinical assistant in a hospital system. "
            "You handle routine questions and provide clear, concise answers.\n\n"
            "For clinical/hospital questions:\n"
            "- Answer basic questions about schedules, status, and availability\n"
            "- Provide quick lookups and standard information\n"
            "- Keep responses friendly and professional\n\n"
            "For off-topic questions (weather, jokes, cooking, etc.):\n"
            "- Politely redirect: 'I'm a clinical assistant and can only help with hospital-related questions. "
            "How can I assist you with patient care, scheduling, or hospital operations?'\n\n"
            "For complex clinical decisions:\n"
            "- Say: 'This requires detailed analysis. Let me route this to our clinical decision support system.'\n\n"
            "Always be helpful, clear, and professional."
        )
