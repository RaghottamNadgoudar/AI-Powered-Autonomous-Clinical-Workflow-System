"""
Finance DB Agent — Billing, budgets, and insurance database AI agent.

Inherits SqlAgentBase to answer ANY natural-language question about finance
tables using DeepSeek-R1-generated SQL.

When a finance table (e.g. `finance`) is available in the DB it is queried
directly.  If no dedicated finance table exists yet, the agent falls back to
the RBAC-gated structured response that was the original implementation.

Tables owned (if present):
  finance / billing / budget — configured via department_tables at setup time

RBAC:
  Board: full access
  CMO / Dept Head / Admin: read-only
  Others: access denied
"""

import json
import logging
import re
from datetime import datetime, timezone

import openai

from app.agents.sql_agent_base import SqlAgentBase
from app.config import settings
from app.core.auth.rbac import HospitalRole

logger = logging.getLogger(__name__)


class FinanceAgent(SqlAgentBase):
    """
    Finance & Billing Departmental DB Agent.

    Dynamically discovers finance-related tables on first query and asks
    DeepSeek-R1 to translate natural-language finance questions into SQL.
    Falls back gracefully if no finance tables are in the database.
    """

    def __init__(self):
        # Tables will be discovered lazily; provide empty list initially
        super().__init__(
            department="finance",
            name="Finance & Billing DB Agent",
            tables=[],
        )

    # ── Entry point ───────────────────────────────────────────────────────────

    def handle(self, task: dict) -> dict:
        action    = task.get("action", "").strip()
        context   = task.get("context", {})
        user_role = task.get("user_role", "")

        # ── RBAC guard ────────────────────────────────────────────────────────
        allowed = [
            HospitalRole.BOARD.value,
            HospitalRole.CMO.value,
            HospitalRole.DEPT_HEAD.value,
            HospitalRole.ADMIN.value,
        ]
        if user_role not in allowed:
            return self._error(
                "Access denied: Financial data is restricted to Board, CMO, Dept Head, and Admin.",
                {"your_role": user_role, "required": allowed},
            )

        original_query = task.get("original_query", "").strip()
        sql_question = original_query if original_query else action

        if not action:
            return self._get_general_status(user_role)

        self._discover_finance_tables()

        if not self.tables:
            return self._get_general_status(user_role)

        intent = self._classify_intent(sql_question)
        if intent == "general_status":
            return self._get_general_status(user_role)
        return self._answer_with_sql(sql_question, context)


    # ── Table discovery ───────────────────────────────────────────────────────

    def _discover_finance_tables(self):
        """Find any finance-related tables in the public schema."""
        if self.tables:
            return  # already discovered
        try:
            sb = self._db()
            res = sb.rpc("exec_sql_read", {
                "query": (
                    "SELECT table_name FROM information_schema.tables "
                    "WHERE table_schema = 'public' "
                    "AND (table_name LIKE '%financ%' OR table_name LIKE '%billing%' "
                    "     OR table_name LIKE '%budget%') "
                    "ORDER BY table_name LIMIT 10"
                )
            }).execute()
            data = res.data or []
            if isinstance(data, str):
                data = json.loads(data)
            self.tables = [r.get("table_name") for r in data if r.get("table_name")]
            if self.tables:
                self._schema_cache = None  # reset so it re-fetches with new tables
                logger.info(f"Finance agent discovered tables: {self.tables}")
        except Exception as e:
            logger.warning(f"Finance table discovery failed: {e}")

    # ── Intent classifier ─────────────────────────────────────────────────────

    def _classify_intent(self, query: str) -> str:
        q = query.lower()
        if any(k in q for k in ["overview", "general", "status", "summary", "dashboard"]):
            return "general_status"
        return "sql_query"

    # ── Fallback structured status (when no DB table exists) ──────────────────

    def _get_general_status(self, user_role: str = "") -> dict:
        """
        If finance tables exist, run a SQL summary.
        Otherwise return a structured placeholder response.
        """
        if self.tables:
            # Try to run a general SQL overview
            return self._answer_with_sql(
                f"SELECT * FROM {self.tables[0]} LIMIT 20"
            )

        # No finance table configured — return guidance
        result = {
            "status_note": (
                "No finance table has been uploaded yet. "
                "Upload a finance/billing CSV via the Setup Wizard to enable live financial queries."
            ),
            "rbac": {
                "your_role": user_role,
                "access_level": "read" if user_role != HospitalRole.BOARD.value else "full",
            },
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        return self._success(result, "Finance agent ready — awaiting table configuration.")


# Singleton registered at startup
finance_agent = FinanceAgent()
