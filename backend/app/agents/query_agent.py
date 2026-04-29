"""
SQL Query Agent — MCP-first, SQL-fallback data retrieval.

PRIMARY PATH  (when Supabase MCP server is available):
  Natural language → LLM picks MCP tool → MCP server queries Supabase directly.
  No SQL generation, no schema introspection, no injection risk.

FALLBACK PATH (when MCP is unavailable / fails):
  Natural language → DeepSeek-R1 generates SQL → validate → execute via RPC.
  Identical to the original implementation.

RBAC is enforced at both layers:
  - MCP path: accessible_tables list is injected into the LLM system prompt
  - SQL path: table whitelist check before execution (unchanged)
"""

import json
import logging
import re
from typing import Optional

from app.agents.base_agent import BaseAgent
from app.core.auth.rbac import HospitalRole

logger = logging.getLogger(__name__)

# ── SQL Safety (kept for fallback path) ──────────────────────────────────────
FORBIDDEN_SQL_KEYWORDS = [
    "INSERT", "UPDATE", "DELETE", "DROP", "TRUNCATE",
    "ALTER", "CREATE", "GRANT", "REVOKE", "EXEC",
    "EXECUTE", "CALL", "MERGE", "REPLACE", "--", ";--",
    "/*", "*/", "XP_", "SP_",
]

ROLE_DEPT_ACCESS: dict[str, str | list[str]] = {
    HospitalRole.BOARD.value:     "all",
    HospitalRole.CMO.value:       "all",
    HospitalRole.DEPT_HEAD.value: "own",
    HospitalRole.DOCTOR.value:    "clinical",
    HospitalRole.NURSE.value:     "clinical",
    HospitalRole.ADMIN.value:     "admin",
}

CLINICAL_DEPT_KEYWORDS = ["icu", "er", "surgery", "pharmacy", "radiology", "lab", "patient"]
ADMIN_DEPT_KEYWORDS    = ["billing", "finance", "admin", "hr", "compliance"]

SQL_GENERATION_SYSTEM_PROMPT = """You are a hospital database query specialist.
Convert natural language questions into safe PostgreSQL SELECT queries.

You will be given the ACTUAL live schema of the hospital's database — the exact
table names and column names that exist. Use ONLY those tables and columns.

STRICT RULES:
1. ONLY generate SELECT queries — NEVER INSERT, UPDATE, DELETE, DROP, ALTER, CREATE
2. Always add LIMIT 50 unless the user asks for counts, averages, or aggregates
3. Use ILIKE for case-insensitive text searches
4. For availability checks: look for columns like quantity_in_stock, status, is_available
5. For bed availability: look for status = 'available' in bed-related tables
6. Return ONLY valid JSON in this exact format:
   {"sql": "SELECT ...", "explanation": "one sentence describing what this query does"}
7. If the question cannot be answered, return:
   {"sql": null, "explanation": "reason why query cannot be generated"}
8. Do NOT include markdown, code fences, or any text outside the JSON
9. Use the exact table and column names from the schema provided — do not guess
"""


def validate_sql(sql: str) -> tuple[bool, str]:
    """Validate SQL is safe. Returns (is_safe, reason)."""
    if not sql or not sql.strip():
        return False, "Empty SQL"
    upper = sql.upper().strip()
    if not upper.startswith("SELECT"):
        return False, "Only SELECT queries are allowed"
    for keyword in FORBIDDEN_SQL_KEYWORDS:
        if keyword in upper:
            return False, f"Forbidden keyword detected: {keyword}"
    if ";" in sql.rstrip(";"):
        return False, "Multiple SQL statements not allowed"
    return True, "OK"


class QueryAgent(BaseAgent):
    """
    Query Agent with MCP-first, SQL-fallback strategy.

    Execution order:
      1. Try Supabase MCP server (LLM tool-calling, no SQL generation)
      2. On MCP failure/unavailability → fall back to SQL generation pipeline
    """

    def __init__(self):
        super().__init__(department="query", name="SQL Query Agent")

    def handle(self, task: dict) -> dict:
        import asyncio
        action   = task.get("action", "")
        user_role = task.get("user_role", "")
        user_dept = task.get("user_department", "")
        user_id   = task.get("user_id", "unknown")
        context   = task.get("context", {})

        nl_query = action or context.get("query", "")
        if not nl_query:
            return self._error("No query provided.")
        if not user_role:
            return self._error("No user role provided.")

        # handle() is called synchronously from the dispatcher, so we need
        # to run the async MCP path in a new event loop if one isn't running.
        try:
            loop = asyncio.get_event_loop()
            if loop.is_running():
                # We're inside an async context (FastAPI) — schedule as a task
                import concurrent.futures
                with concurrent.futures.ThreadPoolExecutor() as pool:
                    future = pool.submit(
                        asyncio.run,
                        self._execute_with_mcp_fallback(nl_query, user_role, user_dept, user_id)
                    )
                    return future.result(timeout=60)
            else:
                return loop.run_until_complete(
                    self._execute_with_mcp_fallback(nl_query, user_role, user_dept, user_id)
                )
        except Exception as e:
            logger.warning("Async execution failed (%s), using sync SQL path", e)
            return self._execute_nl_query(nl_query, user_role, user_dept, user_id)

    # ── MCP-first pipeline ────────────────────────────────────────────────────

    async def _execute_with_mcp_fallback(
        self,
        nl_query: str,
        user_role: str,
        user_dept: str,
        user_id: str,
    ) -> dict:
        """
        Try MCP first. If it fails for any reason, fall back to SQL.
        """
        # Always discover accessible tables (needed by both paths)
        accessible_tables = self._get_accessible_tables(user_role, user_dept)
        if not accessible_tables:
            return self._error(
                f"No data tables accessible for role '{user_role}' in '{user_dept}'. "
                "Upload CSV data first.",
                {"your_role": user_role, "your_department": user_dept},
            )

        table_names   = [t["table_name"] for t in accessible_tables]
        schema        = self._introspect_table_schema(table_names)
        schema_context = self._build_schema_context(accessible_tables, schema)

        # ── PRIMARY: MCP path ─────────────────────────────────────────────────
        try:
            from app.services.supabase_mcp_client import get_mcp_client
            mcp = get_mcp_client()

            mcp_result = await mcp.natural_language_query(
                nl_query=nl_query,
                accessible_tables=table_names,
                schema_context=schema_context,
                user_role=user_role,
            )

            if mcp_result is not None:
                logger.info("MCP path succeeded for query: %s", nl_query[:60])
                results     = mcp_result.get("results", [])
                row_count   = mcp_result.get("row_count", len(results))
                explanation = mcp_result.get("explanation", "")

                # If MCP returned a direct text answer (no rows), surface it
                if not results and explanation:
                    return self._success(
                        {"query": nl_query, "explanation": explanation, "path": "mcp"},
                        explanation,
                    )

                response_text = self._format_response(nl_query, results, row_count, explanation)
                return self._success(
                    {
                        "query": nl_query,
                        "explanation": explanation,
                        "row_count": row_count,
                        "results": results[:20],
                        "path": "mcp",
                    },
                    response_text,
                )

        except Exception as e:
            logger.warning("MCP path failed (%s) — falling back to SQL", e)

        # ── FALLBACK: SQL path ────────────────────────────────────────────────
        logger.info("Using SQL fallback for query: %s", nl_query[:60])
        return self._execute_nl_query_with_schema(
            nl_query, user_role, user_dept, user_id,
            accessible_tables, table_names, schema, schema_context
        )

    # ── SQL fallback pipeline (original logic, unchanged) ─────────────────────

    def _execute_nl_query(
        self,
        nl_query: str,
        user_role: str,
        user_dept: str,
        user_id: str,
    ) -> dict:
        """Entry point for the pure-SQL path (used when async isn't available)."""
        accessible_tables = self._get_accessible_tables(user_role, user_dept)
        if not accessible_tables:
            return self._error(
                f"No data tables accessible for role '{user_role}' in '{user_dept}'.",
                {"your_role": user_role, "your_department": user_dept},
            )
        table_names    = [t["table_name"] for t in accessible_tables]
        schema         = self._introspect_table_schema(table_names)
        schema_context = self._build_schema_context(accessible_tables, schema)
        return self._execute_nl_query_with_schema(
            nl_query, user_role, user_dept, user_id,
            accessible_tables, table_names, schema, schema_context
        )

    def _execute_nl_query_with_schema(
        self,
        nl_query: str,
        user_role: str,
        user_dept: str,
        user_id: str,
        accessible_tables: list[dict],
        table_names: list[str],
        schema: dict,
        schema_context: str,
    ) -> dict:
        """SQL generation → validate → execute → format."""
        sql, explanation = self._generate_sql(nl_query, user_role, schema_context)

        if not sql:
            return self._success(
                {"query": nl_query, "explanation": explanation, "available_tables": table_names},
                explanation or "I couldn't generate a query for that question.",
            )

        is_safe, reason = validate_sql(sql)
        if not is_safe:
            logger.warning("Unsafe SQL blocked for %s: %s | SQL: %s", user_id, reason, sql[:200])
            return self._error(
                f"Query blocked for safety: {reason}",
                {"query": nl_query, "blocked_reason": reason},
            )

        referenced   = self._extract_table_names_from_sql(sql)
        unauthorized = [t for t in referenced if t not in table_names]
        if unauthorized:
            return self._error(
                f"Access denied: your role cannot query: {', '.join(unauthorized)}",
                {"unauthorized_tables": unauthorized, "your_role": user_role},
            )

        try:
            results, row_count = self._execute_query(sql)
        except Exception as e:
            logger.error("Query execution failed: %s | SQL: %s", e, sql[:200])
            return self._error(f"Query execution failed: {e}")

        response_text = self._format_response(nl_query, results, row_count, explanation)
        return self._success(
            {
                "query": nl_query,
                "sql_executed": sql,
                "explanation": explanation,
                "row_count": row_count,
                "results": results[:20],
                "path": "sql_fallback",
            },
            response_text,
        )

    # ── Schema Discovery ──────────────────────────────────────────────────────

    def _get_accessible_tables(self, user_role: str, user_dept: str) -> list[dict]:
        try:
            from app.services.supabase_client import get_supabase
            sb  = get_supabase()
            res = sb.table("department_tables").select("table_name, department_slug").execute()
            all_tables  = res.data or []
            access_rule = ROLE_DEPT_ACCESS.get(user_role, [])

            if access_rule == "all":
                return all_tables
            if access_rule == "own":
                return [t for t in all_tables if t["department_slug"] == user_dept]
            if access_rule == "clinical":
                return [t for t in all_tables
                        if any(kw in t["department_slug"].lower() for kw in CLINICAL_DEPT_KEYWORDS)]
            if access_rule == "admin":
                return [t for t in all_tables
                        if any(kw in t["department_slug"].lower() for kw in ADMIN_DEPT_KEYWORDS)
                        or not any(kw in t["department_slug"].lower() for kw in CLINICAL_DEPT_KEYWORDS)]
            return []
        except Exception as e:
            logger.warning("Could not discover accessible tables: %s", e)
            return []

    def _introspect_table_schema(self, table_names: list[str]) -> dict[str, list[str]]:
        if not table_names:
            return {}
        try:
            from app.services.supabase_client import get_supabase
            sb = get_supabase()
            table_list = ", ".join(f"'{t}'" for t in table_names)
            sql = (
                f"SELECT table_name, column_name, data_type "
                f"FROM information_schema.columns "
                f"WHERE table_schema = 'public' AND table_name IN ({table_list}) "
                f"ORDER BY table_name, ordinal_position"
            )
            try:
                result = sb.rpc("execute_select_query", {"query_text": sql}).execute()
                rows   = result.data or []
            except Exception:
                rows = []
                for table in table_names:
                    try:
                        sample = sb.table(table).select("*").limit(1).execute()
                        if sample.data:
                            for col in sample.data[0].keys():
                                rows.append({"table_name": table, "column_name": col, "data_type": "text"})
                    except Exception as e:
                        logger.debug("Could not introspect %s: %s", table, e)

            schema: dict[str, list[str]] = {}
            for row in rows:
                tbl, col, dtype = row.get("table_name",""), row.get("column_name",""), row.get("data_type","text")
                if tbl and col:
                    schema.setdefault(tbl, []).append(f"{col} ({dtype})")
            return schema
        except Exception as e:
            logger.warning("Schema introspection failed: %s", e)
            return {}

    def _build_schema_context(self, accessible_tables: list[dict], schema: dict[str, list[str]]) -> str:
        if not accessible_tables:
            return "No tables available."
        lines = ["Available tables and their columns (from the hospital's actual database):\n"]
        for entry in accessible_tables:
            table = entry["table_name"]
            dept  = entry["department_slug"]
            cols  = schema.get(table, [])
            if cols:
                lines.append(f"{table}  [department: {dept}]\n  columns: {', '.join(cols)}\n")
            else:
                lines.append(f"{table}  [department: {dept}]\n  (columns not yet introspected)\n")
        return "\n".join(lines)

    # ── SQL Generation ────────────────────────────────────────────────────────

    def _generate_sql(self, nl_query: str, user_role: str, schema_context: str) -> tuple[Optional[str], str]:
        try:
            from app.config import settings
            import httpx
            import openai

            # Create a clean httpx client without proxies to avoid version conflicts
            http_client = httpx.Client()
            client = openai.OpenAI(
                api_key=settings.high_reasoning_api_key,
                base_url=settings.openrouter_base_url,
                http_client=http_client,
            )
            system_prompt = SQL_GENERATION_SYSTEM_PROMPT + f"\n\nLIVE DATABASE SCHEMA:\n{schema_context}"
            response = client.chat.completions.create(
                model=settings.high_reasoning_model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": f"User role: {user_role}\nQuestion: {nl_query}"},
                ],
                max_tokens=512,
                temperature=0.1,
            )
            raw = response.choices[0].message.content.strip()
            raw = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL).strip()
            if "```json" in raw:
                raw = raw.split("```json")[1].split("```")[0].strip()
            elif "```" in raw:
                raw = raw.split("```")[1].split("```")[0].strip()
            m = re.search(r"\{.*\}", raw, re.DOTALL)
            if m:
                parsed = json.loads(m.group())
                return parsed.get("sql"), parsed.get("explanation", "")
        except Exception as e:
            logger.warning("SQL generation failed: %s", e)
        return None, "Could not generate SQL. Please try rephrasing your question."

    def _extract_table_names_from_sql(self, sql: str) -> list[str]:
        pattern = r"\b(?:FROM|JOIN)\s+[\"']?(\w+)[\"']?"
        matches = re.findall(pattern, sql, re.IGNORECASE)
        sql_keywords = {"where", "select", "on", "and", "or", "not", "null", "true", "false"}
        return [m.lower() for m in matches if m.lower() not in sql_keywords]

    def _execute_query(self, sql: str) -> tuple[list[dict], int]:
        from app.services.supabase_client import get_supabase
        sb = get_supabase()
        try:
            result = sb.rpc("execute_select_query", {"query_text": sql}).execute()
            data   = result.data or []
            return data, len(data)
        except Exception:
            pass
        return self._execute_simple_query(sql, sb)

    def _execute_simple_query(self, sql: str, sb) -> tuple[list[dict], int]:
        sql_clean  = sql.strip().rstrip(";")
        from_match = re.search(r"\bFROM\s+[\"']?(\w+)[\"']?", sql_clean, re.IGNORECASE)
        if not from_match:
            raise ValueError("Could not extract table name from query")
        table = from_match.group(1).lower()

        from app.services.supabase_client import get_supabase
        sb2 = get_supabase()
        reg = sb2.table("department_tables").select("table_name").eq("table_name", table).execute()
        if not reg.data:
            raise ValueError(f"Table '{table}' is not registered in department_tables")

        limit = 50
        lm = re.search(r"\bLIMIT\s+(\d+)", sql_clean, re.IGNORECASE)
        if lm:
            limit = min(int(lm.group(1)), 100)

        sm = re.search(r"SELECT\s+(.*?)\s+FROM", sql_clean, re.IGNORECASE | re.DOTALL)
        columns = "*"
        if sm:
            cols = sm.group(1).strip()
            if cols != "*" and "(" not in cols:
                columns = cols

        query = sb.table(table).select(columns)

        wm = re.search(r"\bWHERE\s+(.*?)(?:\bORDER\b|\bLIMIT\b|$)", sql_clean, re.IGNORECASE | re.DOTALL)
        if wm:
            where_clause = wm.group(1).strip()
            for col, val in re.findall(r"(\w+)\s*=\s*'([^']+)'", where_clause):
                if col.lower() not in {"and", "or", "not"}:
                    query = query.eq(col, val)
            for col, val in re.findall(r"(\w+)\s*=\s*(true|false)", where_clause, re.IGNORECASE):
                query = query.eq(col, val.lower() == "true")

        result = query.limit(limit).execute()
        data   = result.data or []
        return data, len(data)

    def _format_response(self, nl_query: str, results: list[dict], row_count: int, explanation: str) -> str:
        if row_count == 0:
            return f"No results found for: {nl_query}"
        lines = [f"{explanation}\n\nFound {row_count} result(s):\n"]
        for i, row in enumerate(results[:5], 1):
            row_lines = [f"  {k}: {v}" for k, v in row.items()
                         if v is not None and v != "" and v is not False]
            lines.append(f"[{i}]\n" + "\n".join(row_lines))
        if row_count > 5:
            lines.append(f"\n... and {row_count - 5} more results.")
        return "\n".join(lines)


# Singleton
query_agent = QueryAgent()

import json
import logging
import re
from typing import Optional

from app.agents.base_agent import BaseAgent
from app.core.auth.rbac import HospitalRole

logger = logging.getLogger(__name__)

# ── SQL Safety ────────────────────────────────────────────────────────────────
FORBIDDEN_SQL_KEYWORDS = [
    "INSERT", "UPDATE", "DELETE", "DROP", "TRUNCATE",
    "ALTER", "CREATE", "GRANT", "REVOKE", "EXEC",
    "EXECUTE", "CALL", "MERGE", "REPLACE", "--", ";--",
    "/*", "*/", "XP_", "SP_",
]

# ── RBAC: which departments each role can access ──────────────────────────────
# This controls which department_tables entries are visible to the user.
# "all" means the role can query any registered table.
# A list means only tables belonging to those departments.
ROLE_DEPT_ACCESS: dict[str, str | list[str]] = {
    HospitalRole.BOARD.value:     "all",
    HospitalRole.CMO.value:       "all",
    HospitalRole.DEPT_HEAD.value: "own",        # own department only
    HospitalRole.DOCTOR.value:    "clinical",   # clinical departments
    HospitalRole.NURSE.value:     "clinical",
    HospitalRole.ADMIN.value:     "admin",      # non-clinical only
}

# Clinical departments (used for doctor/nurse access filtering)
CLINICAL_DEPT_KEYWORDS = ["icu", "er", "surgery", "pharmacy", "radiology", "lab", "patient"]

# Non-clinical departments (admin access)
ADMIN_DEPT_KEYWORDS = ["billing", "finance", "admin", "hr", "compliance"]

SQL_GENERATION_SYSTEM_PROMPT = """You are a hospital database query specialist.
Convert natural language questions into safe PostgreSQL SELECT queries.

You will be given the ACTUAL live schema of the hospital's database — the exact
table names and column names that exist. Use ONLY those tables and columns.

STRICT RULES:
1. ONLY generate SELECT queries — NEVER INSERT, UPDATE, DELETE, DROP, ALTER, CREATE
2. Always add LIMIT 50 unless the user asks for counts, averages, or aggregates
3. Use ILIKE for case-insensitive text searches
4. For availability checks: look for columns like quantity_in_stock, status, is_available
5. For bed availability: look for status = 'available' in bed-related tables
6. Return ONLY valid JSON in this exact format:
   {"sql": "SELECT ...", "explanation": "one sentence describing what this query does"}
7. If the question cannot be answered, return:
   {"sql": null, "explanation": "reason why query cannot be generated"}
8. Do NOT include markdown, code fences, or any text outside the JSON
9. Use the exact table and column names from the schema provided — do not guess
"""


def validate_sql(sql: str) -> tuple[bool, str]:
    """Validate SQL is safe. Returns (is_safe, reason)."""
    if not sql or not sql.strip():
        return False, "Empty SQL"

    upper = sql.upper().strip()

    if not upper.startswith("SELECT"):
        return False, "Only SELECT queries are allowed"

    for keyword in FORBIDDEN_SQL_KEYWORDS:
        if keyword in upper:
            return False, f"Forbidden keyword detected: {keyword}"

    if ";" in sql.rstrip(";"):
        return False, "Multiple SQL statements not allowed"

    return True, "OK"

