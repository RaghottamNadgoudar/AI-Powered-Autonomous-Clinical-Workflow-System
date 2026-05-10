"""
Consensus Router — Dual-model voting system for intelligent query routing.

ARCHITECTURE:
  1. Both HIGH and LOW reasoning models independently vote on the routing department
  2. If they AGREE → route immediately (high confidence)
  3. If they DISAGREE → HIGH reasoning model gets a fresh tiebreaker vote
  4. The tiebreaker vote includes both models' reasoning for context
  5. If any model fails → the other model's vote is used as fallback

This replaces the fragile regex pattern-matching system with LLM intelligence
that handles typos, spelling mistakes, and ambiguous queries correctly.
"""

import json
import asyncio
import logging
import time
from typing import Optional

from app.core.llm.router import IntentRouter, intent_router
from app.config import settings

logger = logging.getLogger(__name__)

# Compact routing prompt — tells the model exactly what departments exist
# and asks for a single JSON response with department + reasoning.
def _build_routing_prompt(available_departments: list[str]) -> str:
    """Build the system prompt for routing decisions."""
    dept_list = ", ".join(f'"{d}"' for d in available_departments)

    return f"""You are a clinical hospital query router. Your ONLY job is to decide which department should handle a query.

Available departments: [{dept_list}]

Department descriptions:
- "query": ALL data retrieval (show, list, find, count, status, lookup of patients, beds, staff, visits, records by ID)
- "hr": Creating/hiring/onboarding NEW staff members (doctors, nurses, employees)
- "config": System configuration, creating custom roles
- "db": Creating database agents, connecting external databases
- "admission": Admitting patients to wards, allocating/assigning beds, physical placement
- "encounter": Clinical visits — creating encounters, closing encounters, adding diagnoses, ENC- records
- "billing": Financial — charges, invoices, claims, payments, insurance, CLM-/INV-/POL- records
- "prescription": Generating or viewing prescriptions for patients, RX- records
- "icu": Direct ICU department queries (only if no action verb like create/admit/generate)
- "er": Direct ER department queries (only if no action verb)
- "surgery": Direct surgery department queries
- "pharmacy": Direct pharmacy department queries
- "radiology": Direct radiology department queries
- "lab": Direct laboratory department queries

ROUTING RULES (follow strictly):
1. "admit patient" / "allocate bed" / "assign bed" → "admission"
2. "create encounter" / "close encounter" / "add diagnosis" / "ENC-" → "encounter"
3. "generate prescription" / "write prescription" / "RX-" → "prescription"
4. "add charge" / "generate invoice" / "submit claim" / "post payment" / "insurance" / "CLM-" / "INV-" / "POL-" → "billing"
5. "create doctor" / "add nurse" / "hire staff" / "onboard" → "hr"
6. "create role" / "custom role" → "config"
7. "create agent" / "new database" → "db"
8. "show" / "list" / "find" / "how many" / "count" / "who is" / "status" / any data lookup → "query"
9. "discharge patient" → "admission"
10. For ambiguous queries, prefer "query" as the safe default

Respond ONLY with this JSON (no markdown, no explanation):
{{"department": "<slug>", "confidence": <0.0-1.0>, "reason": "<one line>"}}"""


# List of all routable departments
ALL_DEPARTMENTS = [
    "query", "hr", "config", "db", "admission", "encounter",
    "billing", "prescription", "icu", "er", "surgery",
    "pharmacy", "radiology", "lab",
]


class ConsensusRouter:
    """
    Dual-model consensus routing engine.
    
    Both HIGH and LOW models vote independently on which department
    should handle a query. If they agree, we route immediately.
    If they disagree, the HIGH model gets a tiebreaker vote.
    """

    def __init__(self, router: IntentRouter):
        self.router = router
        self._routing_prompt = _build_routing_prompt(ALL_DEPARTMENTS)

    async def _get_vote(
        self,
        query: str,
        user_role: str,
        user_department: str,
        tier: str,
        label: str,
    ) -> dict:
        """
        Get a single routing vote from a model.
        
        Returns:
            {"department": str, "confidence": float, "reason": str, "model": str, "latency_ms": float}
        """
        self.router.initialize()

        user_prompt = (
            f"User role: {user_role}\n"
            f"User department: {user_department}\n"
            f"Query: {query}\n\n"
            "Route this query to the correct department. Respond ONLY with JSON."
        )

        start = time.time()
        try:
            response = await self.router.route_query(
                query=user_prompt,
                messages=[{"role": "user", "content": user_prompt}],
                force_tier=tier,
                system_prompt=self._routing_prompt,
            )
            latency = (time.time() - start) * 1000

            # Parse JSON from response
            content = response.content.strip()
            # Strip markdown fences if present
            if "```json" in content:
                content = content.split("```json")[1].split("```")[0].strip()
            elif "```" in content:
                content = content.split("```")[1].split("```")[0].strip()
            
            # Extract JSON object
            start_idx = content.find("{")
            end_idx = content.rfind("}")
            if start_idx != -1 and end_idx != -1:
                content = content[start_idx:end_idx + 1]

            parsed = json.loads(content)
            dept = parsed.get("department", "query")
            confidence = float(parsed.get("confidence", 0.5))
            reason = parsed.get("reason", "")

            # Validate department
            if dept not in ALL_DEPARTMENTS:
                logger.warning(f"[{label}] Invalid department '{dept}', falling back to 'query'")
                dept = "query"
                confidence = 0.3

            logger.info(
                f"[ConsensusRouter] {label} vote: {dept} "
                f"(confidence={confidence:.2f}, {latency:.0f}ms) — {reason}"
            )
            return {
                "department": dept,
                "confidence": confidence,
                "reason": reason,
                "model": response.model,
                "latency_ms": round(latency, 1),
            }

        except Exception as e:
            latency = (time.time() - start) * 1000
            logger.error(f"[ConsensusRouter] {label} vote FAILED ({latency:.0f}ms): {e}")
            return {
                "department": "__error__",
                "confidence": 0.0,
                "reason": str(e),
                "model": "error",
                "latency_ms": round(latency, 1),
            }

    async def route(
        self,
        query: str,
        user_role: str,
        user_department: str,
    ) -> dict:
        """
        Get consensus routing decision from both models.
        
        Returns:
            {
                "department": str,
                "method": "consensus" | "tiebreaker" | "fallback",
                "high_vote": dict,
                "low_vote": dict,
                "tiebreaker_vote": dict | None,
                "total_latency_ms": float,
            }
        """
        start_total = time.time()

        # ── Phase 1: Both models vote in parallel ─────────────────────────────
        high_task = self._get_vote(query, user_role, user_department, "high_reasoning", "HIGH")
        low_task  = self._get_vote(query, user_role, user_department, "low_reasoning",  "LOW")

        high_vote, low_vote = await asyncio.gather(high_task, low_task)

        # ── Handle failures ───────────────────────────────────────────────────
        high_failed = high_vote["department"] == "__error__"
        low_failed  = low_vote["department"] == "__error__"

        if high_failed and low_failed:
            # Both failed — fallback to user's own department
            logger.error("[ConsensusRouter] Both models failed! Falling back to query agent.")
            return {
                "department": "query",
                "method": "fallback_both_failed",
                "high_vote": high_vote,
                "low_vote": low_vote,
                "tiebreaker_vote": None,
                "total_latency_ms": round((time.time() - start_total) * 1000, 1),
            }

        if high_failed:
            logger.warning("[ConsensusRouter] HIGH model failed, using LOW vote only.")
            return {
                "department": low_vote["department"],
                "method": "fallback_high_failed",
                "high_vote": high_vote,
                "low_vote": low_vote,
                "tiebreaker_vote": None,
                "total_latency_ms": round((time.time() - start_total) * 1000, 1),
            }

        if low_failed:
            logger.warning("[ConsensusRouter] LOW model failed, using HIGH vote only.")
            return {
                "department": high_vote["department"],
                "method": "fallback_low_failed",
                "high_vote": high_vote,
                "low_vote": low_vote,
                "tiebreaker_vote": None,
                "total_latency_ms": round((time.time() - start_total) * 1000, 1),
            }

        # ── Phase 2: Compare votes ───────────────────────────────────────────
        if high_vote["department"] == low_vote["department"]:
            # CONSENSUS — both agree
            logger.info(
                f"[ConsensusRouter] ✅ CONSENSUS: both models agree on '{high_vote['department']}'"
            )
            return {
                "department": high_vote["department"],
                "method": "consensus",
                "high_vote": high_vote,
                "low_vote": low_vote,
                "tiebreaker_vote": None,
                "total_latency_ms": round((time.time() - start_total) * 1000, 1),
            }

        # ── Phase 3: DISAGREEMENT — tiebreaker from HIGH model ────────────────
        logger.warning(
            f"[ConsensusRouter] ⚠️ DISAGREEMENT: HIGH={high_vote['department']} vs LOW={low_vote['department']}. "
            f"Requesting tiebreaker from HIGH model..."
        )

        tiebreaker_prompt = (
            f"Two routing models DISAGREE on where to send this query.\n\n"
            f"Query: {query}\n"
            f"User role: {user_role}, department: {user_department}\n\n"
            f"Model A voted: \"{high_vote['department']}\" (reason: {high_vote['reason']})\n"
            f"Model B voted: \"{low_vote['department']}\" (reason: {low_vote['reason']})\n\n"
            f"You are the tiebreaker. Carefully analyze the query and decide "
            f"the correct department. Consider the original query text very carefully.\n\n"
            f"Respond ONLY with JSON: {{\"department\": \"<slug>\", \"confidence\": <0-1>, \"reason\": \"<one line>\"}}"
        )

        tiebreaker_start = time.time()
        try:
            tb_response = await self.router.route_query(
                query=tiebreaker_prompt,
                messages=[{"role": "user", "content": tiebreaker_prompt}],
                force_tier="high_reasoning",
                system_prompt=self._routing_prompt,
            )
            tb_latency = (time.time() - tiebreaker_start) * 1000

            content = tb_response.content.strip()
            if "```json" in content:
                content = content.split("```json")[1].split("```")[0].strip()
            elif "```" in content:
                content = content.split("```")[1].split("```")[0].strip()
            start_idx = content.find("{")
            end_idx = content.rfind("}")
            if start_idx != -1 and end_idx != -1:
                content = content[start_idx:end_idx + 1]

            tb_parsed = json.loads(content)
            tb_dept = tb_parsed.get("department", "query")
            if tb_dept not in ALL_DEPARTMENTS:
                tb_dept = "query"

            tiebreaker_vote = {
                "department": tb_dept,
                "confidence": float(tb_parsed.get("confidence", 0.7)),
                "reason": tb_parsed.get("reason", ""),
                "model": tb_response.model,
                "latency_ms": round(tb_latency, 1),
            }

            logger.info(
                f"[ConsensusRouter] 🏆 TIEBREAKER: '{tb_dept}' "
                f"(confidence={tiebreaker_vote['confidence']:.2f}, {tb_latency:.0f}ms)"
            )

            return {
                "department": tb_dept,
                "method": "tiebreaker",
                "high_vote": high_vote,
                "low_vote": low_vote,
                "tiebreaker_vote": tiebreaker_vote,
                "total_latency_ms": round((time.time() - start_total) * 1000, 1),
            }

        except Exception as e:
            logger.error(f"[ConsensusRouter] Tiebreaker failed: {e}. Using HIGH vote.")
            return {
                "department": high_vote["department"],
                "method": "tiebreaker_failed",
                "high_vote": high_vote,
                "low_vote": low_vote,
                "tiebreaker_vote": {"department": "__error__", "reason": str(e)},
                "total_latency_ms": round((time.time() - start_total) * 1000, 1),
            }


# Singleton
consensus_router = ConsensusRouter(intent_router)
