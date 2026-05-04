"""
SqlAgentBase — shared foundation for all LLM-powered departmental DB agents.

Each department agent (ICU, ER, Pharmacy, Finance, Surgery, Lab, Radiology)
inherits this class.  On first request the base class:
  1. Fetches the exact column list for the department's table(s) from
     information_schema.columns via Supabase.
  2. Builds a concise schema string that is injected into the DeepSeek-R1 prompt.
  3. Asks DeepSeek-R1 to write a valid PostgreSQL SELECT statement.
  4. Executes that statement via the `exec_sql_read` RPC and returns the rows.

Safety:
  • The RPC itself rejects anything that is not a SELECT.
  • max_rows caps result size to prevent runaway result sets.
"""

import json
import logging
import re
from typing import Optional

import openai

from app.agents.base_agent import BaseAgent
from app.config import settings

logger = logging.getLogger(__name__)

MAX_ROWS = 100  # safety cap on rows returned

# ---------------------------------------------------------------------------
# System prompt template injected into every SQL generation call
# ---------------------------------------------------------------------------
_SQL_GEN_SYSTEM = """You are a PostgreSQL expert assisting a hospital clinical workflow system.
You will be given a natural-language question and the EXACT schema of one or more tables.
Your job is to write a single valid PostgreSQL SELECT statement that answers the question.

Rules:
1. Output ONLY the raw SQL — no markdown fences, no explanation, no comments.
2. Never use INSERT / UPDATE / DELETE / DROP / ALTER — only SELECT.
3. Use only the column names listed in the schema.
4. If the question cannot be answered with the given schema, return:
   SELECT 'Unable to answer: insufficient schema data' AS message;
5. For "how many" questions use COUNT(*) AS count — do NOT add LIMIT to aggregate queries.
6. For detail/list queries add LIMIT {max_rows}.
7. Use WHERE clauses when filtering is implied.
8. For boolean columns, compare with TRUE/FALSE (not 1/0).
9. Use aliases that clearly name the result: e.g. COUNT(*) AS vacant_beds, AVG(wait_time_minutes) AS avg_wait.
""".format(max_rows=MAX_ROWS)


class SqlAgentBase(BaseAgent):
    """
    Abstract base for LLM-driven departmental database agents.

    Subclasses must set `self.tables` — a list of table names this agent owns.
    Everything else (schema discovery, SQL generation, execution) is automatic.

    Usage:
        class ICUAgent(SqlAgentBase):
            def __init__(self):
                super().__init__(department="icu", name="ICU DB Agent", tables=["icubeds"])
    """

    def __init__(self, department: str, name: str, tables: list[str]):
        super().__init__(department=department, name=name)
        self.tables: list[str] = tables
        self._schema_cache: Optional[str] = None  # lazily built on first use

    # ── Public interface ──────────────────────────────────────────────────────

    def handle(self, task: dict) -> dict:
        """
        Entry point from the orchestrator dispatcher.

        Uses `original_query` (the full user text) for SQL generation when
        available — the SemanticRouter's `action` field is a short description
        which loses entity details like drug names and bed IDs.
        Falls back to `action` if original_query is not present.
        """
        action         = task.get("action", "").strip()
        context        = task.get("context", {})
        original_query = task.get("original_query", "").strip()

        # Prefer the full original query for SQL generation — it contains all
        # the entity details (drug name, bed ID, patient ID) that DeepSeek needs.
        sql_question = original_query if original_query else action

        if not sql_question:
            return self._error("No query provided to the agent.")

        return self._answer_with_sql(sql_question, context)


    # ── Core pipeline ─────────────────────────────────────────────────────────

    def _answer_with_sql(self, question: str, context: dict = None) -> dict:
        """Full pipeline: schema → SQL gen → execute → format response."""
        try:
            schema = self._get_schema()
            sql = self._generate_sql(question, schema, context)
            rows = self._execute_sql(sql)
            return self._format_response(question, sql, rows)
        except Exception as e:
            logger.error(f"[{self.department}] SQL pipeline error: {e}")
            return self._error(f"Failed to process query: {str(e)}")

    # ── Schema Discovery ──────────────────────────────────────────────────────

    def _get_schema(self) -> str:
        """Return (and cache) the schema string for this agent's tables."""
        if self._schema_cache:
            return self._schema_cache
        self._schema_cache = self._fetch_schema()
        return self._schema_cache

    def _fetch_schema(self) -> str:
        """
        Query information_schema.columns via exec_sql_read to get exact column
        definitions for all tables owned by this agent.
        """
        table_list = ", ".join(f"'{t}'" for t in self.tables)
        sql = (
            f"SELECT table_name, column_name, data_type "
            f"FROM information_schema.columns "
            f"WHERE table_name IN ({table_list}) AND table_schema = 'public' "
            f"ORDER BY table_name, ordinal_position"
        )
        try:
            sb = self._db()
            res = sb.rpc("exec_sql_read", {"query": sql}).execute()
            rows = res.data or []
            if isinstance(rows, str):
                rows = json.loads(rows)

            # Build human-readable schema string
            schema_lines = []
            current_table = None
            for row in rows:
                tbl = row.get("table_name", "")
                col = row.get("column_name", "")
                dtype = row.get("data_type", "")
                if tbl != current_table:
                    schema_lines.append(f"\nTable: {tbl}")
                    current_table = tbl
                schema_lines.append(f"  - {col} ({dtype})")

            if not schema_lines:
                return f"Tables: {', '.join(self.tables)} (schema unavailable)"

            return "\n".join(schema_lines)
        except Exception as e:
            logger.warning(f"[{self.department}] Schema fetch failed: {e}")
            return f"Tables: {', '.join(self.tables)} (schema fetch failed: {e})"

    # ── SQL Generation via DeepSeek R1 ────────────────────────────────────────

    def _generate_sql(self, question: str, schema: str, context: dict = None) -> str:
        """
        Call DeepSeek-R1 to translate a natural-language question into a
        PostgreSQL SELECT statement given the table schema.
        """
        context_str = f"Context details: {json.dumps(context)}\n\n" if context else ""
        user_prompt = (
            f"Schema:\n{schema}\n\n"
            f"{context_str}"
            f"Question: {question}\n\n"
            "Write the SQL SELECT statement:"
        )
        try:
            client = openai.OpenAI(
                api_key=settings.high_reasoning_api_key,
                base_url=settings.openrouter_base_url,
            )
            response = client.chat.completions.create(
                model=settings.high_reasoning_model,
                messages=[
                    {"role": "system", "content": _SQL_GEN_SYSTEM},
                    {"role": "user",   "content": user_prompt},
                ],
                max_tokens=512,
                temperature=0.0,
            )
            content = response.choices[0].message.content
            raw = (content or "").strip()
            if not raw:
                raise ValueError("LLM returned empty response")

            # Strip DeepSeek <think>...</think> reasoning blocks
            raw = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL | re.IGNORECASE).strip()

            # Strip markdown code fences
            raw = re.sub(r"```(?:sql)?", "", raw, flags=re.IGNORECASE).replace("```", "").strip()

            # Grab first SELECT statement
            match = re.search(r"(SELECT\b.*?)(?:;|$)", raw, re.DOTALL | re.IGNORECASE)
            if match:
                sql = match.group(1).strip()
                # Do NOT add LIMIT to aggregate/COUNT queries — it breaks SQL
                is_aggregate = bool(re.search(
                    r"\b(count|sum|avg|min|max|having)\b",
                    sql, re.IGNORECASE
                ))
                has_group_by = "group by" in sql.lower()
                if not is_aggregate and not has_group_by and "limit" not in sql.lower():
                    sql = sql + f" LIMIT {MAX_ROWS}"
                return sql

            logger.warning(f"[{self.department}] No SELECT found in LLM output: {raw[:200]}")
            return f"SELECT 'No valid SQL generated' AS message LIMIT 1"

        except Exception as e:
            logger.error(f"[{self.department}] SQL generation failed: {e}")
            error_msg = str(e).replace("'", "''")
            return f"SELECT 'SQL generation failed: {error_msg[:80]}' AS message LIMIT 1"

    # ── SQL Execution ─────────────────────────────────────────────────────────

    def _execute_sql(self, sql: str) -> list[dict]:
        """
        Execute the generated SELECT via exec_sql_read RPC and return rows.
        """
        sb = self._db()
        res = sb.rpc("exec_sql_read", {"query": sql}).execute()
        data = res.data
        if isinstance(data, str):
            data = json.loads(data)
        return data or []

    # ── Response Formatting ───────────────────────────────────────────────────

    def _format_response(self, question: str, sql: str, rows: list[dict]) -> dict:
        """Convert raw rows into a natural-language agent response."""
        count = len(rows)

        if count == 0:
            message = f"No data found for: {question}"

        elif count == 1:
            row = rows[0]
            keys = list(row.keys())

            # Sentinel: SELECT 'error text' AS message
            if keys == ["message"]:
                message = str(row["message"])

            # Single aggregate row — produce natural-language answer
            elif count == 1 and len(keys) <= 4:
                parts = []
                for k, v in row.items():
                    # Format key as human-readable label
                    label = k.replace("_", " ").replace("-", " ")
                    if v is None:
                        parts.append(f"{label}: N/A")
                    elif isinstance(v, float):
                        parts.append(f"{label}: {v:.1f}")
                    else:
                        parts.append(f"{label}: {v}")
                message = " | ".join(parts)
                # Contextualise with the original question
                message = f"{message}  (for: {question})"

            else:
                # Single full row — describe it
                message = f"1 record found for: {question}"

        else:
            # Multiple rows — could be grouped aggregates or a list
            # Check if every row looks like an aggregate (few columns)
            all_keys = {k for row in rows for k in row.keys()}
            if all(isinstance(v, (int, float))
                   for row in rows
                   for k, v in row.items()
                   if k not in ("ward", "department", "category", "triage_level", "disposition")):
                # Summarise numeric aggregate rows
                summary_parts = []
                for row in rows:
                    label = None
                    value = None
                    for k, v in row.items():
                        if isinstance(v, str):
                            label = v
                        elif isinstance(v, (int, float)):
                            value = v
                    if label and value is not None:
                        summary_parts.append(f"{label}: {value}")
                if summary_parts:
                    message = " | ".join(summary_parts)
                else:
                    message = f"Found {count} record(s) for: {question}"
            else:
                message = f"Found {count} record(s) for: {question}"

        result = {
            "rows": rows,
            "count": count,
            "sql_executed": sql,
            "department": self.department,
        }
        return self._success(result, message)

    # ── Supabase client ───────────────────────────────────────────────────────

    def _db(self):
        from app.services.supabase_client import get_supabase
        return get_supabase()
