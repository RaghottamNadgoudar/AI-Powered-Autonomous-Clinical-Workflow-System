"""
Consensus Router — Dual-model voting system for intelligent query routing.

ARCHITECTURE:
  1. Both HIGH and LOW reasoning models independently vote on the routing department
  2. If they AGREE → route immediately (high confidence)
  3. If they DISAGREE → HIGH reasoning model gets a fresh tiebreaker vote
  4. The tiebreaker vote includes both models' reasoning for context
  5. If any model fails → the other model's vote is used as fallback

Departments are fully dynamic:
  - SYSTEM departments (query, hr, config, db, admission, encounter, billing,
    prescription) are always available and have fixed descriptions.
  - HOSPITAL departments (ICU, ER, Surgery, Pharmacy, etc.) are loaded from
    the Supabase `departments` table at runtime.
  - Any custom department a hospital creates is automatically included.
  - The routing prompt is rebuilt whenever the department list changes.
"""

import json
import asyncio
import logging
import time
from typing import Optional

from app.core.llm.router import IntentRouter, intent_router

logger = logging.getLogger(__name__)


# ── System departments ─────────────────────────────────────────────────────
# These are always present regardless of hospital configuration.
# They are virtual routing slugs handled by dedicated agents.
SYSTEM_DEPARTMENTS: dict[str, str] = {
    "query":        "ALL data retrieval — show, list, find, count, status, lookup patients/beds/staff/visits/records/drugs/inventory by ID or name. The ONLY agent that reads data. Default for any read-only request.",
    "hr":           "Creating, hiring, onboarding NEW staff members (doctors, nurses, employees). NOT for querying staff data.",
    "config":       "System configuration, creating custom roles, hospital setup.",
    "db":           "Creating database agents, connecting to external databases.",
    "admission":    "Admitting patients to wards, allocating/assigning beds, physical placement, discharging patients.",
    "encounter":    "Clinical visits — creating encounters, closing encounters, adding diagnoses, looking up ENC- records.",
    "billing":      "Financial — charges, invoices, claims, payments, insurance policies, eligibility verification, prior authorization, denial management, EOB/RA generation, UB-04/CMS-1500 forms. CLM-/INV-/POL-/PA- records.",
    "prescription": "Generating or saving NEW prescriptions for patients. RX- records. NOT for viewing existing ones.",
}

# Routing rules injected into the prompt regardless of hospital departments
ROUTING_RULES = """
ROUTING RULES — follow strictly in this priority order:

## ALWAYS → "query" (read-only data access, no exceptions):
- Any question about availability, stock, inventory, count, price, status, list, show, find, lookup, how many, who is
- Drug/medication availability: "is X available", "do we have X", "stock of X", "how much X"
- Patient data: "show patient", "find patient", "patient P-XXXX"
- Bed status: "how many beds", "which beds are free", "ICU capacity"
- Staff lookup: "who is on duty", "find doctor", "attending physician for"
- Records lookup: any ID lookup (P-, ER-, ICU-, RX-, ENC-, CLM-, INV-)
- ANY sentence that is asking for INFORMATION (not performing an action)

## ONLY route to a specific action department when the query EXPLICITLY requests that operation:
- "admit patient" / "allocate bed" / "discharge" → "admission"
- "create encounter" / "close encounter" / "add diagnosis" → "encounter"
- "generate prescription" / "write prescription" / "prescribe" (new) → "prescription"
- "add charge" / "generate invoice" / "submit claim" / "post payment" / "verify eligibility" / "prior auth" / "record denial" / "appeal claim" / "generate eob" / "ub-04" / "cms-1500" / "patient statement" → "billing"
- "create doctor" / "add nurse" / "hire" / "onboard" / "new staff" → "hr"
- "create role" / "system config" → "config"
- "create database agent" / "connect database" → "db"
- "order drug" / "dispense medication" / "drug interaction check" → route to pharmacy dept slug

## AMBIGUOUS → ALWAYS default to "query"

EXAMPLES:
- "Is Fentanyl 50mcg/mL available?" → "query" (availability = data read)
- "How many paracetamol tablets in stock?" → "query" (stock count = data read)
- "Show pharmacy inventory" → "query" (list = data read)
- "Who is attending physician for ER-00001?" → "query"
- "How many ICU beds are available?" → "query"
- "Generate prescription for P-10003" → "prescription"
- "Admit patient to ICU" → "admission"
- "Order 10 vials of morphine" → pharmacy dept slug
- "Check drug interaction between warfarin and aspirin" → pharmacy dept slug
""".strip()

# ── Department cache ───────────────────────────────────────────────────────
# Avoids hitting the database on every single routing call.
# TTL of 60 seconds — new departments appear within 1 minute.

_DEPT_CACHE: Optional[list[dict]] = None
_DEPT_CACHE_EXPIRES: float = 0.0
_DEPT_CACHE_TTL: float = 60.0   # seconds


def _load_hospital_departments() -> list[dict]:
    """
    Load custom hospital departments from Supabase (synchronous).
    Returns a list of {"slug": str, "display_name": str, "description": str}.
    Falls back to empty list if Supabase is unreachable.
    """
    global _DEPT_CACHE, _DEPT_CACHE_EXPIRES

    now = time.time()
    if _DEPT_CACHE is not None and now < _DEPT_CACHE_EXPIRES:
        return _DEPT_CACHE

    try:
        from app.services.supabase_client import get_supabase
        sb = get_supabase()
        rows = (
            sb.table("departments")
            .select("slug, display_name, description")
            .eq("is_active", True)
            .execute()
            .data or []
        )
        _DEPT_CACHE = rows
        _DEPT_CACHE_EXPIRES = now + _DEPT_CACHE_TTL
        logger.debug(f"[ConsensusRouter] Loaded {len(rows)} hospital departments from DB")
        return rows
    except Exception as e:
        logger.warning(f"[ConsensusRouter] Could not load departments from DB: {e}")
        _DEPT_CACHE = []
        _DEPT_CACHE_EXPIRES = now + 10.0   # retry after 10s on failure
        return []


def _build_routing_prompt(
    hospital_depts: list[dict],
) -> tuple[str, list[str]]:
    """
    Build the routing system prompt dynamically.

    Returns:
        (prompt_str, valid_slugs_list)
        valid_slugs_list is used to validate model responses.
    """
    # Combine system + hospital departments into one ordered list
    all_slugs: list[str] = list(SYSTEM_DEPARTMENTS.keys())
    dept_descriptions: dict[str, str] = dict(SYSTEM_DEPARTMENTS)

    for dept in hospital_depts:
        slug = dept.get("slug", "").strip()
        display = dept.get("display_name", slug)
        desc = dept.get("description") or f"{display} department — queries specific to {display}"
        if slug and slug not in dept_descriptions:
            all_slugs.append(slug)
            dept_descriptions[slug] = f"{display} department — {desc}"

    dept_list_str = ", ".join(f'"{s}"' for s in all_slugs)

    # Build descriptions section
    desc_lines = "\n".join(
        f'- "{slug}": {desc}'
        for slug, desc in dept_descriptions.items()
    )

    prompt = f"""You are a clinical hospital query router. Your ONLY job is to decide which department should handle a query.

Available departments: [{dept_list_str}]

Department descriptions:
{desc_lines}

{ROUTING_RULES}

Respond ONLY with this JSON (no markdown, no extra text):
{{"department": "<slug>", "confidence": <0.0-1.0>, "reason": "<one line>"}}"""

    return prompt, all_slugs


class ConsensusRouter:
    """
    Dual-model consensus routing engine.

    Both HIGH and LOW models vote independently on which department
    should handle a query. If they agree, we route immediately.
    If they disagree, the HIGH model gets a tiebreaker vote.

    Department list is loaded dynamically from the database on every call
    (cached for 60s) so new hospital departments are automatically included.
    """

    def __init__(self, router: IntentRouter):
        self.router = router

    def _get_current_prompt_and_slugs(self) -> tuple[str, list[str]]:
        """Build the routing prompt using the current department list."""
        hospital_depts = _load_hospital_departments()
        return _build_routing_prompt(hospital_depts)

    async def _get_vote(
        self,
        query: str,
        user_role: str,
        user_department: str,
        tier: str,
        label: str,
        routing_prompt: str,
        valid_slugs: list[str],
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
                system_prompt=routing_prompt,
            )
            latency = (time.time() - start) * 1000

            # Parse JSON from response
            content = (response.content or "").strip()
            if "```json" in content:
                content = content.split("```json")[1].split("```")[0].strip()
            elif "```" in content:
                content = content.split("```")[1].split("```")[0].strip()
            start_idx = content.find("{")
            end_idx = content.rfind("}")
            if start_idx != -1 and end_idx != -1:
                content = content[start_idx:end_idx + 1]

            parsed = json.loads(content)
            dept = parsed.get("department", "query")
            confidence = float(parsed.get("confidence", 0.5))
            reason = parsed.get("reason", "")

            # Validate against actual department list (including custom ones)
            if dept not in valid_slugs:
                logger.warning(
                    f"[{label}] Invalid department '{dept}' (not in valid list), "
                    f"falling back to 'query'"
                )
                dept = "query"
                confidence = 0.3

            logger.info(
                f"[ConsensusRouter] {label} vote: '{dept}' "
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
                "method": "consensus" | "tiebreaker" | "fallback_*",
                "high_vote": dict,
                "low_vote": dict,
                "tiebreaker_vote": dict | None,
                "valid_departments": list[str],
                "total_latency_ms": float,
            }
        """
        start_total = time.time()

        # Load dynamic department list once per call (uses cache)
        routing_prompt, valid_slugs = self._get_current_prompt_and_slugs()

        logger.debug(
            f"[ConsensusRouter] Routing '{query[:60]}' against "
            f"{len(valid_slugs)} departments: {valid_slugs}"
        )

        # ── Phase 1: Both models vote in parallel ──────────────────────────
        high_task = self._get_vote(
            query, user_role, user_department,
            "high_reasoning", "HIGH", routing_prompt, valid_slugs
        )
        low_task = self._get_vote(
            query, user_role, user_department,
            "low_reasoning", "LOW", routing_prompt, valid_slugs
        )

        high_vote, low_vote = await asyncio.gather(high_task, low_task)

        # ── Handle failures ────────────────────────────────────────────────
        high_failed = high_vote["department"] == "__error__"
        low_failed  = low_vote["department"] == "__error__"

        if high_failed and low_failed:
            logger.error("[ConsensusRouter] Both models failed! Falling back to query.")
            return {
                "department": "query",
                "method": "fallback_both_failed",
                "high_vote": high_vote,
                "low_vote": low_vote,
                "tiebreaker_vote": None,
                "valid_departments": valid_slugs,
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
                "valid_departments": valid_slugs,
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
                "valid_departments": valid_slugs,
                "total_latency_ms": round((time.time() - start_total) * 1000, 1),
            }

        # ── Phase 2: Compare votes ─────────────────────────────────────────
        if high_vote["department"] == low_vote["department"]:
            logger.info(
                f"[ConsensusRouter] ✅ CONSENSUS: both agree on "
                f"'{high_vote['department']}'"
            )
            return {
                "department": high_vote["department"],
                "method": "consensus",
                "high_vote": high_vote,
                "low_vote": low_vote,
                "tiebreaker_vote": None,
                "valid_departments": valid_slugs,
                "total_latency_ms": round((time.time() - start_total) * 1000, 1),
            }

        # ── Phase 3: DISAGREEMENT — tiebreaker from HIGH model ─────────────
        logger.warning(
            f"[ConsensusRouter] ⚠️ DISAGREEMENT: "
            f"HIGH='{high_vote['department']}' vs LOW='{low_vote['department']}'. "
            f"Tiebreaker requested..."
        )

        tiebreaker_prompt = (
            f"Two routing models DISAGREE on where to send this query.\n\n"
            f"Query: {query}\n"
            f"User role: {user_role}, home department: {user_department}\n\n"
            f"Model A (high-reasoning) voted: \"{high_vote['department']}\" "
            f"(reason: {high_vote['reason']})\n"
            f"Model B (low-reasoning) voted: \"{low_vote['department']}\" "
            f"(reason: {low_vote['reason']})\n\n"
            f"You are the tiebreaker. Read the query very carefully. "
            f"Choose the single most correct department from the available list.\n\n"
            f"Respond ONLY with JSON: "
            f'{{\"department\": \"<slug>\", \"confidence\": <0-1>, \"reason\": \"<one line>\"}}'
        )

        tb_start = time.time()
        try:
            tb_response = await self.router.route_query(
                query=tiebreaker_prompt,
                messages=[{"role": "user", "content": tiebreaker_prompt}],
                force_tier="high_reasoning",
                system_prompt=routing_prompt,
            )
            tb_latency = (time.time() - tb_start) * 1000

            content = (tb_response.content or "").strip()
            if "```json" in content:
                content = content.split("```json")[1].split("```")[0].strip()
            elif "```" in content:
                content = content.split("```")[1].split("```")[0].strip()
            s = content.find("{")
            e = content.rfind("}")
            if s != -1 and e != -1:
                content = content[s:e + 1]

            tb_parsed = json.loads(content)
            tb_dept = tb_parsed.get("department", "query")

            # Validate against dynamic list
            if tb_dept not in valid_slugs:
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
                f"(confidence={tiebreaker_vote['confidence']:.2f}, "
                f"{tb_latency:.0f}ms)"
            )

            return {
                "department": tb_dept,
                "method": "tiebreaker",
                "high_vote": high_vote,
                "low_vote": low_vote,
                "tiebreaker_vote": tiebreaker_vote,
                "valid_departments": valid_slugs,
                "total_latency_ms": round((time.time() - start_total) * 1000, 1),
            }

        except Exception as ex:
            logger.error(
                f"[ConsensusRouter] Tiebreaker failed: {ex}. "
                f"Using HIGH vote as final answer."
            )
            return {
                "department": high_vote["department"],
                "method": "tiebreaker_failed",
                "high_vote": high_vote,
                "low_vote": low_vote,
                "tiebreaker_vote": {
                    "department": "__error__",
                    "reason": str(ex),
                },
                "valid_departments": valid_slugs,
                "total_latency_ms": round((time.time() - start_total) * 1000, 1),
            }


# Singleton
consensus_router = ConsensusRouter(intent_router)
