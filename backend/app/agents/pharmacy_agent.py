"""
Pharmacy DB Agent — Medication inventory database AI agent.

Inherits SqlAgentBase to answer ANY natural-language question about the
`pharmacy` table using DeepSeek-R1-generated SQL.

Tables owned:
  pharmacy (drug_id, drug_name, generic_name, category, unit, quantity_in_stock,
            reorder_level, expiry_date, controlled_substance, requires_prescription,
            price_per_unit, supplier, last_restocked, is_available)

Handles free-form questions like:
  - "Which drugs need reordering?"
  - "Is paracetamol available?"
  - "Show controlled substances with low stock"
  - "What is the total inventory value?"
  - "Which drugs expire within 30 days?"
  - "List all antibiotics in stock"
"""

import json
import logging
import re
from datetime import datetime, timezone

import openai

from app.agents.sql_agent_base import SqlAgentBase
from app.config import settings

logger = logging.getLogger(__name__)

PHARMACY_TABLE = "pharmacy"

# ---------------------------------------------------------------------------
# Intent classifier prompt
# ---------------------------------------------------------------------------
_INTENT_PROMPT = """You are a hospital pharmacy AI assistant.
Classify the user query into ONE of these intents:

  reorder_check  - user wants to see which drugs need reordering (stock <= reorder_level)
  availability   - user asks if a specific drug is available
  general_status - user wants a complete pharmacy inventory overview
  sql_query      - all other data questions about drugs, stock, expiry, price, etc.

Respond ONLY in this exact JSON format — no markdown, no text outside JSON:
{"intent": "<intent_name>", "drug_name": "<drug name if mentioned, else null>"}"""


class PharmacyAgent(SqlAgentBase):
    """
    Pharmacy Departmental DB Agent.

    All natural-language questions are translated by DeepSeek-R1 into
    PostgreSQL SELECT statements and executed against the `pharmacy` table.
    Legacy mock data has been removed; all queries hit the live Supabase table.
    """

    def __init__(self):
        super().__init__(
            department="pharmacy",
            name="Pharmacy DB Agent",
            tables=[PHARMACY_TABLE],
        )

    # ── Entry point ───────────────────────────────────────────────────────────

    def handle(self, task: dict) -> dict:
        action  = task.get("action", "").strip()
        context = task.get("context", {})

        if not action:
            return self._get_general_status()

        intent_data = self._classify_intent(action)
        intent    = intent_data.get("intent", "sql_query")
        drug_name = intent_data.get("drug_name")

        if intent == "reorder_check":
            return self._answer_with_sql(
                "SELECT drug_name, quantity_in_stock, reorder_level, unit, supplier "
                "FROM pharmacy WHERE quantity_in_stock <= reorder_level ORDER BY quantity_in_stock ASC"
            )
        if intent == "availability" and drug_name:
            return self._answer_with_sql(
                f"SELECT drug_name, quantity_in_stock, unit, is_available, requires_prescription "
                f"FROM pharmacy WHERE lower(drug_name) LIKE lower('%{drug_name}%') LIMIT 10"
            )
        if intent == "general_status":
            return self._get_general_status()
        return self._answer_with_sql(action)

    # ── Intent classifier ─────────────────────────────────────────────────────

    def _classify_intent(self, query: str) -> dict:
        try:
            client = openai.OpenAI(
                api_key=settings.high_reasoning_api_key,
                base_url=settings.openrouter_base_url,
            )
            resp = client.chat.completions.create(
                model=settings.high_reasoning_model,
                messages=[
                    {"role": "system", "content": _INTENT_PROMPT},
                    {"role": "user",   "content": query},
                ],
                max_tokens=80,
                temperature=0.0,
            )
            raw = resp.choices[0].message.content.strip()
            raw = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL | re.IGNORECASE).strip()
            raw = re.sub(r"```(?:json)?", "", raw, flags=re.IGNORECASE).replace("```", "").strip()
            return json.loads(re.search(r"\{.*\}", raw, re.DOTALL).group())
        except Exception as e:
            logger.warning(f"Pharmacy intent classification failed: {e}")
            q = query.lower()
            if any(k in q for k in ["reorder", "low stock", "need to order"]):
                return {"intent": "reorder_check"}
            if any(k in q for k in ["available", "in stock", "do we have"]):
                return {"intent": "availability", "drug_name": None}
            return {"intent": "sql_query"}

    # ── Structured aggregate: General Status ──────────────────────────────────

    def _get_general_status(self) -> dict:
        """Aggregate pharmacy overview — total drugs, low stock, controlled substances."""
        try:
            sb = self._db()
            res = sb.table(PHARMACY_TABLE).select(
                "drug_name,quantity_in_stock,reorder_level,is_available,"
                "controlled_substance,expiry_date"
            ).execute()
            rows = res.data or []

            total   = len(rows)
            low     = [r for r in rows if r.get("quantity_in_stock", 0) <= r.get("reorder_level", 0)]
            unavail = sum(1 for r in rows if not r.get("is_available"))
            ctrl    = sum(1 for r in rows if r.get("controlled_substance"))

            result = {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "inventory": {
                    "total_drugs": total,
                    "low_stock_count": len(low),
                    "unavailable_count": unavail,
                    "controlled_substances": ctrl,
                },
                "low_stock_drugs": [r.get("drug_name") for r in low],
            }
            alerts = [f"LOW STOCK: {r['drug_name']} ({r.get('quantity_in_stock',0)} left)" for r in low]
            msg = f"Pharmacy: {total} drug(s) | {len(low)} need reordering"
            return self._alert(result, alerts, msg) if alerts else self._success(result, msg)
        except Exception as e:
            logger.error(f"Pharmacy general status failed: {e}")
            return self._error(f"Failed to retrieve pharmacy status: {str(e)}")


# Singleton registered at startup
pharmacy_agent = PharmacyAgent()
