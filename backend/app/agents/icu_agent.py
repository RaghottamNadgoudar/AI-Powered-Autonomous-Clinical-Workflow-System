"""
ICU DB Agent — Intensive Care Unit database AI agent.

Inherits SqlAgentBase to answer ANY natural-language question about the
`icubeds` table using DeepSeek-R1-generated SQL.

Tables owned:
  icubeds (bed_id, bed_number, ward, department, bed_type, icubeds_status,
           patient_id, admission_datetime, discharge_datetime,
           ventilator_required, ventilator_equipped, monitor_equipped,
           acuity_score, attending_nurse, attending_doctor)

In addition to free-form SQL queries, this agent also handles the
structured ACTION intents that require DB writes:
  allocate_bed   → find available bed, mark it occupied
  general_status → aggregate overview (fast, structured)
"""

import json
import logging
import re
from datetime import datetime, timezone
from typing import Optional

import openai

from app.agents.sql_agent_base import SqlAgentBase
from app.config import settings

logger = logging.getLogger(__name__)

ICU_TABLE      = "icubeds"
ICU_STATUS_COL = "icubeds_status"
ICU_ESCALATION = 0.85

# ---------------------------------------------------------------------------
# Intent classifier prompt — maps NL query to structured intent name
# ---------------------------------------------------------------------------
_INTENT_PROMPT = """You are an ICU operations AI assistant.
Classify the user query into ONE of these intents:

  allocate_bed      - user wants to admit a patient or assign/reserve a bed
  general_status    - user wants a complete ICU overview (beds + ventilators)
  sql_query         - all other questions (bed counts, ward stats, nurse info, etc.)

Respond ONLY in this exact JSON format — no markdown, no text outside JSON:
{"intent": "<intent_name>"}"""


class ICUAgent(SqlAgentBase):
    """
    ICU Departmental DB Agent.

    Simple queries → DeepSeek R1 generates SQL → exec_sql_read RPC → answer.
    Write actions (allocate_bed) → structured Supabase UPDATE.
    """

    def __init__(self):
        super().__init__(
            department="icu",
            name="ICU DB Agent",
            tables=[ICU_TABLE],
        )

    # ── Entry point ───────────────────────────────────────────────────────────

    def handle(self, task: dict) -> dict:
        action   = task.get("action", "").strip()
        context  = task.get("context", {})
        priority = task.get("priority", "medium")

        if not action:
            return self._get_general_status()

        intent = self._classify_intent(action)

        if intent == "allocate_bed":
            return self._allocate_bed(context, priority)
        if intent == "general_status":
            return self._get_general_status()
        # Default: translate NL → SQL → execute
        return self._answer_with_sql(action)

    # ── Intent classifier (fast, small output) ────────────────────────────────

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
            raw = resp.choices[0].message.content.strip()
            raw = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL | re.IGNORECASE).strip()
            raw = re.sub(r"```(?:json)?", "", raw, flags=re.IGNORECASE).replace("```", "").strip()
            data = json.loads(re.search(r"\{.*\}", raw, re.DOTALL).group())
            return data.get("intent", "sql_query")
        except Exception as e:
            logger.warning(f"ICU intent classification failed: {e}")
            return self._fallback_intent(query)

    def _fallback_intent(self, q: str) -> str:
        q = q.lower()
        if any(k in q for k in ["admit", "allocate", "assign bed", "book bed"]):
            return "allocate_bed"
        if any(k in q for k in ["overview", "general", "status", "summary"]):
            return "general_status"
        return "sql_query"

    # ── Write action: Allocate bed ────────────────────────────────────────────

    def _allocate_bed(self, context: dict, priority: str) -> dict:
        """Find first available ICU bed and mark it occupied."""
        try:
            sb = self._db()
            res = (
                sb.table(ICU_TABLE)
                .select("bed_id,bed_number,ward")
                .eq(ICU_STATUS_COL, "available")
                .limit(1)
                .execute()
            )
            if not res.data:
                return self._alert(
                    {"available_beds": 0},
                    ["No ICU beds currently available. Consider step-down transfers."],
                    "No ICU beds available",
                )
            bed = res.data[0]
            patient_id = context.get("patient_id") or f"PT-{datetime.now().strftime('%H%M%S')}"
            sb.table(ICU_TABLE).update({
                ICU_STATUS_COL: "occupied",
                "patient_id": patient_id,
                "admission_datetime": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            }).eq("bed_id", bed["bed_id"]).execute()

            return self._success(
                {
                    "bed_assigned": bed["bed_id"],
                    "bed_number":   bed["bed_number"],
                    "ward":         bed["ward"],
                    "patient_id":   patient_id,
                },
                f"Bed {bed['bed_id']} ({bed['ward']}) allocated to patient {patient_id}",
            )
        except Exception as e:
            logger.error(f"ICU bed allocation failed: {e}")
            return self._error(f"Bed allocation failed: {str(e)}")

    # ── Structured aggregate: General Status ──────────────────────────────────

    def _get_general_status(self) -> dict:
        """Fast aggregate overview of the ICU (beds + ventilators + wards)."""
        try:
            sb = self._db()
            res = sb.table(ICU_TABLE).select(
                f"{ICU_STATUS_COL},ventilator_equipped,ventilator_required,ward"
            ).execute()
            rows = res.data or []

            total       = len(rows)
            available   = sum(1 for r in rows if r[ICU_STATUS_COL] == "available")
            occupied    = sum(1 for r in rows if r[ICU_STATUS_COL] == "occupied")
            maintenance = sum(1 for r in rows if r[ICU_STATUS_COL] == "maintenance")
            utilization = round((occupied / total) * 100, 1) if total else 0
            v_equipped  = sum(1 for r in rows if r.get("ventilator_equipped"))
            v_in_use    = sum(1 for r in rows
                              if r.get("ventilator_equipped") and r[ICU_STATUS_COL] == "occupied")
            wards       = sorted({r["ward"] for r in rows if r.get("ward")})

            result = {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "beds": {
                    "total": total, "available": available,
                    "occupied": occupied, "maintenance": maintenance,
                    "utilization_pct": utilization,
                },
                "ventilators": {
                    "total_equipped": v_equipped,
                    "in_use": v_in_use,
                    "available": v_equipped - v_in_use,
                },
                "wards": wards,
                "critical_threshold_reached": utilization >= ICU_ESCALATION * 100,
            }
            msg = (
                f"ICU: {available} bed(s) available | "
                f"{utilization}% occupied | "
                f"{v_equipped - v_in_use} ventilator(s) free"
            )
            alerts = []
            if utilization >= ICU_ESCALATION * 100:
                alerts.append(f"CRITICAL: ICU at {utilization}% — CMO required.")
            if v_equipped and (v_equipped - v_in_use) == 0:
                alerts.append("WARNING: All ventilator-equipped beds are occupied.")
            return self._alert(result, alerts, msg) if alerts else self._success(result, msg)
        except Exception as e:
            logger.error(f"ICU general status failed: {e}")
            return self._error(f"Failed to retrieve ICU status: {str(e)}")


# Singleton registered at startup
icu_agent = ICUAgent()
