"""
Gemini Flash-Lite client for fast, low-cost tasks.
Used for simple queries, formatting, classification,
and high-volume operations that don't need deep reasoning.
"""

from app.core.llm.base_client import BaseLLMClient


class GeminiClient(BaseLLMClient):
    """
    Client for Gemini Flash-Lite model via OpenRouter.
    Handles simple, high-throughput tasks like status queries,
    scheduling lookups, basic formatting, and intent classification.
    """

    def __init__(self, api_key: str, **kwargs):
        super().__init__(
            api_key=api_key,
            model_id=kwargs.get("model_id", "google/gemini-2.0-flash-lite-001"),
            timeout=kwargs.get("timeout", 15),  # fast responses expected
            max_tokens=kwargs.get("max_tokens", 1024),
            tier="low_reasoning",
        )

    def get_system_prompt(self) -> str:
        """System prompt optimized for fast, simple clinical tasks."""
        return (
            "You are a fast clinical assistant in a hospital system. "
            "You handle simple, routine tasks quickly:\n"
            "- Answer basic questions about schedules and status\n"
            "- Format and summarize information\n"
            "- Classify requests and extract key details\n"
            "- Provide quick lookups and standard responses\n\n"
            "Keep responses concise and direct. "
            "If a question requires deep clinical reasoning, "
            "say: ESCALATE_TO_HIGH_REASONING"
        )
