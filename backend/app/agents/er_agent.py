"""
ER DB Agent — Emergency Room database AI agent.

Inherits SqlAgentBase to answer ANY natural-language question about the
`er` table using DeepSeek-R1-generated SQL.

Tables owned:
  er (visit_id, patient_id, arrival_datetime, triage_level, triage_description,
      chief_complaint, attending_physician, nurse_assigned, wait_time_minutes,
      disposition, discharge_datetime, diagnosis, diagnosis_code)

Handles free-form questions like:
  - "How many ER patients are currently waiting?"
  - "What is the average wait time right now?"
  - "Show patients with triage level 1"
  - "How many patients were discharged today?"
  - "Who is the attending physician for the most critical cases?"
"""

import json
import logging
import re
from datetime import datetime, timezone

import openai

from app.agents.sql_agent_base import SqlAgentBase
from app.config import settings

logger = logging.getLogger(__name__)

ER_TABLE = "er"

# ---------------------------------------------------------------------------
# Intent classifier prompt
# ---------------------------------------------------------------------------
_INTENT_PROMPT = """You are an Emergency Room operations AI assistant.
Classify the user query into ONE of these intents:

  sql_query      - any data question about ER patients, wait times, triage, dispositions
  general_status - user wants a complete ER overview

Respond ONLY in this exact JSON format — no markdown, no text outside JSON:
{"intent": "<intent_name>"}"""


class ERAgent(SqlAgentBase):
    """
    Emergency Room Departmental DB Agent.

    All natural-language questions are translated by DeepSeek-R1 into
    PostgreSQL SELECT statements and executed against the `er` table.
    """

    def __init__(self):
        super().__init__(
            department="er",
            name="Emergency Room DB Agent",
            tables=[ER_TABLE],
        )

    # ── Entry point ───────────────────────────────────────────────────────────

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

        # ── Use SemanticRouter complexity if available ─────────────────────────
        if complexity == "write_action":
            # ER write actions (admit patient, etc.) fall through to SQL
            return self._answer_with_sql(sql_question, context)

        if not complexity:
            intent = self._classify_intent(sql_question)
            if intent == "general_status":
                return self._get_general_status()

        return self._answer_with_sql(sql_question, context)


    # ── Keyword routing — deterministic ─────────────────────────────────────────────

    def _keyword_route(self, query: str):
        """
        Zero-LLM routing for common ER queries. Returns response or None.
        """
        q = query.lower()

        # Waiting / active patient count
        waiting_patterns = [
            "how many er patients", "number of er patients",
            "how many patients waiting", "patients waiting",
            "how many patients are waiting", "er patient count",
            "er patients waiting", "waiting patients",
        ]
        if any(p in q for p in waiting_patterns):
            return self._count_active_patients()

        # Average wait time
        wait_time_patterns = [
            "average wait", "avg wait", "wait time", "waiting time",
            "how long", "mean wait",
        ]
        if any(p in q for p in wait_time_patterns):
            return self._get_average_wait()

        # Triage breakdown
        triage_patterns = [
            "triage", "triage level", "triage breakdown",
        ]
        if any(p in q for p in triage_patterns):
            return self._get_triage_breakdown()

        # General overview
        overview_patterns = [
            "er status", "er overview", "er summary", "general status",
        ]
        if any(p in q for p in overview_patterns):
            return self._get_general_status()

        return None

    def _count_active_patients(self) -> dict:
        """Count patients currently admitted (not discharged/transferred)."""
        try:
            sb = self._db()
            # Active = admitted to ER (not discharged, transferred, deceased, or AMA)
            res = (
                sb.table(ER_TABLE)
                .select("visit_id", count="exact")
                .eq("disposition", "admitted")
                .execute()
            )
            count = res.count if res.count is not None else len(res.data or [])
            return self._success(
                {"count": count, "status": "admitted"},
                f"count: {count}  (for: ER patients currently admitted/active)",
            )
        except Exception as e:
            logger.error(f"ER patient count failed: {e}")
            return self._error(f"Failed to count ER patients: {str(e)}")

    def _get_average_wait(self) -> dict:
        """Return average wait time in minutes from the ER table."""
        try:
            sb = self._db()
            res = sb.table(ER_TABLE).select("wait_time_minutes").execute()
            rows = res.data or []
            times = [r["wait_time_minutes"] for r in rows if r.get("wait_time_minutes") is not None]
            avg = round(sum(times) / len(times), 1) if times else 0
            return self._success(
                {"average_wait_minutes": avg, "sample_size": len(times)},
                f"Average ER wait time: {avg} minutes (based on {len(times)} visits)",
            )
        except Exception as e:
            logger.error(f"ER average wait failed: {e}")
            return self._error(f"Failed to calculate average wait: {str(e)}")

    def _get_triage_breakdown(self) -> dict:
        """Return triage level distribution."""
        try:
            sb = self._db()
            res = sb.table(ER_TABLE).select("triage_level", count="exact").execute()
            rows = res.data or []
            breakdown = {}
            for r in rows:
                lvl = f"Level {r.get('triage_level', 'unknown')}"
                breakdown[lvl] = breakdown.get(lvl, 0) + 1
            return self._success(
                {"triage_breakdown": breakdown},
                "Triage breakdown: " + ", ".join(f"{k}: {v}" for k, v in sorted(breakdown.items())),
            )
        except Exception as e:
            logger.error(f"ER triage breakdown failed: {e}")
            return self._error(f"Failed to get triage breakdown: {str(e)}")

    # ── Intent classifier ──────────────────────────────────────────────────────────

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
                max_tokens=80,
                temperature=0.0,
            )
            content = resp.choices[0].message.content
            if not content:
                logger.warning("ER intent classification failed: LLM returned None")
                q = query.lower()
                if any(k in q for k in ["overview", "general", "status", "summary"]):
                    return "general_status"
                return "sql_query"
            raw = content.strip()
            raw = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL | re.IGNORECASE).strip()
            raw = re.sub(r"```(?:json)?", "", raw, flags=re.IGNORECASE).replace("```", "").strip()
            data = json.loads(re.search(r"\{.*\}", raw, re.DOTALL).group())
            return data.get("intent", "sql_query")
        except Exception as e:
            logger.warning(f"ER intent classification failed: {e}")
            q = query.lower()
            if any(k in q for k in ["overview", "general", "status", "summary"]):
                return "general_status"
            return "sql_query"

    # ── Structured aggregate: General Status ──────────────────────────────────

    def _get_general_status(self) -> dict:
        """Aggregate ER overview — visit count, average wait, triage breakdown."""
        try:
            sb = self._db()
            res = sb.table(ER_TABLE).select(
                "triage_level,wait_time_minutes,disposition,arrival_datetime"
            ).execute()
            rows = res.data or []

            total = len(rows)
            active = sum(
                1 for r in rows
                if str(r.get("disposition", "")).lower()
                not in {"discharged", "transferred", "deceased", "left ama"}
            )
            avg_wait = (
                round(sum(r.get("wait_time_minutes", 0) or 0 for r in rows) / total, 1)
                if total else 0
            )
            triage_counts = {}
            for r in rows:
                lvl = str(r.get("triage_level", "unknown"))
                triage_counts[lvl] = triage_counts.get(lvl, 0) + 1

            result = {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "visits": {
                    "total": total,
                    "active": active,
                    "average_wait_minutes": avg_wait,
                },
                "triage_breakdown": triage_counts,
            }
            alerts = []
            if avg_wait > 60:
                alerts.append(f"WARNING: Average ER wait time is {avg_wait} minutes (>60 min).")
            msg = (
                f"ER Status: {total} visit(s) | {active} active | "
                f"avg wait {avg_wait} min"
            )
            return self._alert(result, alerts, msg) if alerts else self._success(result, msg)
        except Exception as e:
            logger.error(f"ER general status failed: {e}")
            return self._error(f"Failed to retrieve ER status: {str(e)}")


# Singleton registered at startup
er_agent = ERAgent()
