"""
Surgery DB Agent — Operating Room database AI agent.

Inherits SqlAgentBase to answer ANY natural-language question about the
`surgery` table (if it exists) using DeepSeek-R1-generated SQL.

When no surgery table is configured in the database, the agent falls back
to the original structured OR-schedule logic using in-memory data.

Tables owned (if present):
  surgery — configured via department_tables at setup time

Handles free-form questions like:
  - "How many surgeries are scheduled today?"
  - "Which ORs are available right now?"
  - "Show all scheduled surgeries for Dr. Smith"
  - "What procedures are planned for the afternoon?"
"""

import json
import logging
import re
import uuid
from datetime import datetime, timezone, timedelta

import openai

from app.agents.sql_agent_base import SqlAgentBase
from app.config import settings

logger = logging.getLogger(__name__)

# In-memory fallback OR schedule (used when no DB table exists)
_OR_SCHEDULE: list[dict] = []
_EQUIPMENT: dict[str, dict] = {
    "OR-1": {"status": "available",    "next_available": None},
    "OR-2": {"status": "occupied",     "next_available": (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()},
    "OR-3": {"status": "available",    "next_available": None},
    "OR-4": {"status": "maintenance",  "next_available": (datetime.now(timezone.utc) + timedelta(hours=6)).isoformat()},
}

_INTENT_PROMPT = """You are a hospital surgery scheduling AI assistant.
Classify the user query into ONE of these intents:

  schedule_surgery - user wants to book or schedule a new surgery
  get_or_status    - user asks about OR room availability, status, or schedule
  sql_query        - all other data questions about surgeries, procedures, etc.

Respond ONLY in this exact JSON format — no markdown, no text outside JSON:
{"intent": "<intent_name>"}"""


class SurgeryAgent(SqlAgentBase):
    """
    Surgery Departmental DB Agent.

    If a `surgery` table exists in the database, queries are translated by
    DeepSeek-R1 into SQL.  Otherwise the agent uses in-memory OR scheduling.
    """

    def __init__(self):
        super().__init__(
            department="surgery",
            name="Surgery DB Agent",
            tables=[],
        )

    # ── Entry point ───────────────────────────────────────────────────────────

    def handle(self, task: dict) -> dict:
        action         = task.get("action", "").strip()
        context        = task.get("context", {})
        complexity     = task.get("complexity", "")
        original_query = task.get("original_query", "").strip()

        sql_question = original_query if original_query else action

        if not action:
            return self._get_or_status()

        self._discover_surgery_tables()

        # Use SemanticRouter's complexity when available
        if complexity == "write_action":
            return self._schedule_surgery(context)

        if not complexity:
            # SemanticRouter not used — fall back to internal classifier
            intent = self._classify_intent(sql_question)
            if intent == "schedule_surgery":
                return self._schedule_surgery(context)
            if intent == "get_or_status":
                return self._get_or_status()

        if self.tables:
            return self._answer_with_sql(sql_question, context)
        return self._get_or_status()


    # ── Table discovery ───────────────────────────────────────────────────────

    def _discover_surgery_tables(self):
        if self.tables:
            return
        try:
            sb = self._db()
            res = sb.rpc("exec_sql_read", {
                "query": (
                    "SELECT table_name FROM information_schema.tables "
                    "WHERE table_schema = 'public' "
                    "AND (table_name LIKE '%surgery%' OR table_name LIKE '%surg%') "
                    "ORDER BY table_name LIMIT 5"
                )
            }).execute()
            data = res.data or []
            if isinstance(data, str):
                data = json.loads(data)
            self.tables = [r.get("table_name") for r in data if r.get("table_name")]
            if self.tables:
                self._schema_cache = None
                logger.info(f"Surgery agent discovered tables: {self.tables}")
        except Exception as e:
            logger.warning(f"Surgery table discovery failed: {e}")

    # ── Intent classifier ─────────────────────────────────────────────────────

    def _classify_intent(self, query: str) -> str:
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
                max_tokens=80, temperature=0.0,
            )
            content = resp.choices[0].message.content
            if not content:
                logger.warning("Surgery intent classification failed: LLM returned None")
                q = query.lower()
                if any(k in q for k in ["schedule", "book", "request surgery"]):
                    return "schedule_surgery"
                return "get_or_status"
            raw = content.strip()
            raw = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL | re.IGNORECASE).strip()
            raw = re.sub(r"```(?:json)?", "", raw, flags=re.IGNORECASE).replace("```", "").strip()
            data = json.loads(re.search(r"\{.*\}", raw, re.DOTALL).group())
            return data.get("intent", "get_or_status")
        except Exception as e:
            logger.warning(f"Surgery intent classification failed: {e}")
            q = query.lower()
            if any(k in q for k in ["schedule", "book", "request surgery"]):
                return "schedule_surgery"
            return "get_or_status"

    # ── Actions ───────────────────────────────────────────────────────────────

    def _get_or_status(self) -> dict:
        available = [k for k, v in _EQUIPMENT.items() if v["status"] == "available"]
        alerts = []
        if not available:
            alerts.append("WARNING: No operating rooms currently available.")
        result = {
            "operating_rooms": _EQUIPMENT,
            "available_count": len(available),
            "scheduled_surgeries": len(_OR_SCHEDULE),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        if alerts:
            return self._alert(result, alerts, "No ORs available")
        return self._success(result, f"OR status: {len(available)} room(s) available")

    def _schedule_surgery(self, context: dict) -> dict:
        available_ors = [k for k, v in _EQUIPMENT.items() if v["status"] == "available"]
        if not available_ors:
            return self._alert(
                {"available_ors": 0},
                ["No operating rooms available. Surgery cannot be scheduled immediately."],
                "Surgery scheduling failed",
            )
        surgery_id = f"SRG-{uuid.uuid4().hex[:6].upper()}"
        or_room    = available_ors[0]
        scheduled  = context.get("scheduled_time",
                                  (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat())
        entry = {
            "surgery_id":     surgery_id,
            "patient_id":     context.get("patient_id", "unknown"),
            "surgeon":        context.get("surgeon", "unassigned"),
            "procedure":      context.get("procedure", "unspecified"),
            "or_room":        or_room,
            "scheduled_time": scheduled,
            "status":         "scheduled",
            "created_at":     datetime.now(timezone.utc).isoformat(),
        }
        _OR_SCHEDULE.append(entry)
        _EQUIPMENT[or_room]["status"] = "reserved"
        return self._success(entry, f"Surgery {surgery_id} scheduled in {or_room}")


# Singleton registered at startup
surgery_agent = SurgeryAgent()
