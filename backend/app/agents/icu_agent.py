"""
ICU Agent — manages Intensive Care Unit operations.

Reads from the live Supabase `icubeds` table (200 rows).
Uses DeepSeek-R1 to classify natural language queries into structured intents,
then executes the corresponding Supabase query.

Table: icubeds
  bed_id, bed_number, ward, department, bed_type,
  icubeds_status (available | occupied | maintenance),
  patient_id, admission_datetime, discharge_datetime,
  ventilator_required (bool), ventilator_equipped (bool),
  monitor_equipped (bool), acuity_score (int),
  attending_nurse, attending_doctor

Supported intents (classified by DeepSeek-R1):
  bed_availability    → COUNT beds by icubeds_status
  ward_breakdown      → GROUP BY ward, icubeds_status
  ventilator_status   → ventilator_equipped / ventilator_required stats
  acuity_report       → patients ranked by acuity_score DESC
  allocate_bed        → find available bed, mark occupied
  transfer_candidates → low-acuity (≤4) occupied beds
  escalation_check    → utilization %, alert if ≥ 85%
  general_status      → combined overview (default)
"""

import json
import logging
import re
from datetime import datetime, timezone
from typing import Optional

import openai

from app.agents.base_agent import BaseAgent
from app.config import settings

logger = logging.getLogger(__name__)

# ── Constants ─────────────────────────────────────────────────────────────────
ICU_ESCALATION_THRESHOLD = 0.85   # 85% occupancy triggers CMO alert
ICU_TABLE = "icubeds"              # Supabase table name
ICU_STATUS_COL = "icubeds_status"  # status column name

# ── DeepSeek-R1 intent classification prompt ──────────────────────────────────
INTENT_SYSTEM_PROMPT = """You are an ICU operations AI assistant.
Classify the user query into ONE of these intents:

  bed_availability    - asking about vacant/available/free/empty beds, bed counts
  ward_breakdown      - asking about beds grouped by ward (NICU, SICU, PICU, MICU)
  ventilator_status   - asking about ventilators or breathing equipment
  acuity_report       - asking about patient acuity scores, severity, critical patients
  allocate_bed        - requesting to admit a patient or allocate/assign a bed
  transfer_candidates - asking which patients can be transferred or discharged to step-down
  escalation_check    - asking about ICU utilization %, capacity alerts, thresholds
  general_status      - general ICU overview or status (use as default)

Respond ONLY in this exact JSON format — no markdown, no text outside JSON:
{
  "intent": "<intent_name>",
  "context": {
    "patient_id": "<if a specific patient ID is mentioned, else null>",
    "ward": "<if a specific ward is mentioned, else null>"
  }
}"""


class ICUAgent(BaseAgent):
    """
    ICU Departmental Agent — DB-backed, DeepSeek-R1 powered.

    Routes natural language queries through DeepSeek-R1 intent classification,
    then executes the matching Supabase query against the live `icubeds` table.
    All mock data has been removed; this agent reads only from the database.
    """

    def __init__(self):
        super().__init__(department="icu", name="ICU Operations Agent")

    # ── handle() — wired in a later commit ───────────────────────────────────

    def handle(self, task: dict) -> dict:
        """Classify the query with DeepSeek-R1, then dispatch to the correct DB method."""
        action = task.get("action", "")
        context = task.get("context", {})
        priority = task.get("priority", "medium")

        if not action:
            return self._get_general_status()

        intent_data = self._classify_intent(action)
        intent = intent_data.get("intent", "general_status")
        nl_context = intent_data.get("context", {})
        merged_ctx = {**nl_context, **context}

        dispatch_map = {
            "bed_availability":    lambda: self._get_bed_availability(),
            "ward_breakdown":      lambda: self._get_ward_breakdown(merged_ctx.get("ward")),
            "ventilator_status":   lambda: self._get_ventilator_status(),
            "acuity_report":       lambda: self._get_acuity_report(),
            "allocate_bed":        lambda: self._allocate_bed(merged_ctx, priority),
            "transfer_candidates": lambda: self._get_transfer_candidates(),
            "escalation_check":    lambda: self._check_escalation(),
            "general_status":      lambda: self._get_general_status(),
        }

        handler = dispatch_map.get(intent, dispatch_map["general_status"])
        return handler()

    # ── Supabase client helper ────────────────────────────────────────────────

    def _db(self):
        """Return an authenticated Supabase client instance."""
        from app.services.supabase_client import get_supabase
        return get_supabase()


# Singleton ICU agent — registered with dispatcher at startup
icu_agent = ICUAgent()
