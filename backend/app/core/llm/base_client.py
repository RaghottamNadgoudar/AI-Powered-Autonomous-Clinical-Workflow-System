"""
Base LLM Client for OpenRouter API integration.
All model-specific clients inherit from this class.
Handles HTTP communication, error handling, and response parsing.
"""

import httpx
import json
import time
from abc import ABC, abstractmethod
from typing import Optional
from dataclasses import dataclass, field


@dataclass
class LLMResponse:
    """Standardized response from any LLM model."""
    content: str
    model: str
    usage: dict = field(default_factory=dict)
    latency_ms: float = 0.0
    tier: str = ""
    raw_response: dict = field(default_factory=dict)


class BaseLLMClient(ABC):
    """
    Abstract base class for LLM clients.
    Provides common OpenRouter API communication logic.
    """

    def __init__(
        self,
        api_key: str,
        model_id: str,
        base_url: str = "https://openrouter.ai/api/v1",
        timeout: int = 30,
        max_tokens: int = 1024,
        tier: str = "unknown",
    ):
        self.api_key = api_key
        self.model_id = model_id
        self.base_url = base_url
        self.timeout = timeout
        self.max_tokens = max_tokens
        self.tier = tier

        self._client = httpx.AsyncClient(
            base_url=self.base_url,
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
                "HTTP-Referer": "https://clinical-workflow-system.app",
                "X-Title": "Clinical Workflow System",
            },
            timeout=self.timeout,
        )

    async def chat(
        self,
        messages: list[dict],
        system_prompt: Optional[str] = None,
        max_tokens: Optional[int] = None,
        temperature: float = 0.7,
        use_structured_output: bool = False,
    ) -> LLMResponse:
        """
        Send a chat completion request to OpenRouter.
        
        Args:
            messages: List of message dicts with 'role' and 'content'.
            system_prompt: Optional system message prepended to conversation.
            max_tokens: Override default max tokens for this request.
            temperature: Controls randomness (0.0 = deterministic, 1.0 = creative).
            use_structured_output: If True, enforce JSON schema for structured output.
        
        Returns:
            LLMResponse with content, usage stats, and latency.
        """
        # Build message list with optional system prompt
        full_messages = []
        if system_prompt:
            full_messages.append({"role": "system", "content": system_prompt})
        full_messages.extend(messages)

        payload = {
            "model": self.model_id,
            "messages": full_messages,
            "max_tokens": max_tokens or self.max_tokens,
            "temperature": temperature,
        }

        # Add structured output schema if requested (for DeepSeek R1)
        if use_structured_output and "deepseek" in self.model_id.lower():
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": "department_routing",
                    "strict": True,
                    "schema": {
                        "type": "object",
                        "properties": {
                            "department": {
                                "type": "string",
                                "enum": ["icu", "er", "surgery", "pharmacy", "radiology", "lab", 
                                        "hr", "finance", "billing", "admin", "query", "patient", 
                                        "config", "db"]
                            },
                            "action": {"type": "string"},
                            "priority": {
                                "type": "string",
                                "enum": ["low", "medium", "high", "critical"]
                            },
                            "requires_escalation": {"type": "boolean"},
                            "escalation_reason": {"type": ["string", "null"]},
                            "context": {"type": "object"},
                            "plan_summary": {"type": "string"},
                            "confidence": {
                                "type": "number",
                                "minimum": 0,
                                "maximum": 1
                            }
                        },
                        "required": ["department", "action", "priority", "confidence"],
                        "additionalProperties": False
                    }
                }
            }

        start_time = time.time()

        try:
            response = await self._client.post("/chat/completions", json=payload)
            response.raise_for_status()
            data = response.json()

            latency_ms = (time.time() - start_time) * 1000

            # Extract response content
            content = data["choices"][0]["message"]["content"]
            usage = data.get("usage", {})

            return LLMResponse(
                content=content,
                model=self.model_id,
                usage=usage,
                latency_ms=round(latency_ms, 2),
                tier=self.tier,
                raw_response=data,
            )

        except httpx.HTTPStatusError as e:
            latency_ms = (time.time() - start_time) * 1000
            error_detail = f"HTTP {e.response.status_code}"
            try:
                error_body = e.response.json()
                error_detail = error_body.get("error", {}).get("message", error_detail)
            except Exception:
                pass
            raise RuntimeError(
                f"LLM API error ({self.model_id}): {error_detail}"
            ) from e

        except httpx.TimeoutException as e:
            raise RuntimeError(
                f"LLM request timed out after {self.timeout}s ({self.model_id})"
            ) from e

        except Exception as e:
            raise RuntimeError(
                f"Unexpected LLM error ({self.model_id}): {str(e)}"
            ) from e

    @abstractmethod
    def get_system_prompt(self) -> str:
        """Return the default system prompt for this model tier."""
        pass

    async def close(self):
        """Close the HTTP client connection."""
        await self._client.aclose()
