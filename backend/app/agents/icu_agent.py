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

    # ── Core Request Handler ──────────────────────────────────────────────────

    def handle(self, task: dict) -> dict:
        """
        Entry point called by the orchestrator dispatcher.

        Flow:
          1. Extract action (NL query) from task dict
          2. Call DeepSeek-R1 via _classify_intent() to get structured intent
          3. Merge LLM context with orchestrator context
          4. Dispatch to the matching DB query method
          5. Return BaseAgent-standard response: {status, department, message, result, alerts}
        """
        action   = task.get("action", "")
        context  = task.get("context", {})
        priority = task.get("priority", "medium")

        if not action:
            return self._get_general_status()

        intent_data = self._classify_intent(action)
        intent      = intent_data.get("intent", "general_status")
        nl_context  = intent_data.get("context", {})
        merged_ctx  = {**nl_context, **context}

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
        logger.info(f"ICU Agent dispatch: intent={intent!r} action={action[:60]!r}")
        return handler()

    # ── Supabase client helper ────────────────────────────────────────────────

    def _db(self):
        """Return an authenticated Supabase client instance."""
        from app.services.supabase_client import get_supabase
        return get_supabase()

    # ── DeepSeek-R1 Intent Classifier ────────────────────────────────────────

    def _classify_intent(self, query: str) -> dict:
        """
        Call DeepSeek-R1 to classify the user's NL query into a structured intent.
        Falls back to keyword matching if the LLM call fails.
        """
        try:
            client = openai.OpenAI(
                api_key=settings.high_reasoning_api_key,
                base_url=settings.openrouter_base_url,
            )
            response = client.chat.completions.create(
                model=settings.high_reasoning_model,
                messages=[
                    {"role": "system", "content": INTENT_SYSTEM_PROMPT},
                    {"role": "user", "content": query},
                ],
                max_tokens=200,
                temperature=0.0,
            )
            raw = response.choices[0].message.content.strip()
            # Strip DeepSeek <think>...</think> reasoning tags
            raw = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL).strip()
            # Strip markdown code fences
            if "```json" in raw:
                raw = raw.split("```json")[1].split("```")[0].strip()
            elif "```" in raw:
                raw = raw.split("```")[1].split("```")[0].strip()
            json_match = re.search(r"\{.*\}", raw, re.DOTALL)
            if json_match:
                return json.loads(json_match.group())
        except Exception as e:
            logger.warning(f"ICU intent classification failed: {e}")
        return self._fallback_intent(query)

    def _fallback_intent(self, query: str) -> dict:
        """
        Keyword-based intent classification used when the DeepSeek-R1 call fails.
        Mirrors the same intent set so the dispatch_map always resolves.
        """
        q = query.lower()
        if any(kw in q for kw in ["ventilator", "vent", "breathing", "intubat"]):
            return {"intent": "ventilator_status", "context": {}}
        if any(kw in q for kw in ["ward", "nicu", "sicu", "picu", "micu", "icu-b"]):
            return {"intent": "ward_breakdown", "context": {}}
        if any(kw in q for kw in ["acuity", "severity", "critical patient", "score"]):
            return {"intent": "acuity_report", "context": {}}
        if any(kw in q for kw in ["admit", "allocate", "assign bed", "book bed"]):
            return {"intent": "allocate_bed", "context": {}}
        if any(kw in q for kw in ["transfer", "step-down", "discharge candidate", "move out"]):
            return {"intent": "transfer_candidates", "context": {}}
        if any(kw in q for kw in ["utilization", "threshold", "escalat", "capacity alert"]):
            return {"intent": "escalation_check", "context": {}}
        if any(kw in q for kw in ["vacant", "available", "empty", "free", "how many bed", "number of bed"]):
            return {"intent": "bed_availability", "context": {}}
        return {"intent": "general_status", "context": {}}

    # ── DB Query: Bed Availability ────────────────────────────────────────────

    def _get_bed_availability(self) -> dict:
        """
        Query icubeds table and return counts by status.
        Triggers escalation alert if occupancy >= 85%.
        """
        try:
            sb = self._db()
            res = sb.table(ICU_TABLE).select(ICU_STATUS_COL).execute()
            rows = res.data or []

            total = len(rows)
            available = sum(1 for r in rows if r[ICU_STATUS_COL] == "available")
            occupied  = sum(1 for r in rows if r[ICU_STATUS_COL] == "occupied")
            maintenance = sum(1 for r in rows if r[ICU_STATUS_COL] == "maintenance")
            utilization = round((occupied / total) * 100, 1) if total else 0

            result = {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "beds": {
                    "total": total,
                    "available": available,
                    "occupied": occupied,
                    "maintenance": maintenance,
                    "utilization_pct": utilization,
                },
            }
            msg = (
                f"{available} ICU bed(s) available out of {total} total "
                f"({utilization}% occupied)"
            )
            if utilization >= ICU_ESCALATION_THRESHOLD * 100:
                return self._alert(
                    result,
                    [f"CRITICAL: ICU at {utilization}% occupancy "
                     f"(threshold {int(ICU_ESCALATION_THRESHOLD * 100)}%). "
                     "CMO notification required."],
                    msg,
                )
            return self._success(result, msg)

        except Exception as e:
            logger.error(f"ICU bed availability query failed: {e}")
            return self._error(f"Failed to retrieve ICU bed data: {str(e)}")


    # ── DB Query: Ward Breakdown ──────────────────────────────────────────────

    def _get_ward_breakdown(self, ward_filter: Optional[str] = None) -> dict:
        """
        Return bed counts grouped by ward.
        Optional ward_filter narrows to a specific ward (case-insensitive).
        """
        try:
            sb = self._db()
            query = sb.table(ICU_TABLE).select(f"ward,{ICU_STATUS_COL}")
            if ward_filter:
                query = query.ilike("ward", f"%{ward_filter}%")
            res = query.execute()
            rows = res.data or []

            breakdown: dict = {}
            for row in rows:
                ward = row.get("ward") or "Unknown"
                status = row.get(ICU_STATUS_COL, "unknown")
                if ward not in breakdown:
                    breakdown[ward] = {"available": 0, "occupied": 0, "maintenance": 0, "total": 0}
                breakdown[ward][status] = breakdown[ward].get(status, 0) + 1
                breakdown[ward]["total"] += 1

            return self._success(
                {"ward_breakdown": breakdown, "wards_count": len(breakdown)},
                f"ICU bed breakdown across {len(breakdown)} ward(s)",
            )
        except Exception as e:
            logger.error(f"ICU ward breakdown query failed: {e}")
            return self._error(f"Failed to retrieve ward breakdown: {str(e)}")

    # ── DB Query: Ventilator Status ───────────────────────────────────────────

    def _get_ventilator_status(self) -> dict:
        """
        Derive ventilator stats from icubeds columns:
          ventilator_equipped — bed has a ventilator attached
          ventilator_required — patient on this bed needs a ventilator
        'In use' = equipped bed that is currently occupied.
        """
        try:
            sb = self._db()
            res = sb.table(ICU_TABLE).select(
                f"{ICU_STATUS_COL},ventilator_equipped,ventilator_required"
            ).execute()
            rows = res.data or []

            equipped   = sum(1 for r in rows if r.get("ventilator_equipped"))
            required   = sum(1 for r in rows if r.get("ventilator_required"))
            in_use     = sum(1 for r in rows
                            if r.get("ventilator_equipped") and r[ICU_STATUS_COL] == "occupied")
            available  = equipped - in_use

            result = {
                "ventilators": {
                    "beds_with_ventilator": equipped,
                    "currently_in_use": in_use,
                    "available": available,
                    "patients_requiring_ventilator": required,
                }
            }
            msg = f"{available} ventilator-equipped bed(s) available (of {equipped} total)"
            if available == 0:
                return self._alert(
                    result,
                    ["WARNING: All ventilator-equipped beds are occupied."],
                    msg,
                )
            return self._success(result, msg)

        except Exception as e:
            logger.error(f"ICU ventilator query failed: {e}")
            return self._error(f"Failed to retrieve ventilator data: {str(e)}")

    # ── DB Query: Patient Acuity Report ──────────────────────────────────────

    def _get_acuity_report(self) -> dict:
        """
        Return occupied beds sorted by acuity_score DESC (most critical first).
        Acuity scale: 8-10 = critical, 6-7 = high, 4-5 = medium, 1-3 = low.
        """
        try:
            sb = self._db()
            res = (
                sb.table(ICU_TABLE)
                .select(
                    "bed_id,ward,patient_id,acuity_score,"
                    "attending_doctor,attending_nurse,admission_datetime"
                )
                .eq(ICU_STATUS_COL, "occupied")
                .order("acuity_score", desc=True)
                .limit(20)
                .execute()
            )
            rows = res.data or []

            for row in rows:
                score = row.get("acuity_score") or 0
                if score >= 8:
                    row["risk_level"] = "critical"
                elif score >= 6:
                    row["risk_level"] = "high"
                elif score >= 4:
                    row["risk_level"] = "medium"
                else:
                    row["risk_level"] = "low"

            critical_count = sum(1 for r in rows if r.get("risk_level") == "critical")
            result = {"patients": rows, "count": len(rows), "critical_count": critical_count}
            msg = f"ICU acuity report: {len(rows)} patients, {critical_count} critical"
            if critical_count:
                return self._alert(
                    result,
                    [f"{critical_count} patient(s) at CRITICAL acuity — immediate review required."],
                    msg,
                )
            return self._success(result, msg)

        except Exception as e:
            logger.error(f"ICU acuity report query failed: {e}")
            return self._error(f"Failed to retrieve acuity report: {str(e)}")


    # ── DB Write: Allocate Bed ────────────────────────────────────────────────

    def _allocate_bed(self, context: dict, priority: str) -> dict:
        """
        Find the first available ICU bed and mark it as occupied.
        Updates icubeds: status → occupied, patient_id, admission_datetime.
        Falls back to suggesting transfer candidates if no beds are free.
        """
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
                candidates = self._get_transfer_candidates()
                return self._alert(
                    {"available_beds": 0,
                     "transfer_candidates": candidates.get("result", {}).get("candidates", [])},
                    ["No ICU beds available. Transfer candidates identified."],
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
                {"bed_assigned": bed["bed_id"],
                 "bed_number": bed["bed_number"],
                 "ward": bed["ward"],
                 "patient_id": patient_id},
                f"Bed {bed['bed_id']} ({bed['ward']}) allocated to patient {patient_id}",
            )
        except Exception as e:
            logger.error(f"ICU bed allocation failed: {e}")
            return self._error(f"Failed to allocate ICU bed: {str(e)}")


    # ── DB Query: Transfer Candidates ─────────────────────────────────────────

    def _get_transfer_candidates(self) -> dict:
        """
        Identify occupied beds with low acuity (score ≤ 4) as step-down candidates.
        These patients may be safely transferred to free up ICU capacity.
        """
        try:
            sb = self._db()
            res = (
                sb.table(ICU_TABLE)
                .select(
                    "bed_id,ward,patient_id,acuity_score,"
                    "attending_doctor,admission_datetime"
                )
                .eq(ICU_STATUS_COL, "occupied")
                .lte("acuity_score", 4)
                .order("acuity_score", desc=False)
                .execute()
            )
            rows = res.data or []
            for row in rows:
                row["transfer_recommendation"] = "Step-down unit"

            return self._success(
                {"candidates": rows, "count": len(rows)},
                f"{len(rows)} patient(s) identified as step-down transfer candidates (acuity ≤ 4)",
            )
        except Exception as e:
            logger.error(f"ICU transfer candidates query failed: {e}")
            return self._error(f"Failed to retrieve transfer candidates: {str(e)}")


    # ── DB Query: Escalation Check ────────────────────────────────────────────

    def _check_escalation(self) -> dict:
        """
        Compute ICU utilization % from the live DB.
        Fires a structured CMO escalation alert if occupancy >= 85%.
        Also surfaces transfer candidates when threshold is crossed.
        """
        try:
            sb = self._db()
            res = sb.table(ICU_TABLE).select(ICU_STATUS_COL).execute()
            rows = res.data or []

            total = len(rows)
            occupied = sum(1 for r in rows if r[ICU_STATUS_COL] == "occupied")
            utilization = round((occupied / total) * 100, 1) if total else 0
            threshold_reached = utilization >= ICU_ESCALATION_THRESHOLD * 100

            candidates = []
            if threshold_reached:
                transfer_res = self._get_transfer_candidates()
                candidates = transfer_res.get("result", {}).get("candidates", [])

            result = {
                "triggered_at": datetime.now(timezone.utc).isoformat(),
                "utilization_pct": utilization,
                "threshold_pct": int(ICU_ESCALATION_THRESHOLD * 100),
                "threshold_reached": threshold_reached,
                "occupied": occupied,
                "total": total,
                "transfer_candidates_count": len(candidates),
                "recommended_actions": [
                    "Notify CMO immediately",
                    "Review stable patients for step-down transfer",
                    "Alert Surgery to pause elective procedures",
                    "Activate overflow protocol for post-op patients",
                ] if threshold_reached else [],
            }
            msg = f"ICU utilization at {utilization}%"
            if threshold_reached:
                return self._alert(
                    result,
                    [
                        f"ESCALATION: ICU at {utilization}% "
                        f"(threshold {int(ICU_ESCALATION_THRESHOLD * 100)}%)",
                        "CMO notification required",
                    ],
                    msg,
                )
            return self._success(result, f"{msg} — within normal range")

        except Exception as e:
            logger.error(f"ICU escalation check failed: {e}")
            return self._error(f"Failed to run escalation check: {str(e)}")


    # ── DB Query: General ICU Status Overview ─────────────────────────────────

    def _get_general_status(self) -> dict:
        """
        Default ICU overview — single Supabase query returning:
          beds:        total / available / occupied / maintenance / utilization_pct
          ventilators: total_equipped / in_use / available
          wards:       list of distinct ward names
          alerts:      escalation and ventilator warnings if thresholds breached
        """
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
                    "total": total,
                    "available": available,
                    "occupied": occupied,
                    "maintenance": maintenance,
                    "utilization_pct": utilization,
                },
                "ventilators": {
                    "total_equipped": v_equipped,
                    "in_use": v_in_use,
                    "available": v_equipped - v_in_use,
                },
                "wards": wards,
                "critical_threshold_reached": utilization >= ICU_ESCALATION_THRESHOLD * 100,
            }
            msg = (
                f"ICU Status: {available} bed(s) available | "
                f"{utilization}% occupied | "
                f"{v_equipped - v_in_use} ventilator(s) free"
            )
            alerts = []
            if utilization >= ICU_ESCALATION_THRESHOLD * 100:
                alerts.append(
                    f"CRITICAL: ICU at {utilization}% "
                    f"(threshold {int(ICU_ESCALATION_THRESHOLD * 100)}%). CMO required."
                )
            if v_equipped - v_in_use == 0:
                alerts.append("WARNING: All ventilator-equipped beds are occupied.")
            if alerts:
                return self._alert(result, alerts, msg)
            return self._success(result, msg)

        except Exception as e:
            logger.error(f"ICU general status query failed: {e}")
            return self._error(f"Failed to retrieve ICU status: {str(e)}")


# Singleton ICU agent — registered with dispatcher at startup
icu_agent = ICUAgent()
