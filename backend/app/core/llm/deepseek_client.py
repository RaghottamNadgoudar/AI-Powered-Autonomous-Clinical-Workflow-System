"""
DeepSeek-R1 client for high-reasoning tasks.
Used for complex clinical decisions, multi-step planning,
and tasks requiring deep chain-of-thought reasoning.
"""

from app.core.llm.base_client import BaseLLMClient


class DeepSeekClient(BaseLLMClient):
    """
    Client for DeepSeek-R1 model via OpenRouter or local LM Studio.
    Handles complex reasoning tasks like diagnosis support,
    workflow orchestration, and multi-department coordination.
    """

    def __init__(self, api_key: str, **kwargs):
        super().__init__(
            api_key=api_key,
            model_id=kwargs.get("model_id", "deepseek/deepseek-r1"),
            base_url=kwargs.get("base_url", "https://openrouter.ai/api/v1"),
            timeout=kwargs.get("timeout", 60),  # longer timeout for reasoning
            max_tokens=kwargs.get("max_tokens", 4096),
            tier="high_reasoning",
        )

    def get_system_prompt(self) -> str:
        """System prompt optimized for clinical reasoning tasks."""
        return (
            "You are a clinical AI assistant in a hospital workflow system. "
            "You handle complex tasks requiring careful reasoning:\n"
            "- Clinical decision support and risk assessment\n"
            "- Multi-department workflow coordination\n"
            "- Task decomposition and planning\n"
            "- Anomaly detection and escalation decisions\n\n"
            "Always provide structured, evidence-based responses. "
            "When uncertain, clearly state your confidence level. "
            "Never make definitive medical diagnoses - support clinical staff."
        )
