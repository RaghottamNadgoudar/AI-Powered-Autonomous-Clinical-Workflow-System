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

    # Known drug names for keyword matching (avoid LLM for common queries)
    _DRUG_KEYWORDS = [
        "paracetamol", "ibuprofen", "amoxicillin", "morphine", "insulin",
        "vancomycin", "heparin", "fentanyl", "metformin", "aspirin",
        "omeprazole", "atorvastatin", "lisinopril", "amlodipine", "ciprofloxacin",
        "azithromycin", "ceftriaxone", "diazepam", "lorazepam", "metoprolol",
        "warfarin", "prednisone", "dexamethasone", "furosemide", "salbutamol",
        "ranitidine", "pantoprazole", "cetirizine",
    ]

    def handle(self, task: dict) -> dict:
        action         = task.get("action", "").strip()
        context        = task.get("context", {})
        complexity     = task.get("complexity", "")
        original_query = task.get("original_query", "").strip()

        sql_question = original_query if original_query else action

        if not action:
            return self._get_general_status()

        # ── Fast keyword routing — deterministic, no LLM call ─────────────────
        shortcut = self._keyword_route(sql_question)
        if shortcut:
            return shortcut

        # ── Skip LLM classifier if SemanticRouter already classified ──────────
        if complexity in ("data_lookup", "write_action"):
            # All pharmacy data/write queries go to DeepSeek R1 for SQL
            return self._answer_with_sql(sql_question, context)

        # Fallback: use internal LLM classifier (SemanticRouter not used)
        intent_data = self._classify_intent(sql_question)
        intent = intent_data.get("intent", "sql_query")
        if intent == "reorder_check":
            return self._check_reorder()
        if intent == "general_status":
            return self._get_general_status()
        return self._answer_with_sql(sql_question, context)


    # ── Keyword routing — deterministic (aggregates only) ─────────────────────

    def _keyword_route(self, query: str):
        """
        Deterministic routing for AGGREGATE/OPERATIONAL pharmacy queries only.

        Drug-specific availability/stock queries are NOT handled here.
        They fall through to _answer_with_sql() so DeepSeek R1 can write
        precise SQL with correct ILIKE / dosage matching (e.g. 'dolo 650',
        'diazepam 5mg', 'amoxicillin 500mg capsule').
        """
        q = query.lower()

        # ── Reorder / low stock (aggregate — no specific drug name needed) ──────
        reorder_patterns = [
            "reorder", "low stock", "need to order", "running low",
            "needs reordering", "below reorder",
        ]
        if any(p in q for p in reorder_patterns):
            return self._check_reorder()

        # ── Expiry (aggregate — no specific drug name needed) ──────────────────
        expiry_patterns = ["expir", "expired", "expiring soon"]
        if any(p in q for p in expiry_patterns):
            return self._check_expiring()

        # ── General inventory overview ──────────────────────────────────────────
        overview_patterns = [
            "pharmacy status", "pharmacy overview", "inventory overview",
            "pharmacy summary", "drug inventory",
        ]
        if any(p in q for p in overview_patterns):
            return self._get_general_status()

        # Everything else (drug availability, dosage, brand names, stock counts
        # for specific drugs, controlled substance check) → DeepSeek R1
        return None

    def _check_drug_availability(self, drug_name: str) -> dict:
        """Check availability of a specific drug by name."""
        try:
            sb = self._db()
            res = (
                sb.table(PHARMACY_TABLE)
                .select("drug_name, quantity_in_stock, unit, is_available, requires_prescription")
                .ilike("drug_name", f"%{drug_name}%")
                .limit(10)
                .execute()
            )
            rows = res.data or []
            if not rows:
                return self._success(
                    {"drug": drug_name, "found": False},
                    f"No entries found for '{drug_name}' in pharmacy inventory.",
                )
            available = [r for r in rows if r.get("is_available")]
            total_stock = sum(r.get("quantity_in_stock", 0) for r in rows)
            msg = (
                f"{drug_name}: {len(available)}/{len(rows)} entries in stock | "
                f"total qty: {total_stock} | "
                f"prescription required: {rows[0].get('requires_prescription', 'N/A')}"
            )
            return self._success(
                {"drug": drug_name, "entries": rows, "total_stock": total_stock,
                 "available_count": len(available)},
                msg,
            )
        except Exception as e:
            logger.error(f"Pharmacy drug check failed: {e}")
            return self._error(f"Failed to check {drug_name}: {str(e)}")

    def _check_reorder(self) -> dict:
        """Find all drugs that need reordering (stock <= reorder level)."""
        try:
            sb = self._db()
            res = (
                sb.table(PHARMACY_TABLE)
                .select("drug_name, quantity_in_stock, reorder_level, unit, supplier")
                .execute()
            )
            rows = res.data or []
            need_reorder = [
                r for r in rows
                if (r.get("quantity_in_stock", 0) or 0) <= (r.get("reorder_level", 0) or 0)
            ]
            msg = f"{len(need_reorder)} drug(s) need reordering out of {len(rows)} total."
            return self._success(
                {"drugs_needing_reorder": need_reorder, "count": len(need_reorder)},
                msg,
            )
        except Exception as e:
            logger.error(f"Pharmacy reorder check failed: {e}")
            return self._error(f"Failed to check reorder list: {str(e)}")

    def _check_expiring(self) -> dict:
        """Find drugs expiring within 30 days."""
        try:
            from datetime import datetime, timedelta
            sb = self._db()
            res = sb.table(PHARMACY_TABLE).select("drug_name, expiry_date, quantity_in_stock").execute()
            rows = res.data or []
            cutoff = (datetime.now() + timedelta(days=30)).strftime("%Y-%m-%d")
            expiring = [
                r for r in rows
                if r.get("expiry_date") and str(r["expiry_date"]) <= cutoff
            ]
            msg = f"{len(expiring)} drug(s) expiring within 30 days."
            return self._success(
                {"expiring_drugs": expiring, "count": len(expiring)},
                msg,
            )
        except Exception as e:
            logger.error(f"Pharmacy expiry check failed: {e}")
            return self._error(f"Failed to check expiring drugs: {str(e)}")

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
            content = resp.choices[0].message.content
            if not content:
                logger.warning("Pharmacy intent classification failed: LLM returned None")
                q = query.lower()
                if any(k in q for k in ["reorder", "low stock", "need to order"]):
                    return {"intent": "reorder_check"}
                if any(k in q for k in ["available", "in stock", "do we have"]):
                    return {"intent": "availability", "drug_name": None}
                return {"intent": "sql_query"}
            raw = content.strip()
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
