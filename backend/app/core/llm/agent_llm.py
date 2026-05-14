"""
Agent LLM Utility — Synchronous LLM calls for all agents.

PURPOSE:
  Replaces ALL regex/keyword matching in agents with LLM-based understanding.
  Handles typos, synonyms, natural language, partial queries correctly.

USAGE in agents:
  from app.core.llm.agent_llm import parse_agent_action

  result = parse_agent_action(
      action="generate prescrption for p-10003",   # typos OK
      user_role="doctor",
      user_department="icu",
      agent_name="PrescriptionAgent",
      available_intents=[
          {"name": "generate", "description": "Create a new prescription"},
          {"name": "view",     "description": "View/list existing prescriptions"},
      ],
      rbac_rules=[
          {"intent": "generate", "allowed_roles": ["doctor", "cmo"]},
          {"intent": "view",     "allowed_roles": ["doctor", "cmo", "nurse", "admin", "board"]},
      ],
  )
  # result = {
  #   "intent": "generate",
  #   "entities": {"patient_id": "P-10003", ...},
  #   "rbac_allowed": True,
  #   "rbac_reason": "doctor is allowed to generate prescriptions",
  #   "confidence": 0.95
  # }
"""

import json
import logging
import requests
from typing import Optional

from app.config import settings

logger = logging.getLogger(__name__)

# Timeout for sync LLM calls (agents need to be fast)
_TIMEOUT = 30  # seconds


def _call_llm_sync(system_prompt: str, user_message: str, max_tokens: int = 400) -> Optional[str]:
    """
    Make a synchronous HTTP call to the configured LLM.
    Prefers local model (LM Studio), falls back to cloud (OpenRouter).
    """
    if settings.use_local_low_reasoning:
        base_url = settings.active_low_reasoning_base_url.rstrip("/")
        api_key  = settings.active_low_reasoning_api_key
        model    = settings.active_low_reasoning_model
    else:
        base_url = settings.active_low_reasoning_base_url.rstrip("/")
        api_key  = settings.active_low_reasoning_api_key
        model    = settings.active_low_reasoning_model

    url = f"{base_url}/chat/completions"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user",   "content": user_message},
        ],
        "max_tokens": max_tokens,
        "temperature": 0.05,   # Very low — deterministic structured output
    }

    try:
        resp = requests.post(url, json=payload, headers=headers, timeout=_TIMEOUT)
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"]
    except Exception as e:
        logger.error(f"[AgentLLM] Sync LLM call failed: {e}")
        return None


def _extract_json(raw: str) -> Optional[dict]:
    """Extract JSON object from LLM response, stripping markdown fences."""
    if not raw:
        return None
    content = raw.strip()
    # Strip ```json ... ``` fences
    if "```" in content:
        parts = content.split("```")
        for part in parts:
            if part.startswith("json"):
                content = part[4:].strip()
                break
            elif "{" in part:
                content = part.strip()
                break
    # Find the JSON object
    start = content.find("{")
    end   = content.rfind("}") + 1
    if start < 0 or end <= start:
        return None
    try:
        return json.loads(content[start:end])
    except json.JSONDecodeError:
        return None


def parse_agent_action(
    action: str,
    user_role: str,
    user_department: str,
    agent_name: str,
    available_intents: list[dict],
    rbac_rules: list[dict],
) -> dict:
    """
    Use LLM to understand the user's action, extract entities, and verify RBAC.

    Args:
        action:            Raw user query — may have typos, be in any language style.
        user_role:         e.g. "doctor", "admin", "board"
        user_department:   e.g. "icu", "billing"
        agent_name:        e.g. "PrescriptionAgent" (for logging)
        available_intents: [{"name": str, "description": str}, ...]
        rbac_rules:        [{"intent": str, "allowed_roles": [str, ...]}, ...]

    Returns:
        {
            "intent":       str,   # one of the intent names, or "unknown"
            "entities":     dict,  # extracted IDs and parameters
            "rbac_allowed": bool,
            "rbac_reason":  str,
            "confidence":   float,
        }
    """
    intents_text = "\n".join(
        f'  - "{i["name"]}": {i["description"]}' for i in available_intents
    )
    rbac_text = "\n".join(
        f'  - "{r["intent"]}": allowed roles = {r["allowed_roles"]}' for r in rbac_rules
    )
    intent_names = [i["name"] for i in available_intents]

    system_prompt = f"""You are a clinical hospital AI action parser for {agent_name}.

Your job:
1. Understand WHAT the user wants to do — even with typos, abbreviations, or informal phrasing.
2. Extract all relevant entity IDs or values from the query.
3. Verify if the user's role is allowed to perform that action per the RBAC rules.

Available intents:
{intents_text}

RBAC rules:
{rbac_text}

Current user:
  - Role: {user_role}
  - Department: {user_department}

Entity extraction rules:
  - patient_id: looks like P-XXXX (e.g. P-1001, P-10003) — normalize to uppercase
  - encounter_id: looks like ENC-YYYYMMDD-XXXX — normalize to uppercase
  - prescription_id: looks like RX-YYYYMMDD-XXXX — normalize to uppercase
  - invoice_id: looks like INV-YYYYMMDD-XXXX — normalize to uppercase
  - claim_id: looks like CLM-YYYYMMDD-XXXX — normalize to uppercase
  - admission_id: looks like ADM-YYYYMMDD-XXXX — normalize to uppercase
  - policy_id: looks like POL-XXXX — normalize to uppercase
  - department: any department name (icu, er, general, etc.)
  - amount: any monetary value (as float)
  - code: medical billing code (e.g. CPT code like 99213, 27447)
  - provider_name: insurance company name (e.g. Aetna, BlueCross, UnitedHealth, Cigna)
  - policy_number: insurance policy/member number (any alphanumeric string after 'policy number is' or 'policy #')
  - policy_type: insurance tier — one of: primary, secondary, tertiary
  - plan_name: insurance plan name if mentioned (e.g. PPO Gold, HMO Silver)
  - icd10_code: ICD-10 diagnosis code (e.g. M17.11, I10, J18.9)
  - denial_code: claim denial reason code (e.g. CO-197, PR-2)
  - free_text: any remaining descriptive text not captured above

Respond ONLY with this JSON (no markdown, no explanation):
{{
  "intent": "<one of the intent names, or 'unknown'>",
  "entities": {{
    "patient_id": "<P-XXXX or null>",
    "encounter_id": "<ENC-... or null>",
    "prescription_id": "<RX-... or null>",
    "invoice_id": "<INV-... or null>",
    "claim_id": "<CLM-... or null>",
    "admission_id": "<ADM-... or null>",
    "policy_id": "<POL-... or null>",
    "department": "<dept name or null>",
    "amount": <float or null>,
    "code": "<CPT or billing code or null>",
    "provider_name": "<insurance company name or null>",
    "policy_number": "<policy/member number or null>",
    "policy_type": "<primary|secondary|tertiary or null>",
    "plan_name": "<plan name or null>",
    "icd10_code": "<ICD-10 code or null>",
    "denial_code": "<denial reason code or null>",
    "free_text": "<remaining context or null>"
  }},
  "rbac_allowed": <true|false>,
  "rbac_reason": "<one sentence>",
  "confidence": <0.0 to 1.0>
}}"""

    user_message = f'User query: "{action}"'
    raw = _call_llm_sync(system_prompt, user_message)
    parsed = _extract_json(raw) if raw else None

    if parsed:
        # Validate intent is one of the known ones
        if parsed.get("intent") not in intent_names:
            parsed["intent"] = "unknown"
        # Ensure all required keys exist
        parsed.setdefault("intent", "unknown")
        parsed.setdefault("entities", {})
        parsed.setdefault("rbac_allowed", False)
        parsed.setdefault("rbac_reason", "Could not determine access")
        parsed.setdefault("confidence", 0.5)

        logger.info(
            f"[AgentLLM] {agent_name}: intent={parsed['intent']}, "
            f"rbac={parsed['rbac_allowed']}, conf={parsed['confidence']:.2f}, "
            f"entities={parsed['entities']}"
        )
        return parsed

    # LLM failed — safe fallback
    logger.error(f"[AgentLLM] {agent_name}: LLM failed, returning safe fallback")
    return {
        "intent": "unknown",
        "entities": {},
        "rbac_allowed": False,
        "rbac_reason": "Could not parse your request. Please try again.",
        "confidence": 0.0,
    }
