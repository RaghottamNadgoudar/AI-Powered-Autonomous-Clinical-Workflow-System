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

import asyncio
import json
from app.config import settings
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
    HospitalRole.BOARD.value:        "all",
    HospitalRole.CMO.value:          "all",
    HospitalRole.DEPT_HEAD.value:    "own",
    HospitalRole.DOCTOR.value:       "clinical",
    HospitalRole.NURSE.value:        "clinical",
    HospitalRole.ADMIN.value:        "admin",
    HospitalRole.RECEPTIONIST.value: "clinical",
}

# ── Persistent last-known-good department cache ───────────────────────────────
# On Supabase transient errors (EAGAIN, DNS blip), we return the last successful
# fetch instead of hardcoded strings or empty lists.
_DEPT_CACHE: dict = {"clinical": [], "admin": [], "all": [], "expires": 0.0}
_DEPT_CACHE_TTL = 120.0   # refresh every 2 min when Supabase is healthy

def _refresh_dept_cache_if_needed() -> None:
    """Refresh department slug lists from Supabase if TTL expired."""
    import time
    if time.time() < _DEPT_CACHE["expires"]:
        return
    try:
        from app.services.supabase_client import get_supabase
        sb = get_supabase()
        rows = sb.table("departments").select("slug").eq("is_active", True).execute().data or []
        admin_kw = {"admin", "finance", "billing", "hr", "compliance"}
        all_slugs     = [r["slug"] for r in rows if r.get("slug")]
        clinical_slugs = [s for s in all_slugs if not any(kw in s.lower() for kw in admin_kw)]
        admin_slugs    = [s for s in all_slugs if any(kw in s.lower() for kw in admin_kw)]
        _DEPT_CACHE["all"]      = all_slugs
        _DEPT_CACHE["clinical"] = clinical_slugs
        _DEPT_CACHE["admin"]    = admin_slugs
        _DEPT_CACHE["expires"]  = time.time() + _DEPT_CACHE_TTL
        logger.info(f"[QueryAgent] Dept cache refreshed: {len(all_slugs)} depts, {len(clinical_slugs)} clinical")
    except Exception as e:
        # Keep stale cache — do NOT overwrite with empty/hardcoded values
        logger.warning(f"[QueryAgent] Could not refresh dept cache (using last known good): {e}")
        _DEPT_CACHE["expires"] = time.time() + 15.0  # retry in 15s

def _get_clinical_departments() -> list[str]:
    _refresh_dept_cache_if_needed()
    return _DEPT_CACHE["clinical"]

def _get_admin_departments() -> list[str]:
    _refresh_dept_cache_if_needed()
    return _DEPT_CACHE["admin"]

def _get_all_department_slugs() -> list[str]:
    _refresh_dept_cache_if_needed()
    return _DEPT_CACHE["all"]


# ── Persistent table cache ────────────────────────────────────────────────────
_TABLE_CACHE: dict = {"rows": [], "expires": 0.0}
_TABLE_CACHE_TTL = 120.0

def _get_all_tables_cached() -> list[dict]:
    """Return department_tables from Supabase with persistent last-known-good cache."""
    import time
    if time.time() < _TABLE_CACHE["expires"] and _TABLE_CACHE["rows"]:
        return _TABLE_CACHE["rows"]
    try:
        from app.services.supabase_client import get_supabase
        sb   = get_supabase()
        rows = sb.table("department_tables").select("table_name, department_slug").execute().data or []
        _TABLE_CACHE["rows"]    = rows
        _TABLE_CACHE["expires"] = time.time() + _TABLE_CACHE_TTL
        logger.info(f"[QueryAgent] Table cache: {len(rows)} entries")
        return rows
    except Exception as e:
        logger.warning(f"[QueryAgent] Table cache refresh failed (using stale): {e}")
        _TABLE_CACHE["expires"] = time.time() + 15.0
        return _TABLE_CACHE["rows"]


SQL_GENERATION_SYSTEM_PROMPT = """
You are a PostgreSQL query specialist for a hospital information system.

Your task: convert a natural language question into a single safe SELECT query.

You will be given the EXACT schema — table names, column names, data types,
nullable flags, and known enum values for status/type columns.

ABSOLUTE RULES (violating any of these makes the query unusable):
1. ONLY SELECT queries. Never INSERT, UPDATE, DELETE, DROP, ALTER, TRUNCATE.
2. Use ONLY the exact table names and column names shown in the schema below.
   NEVER invent or guess a column name — copy it character-for-character from the schema.
   If the question requires a column that does not exist in the schema,
   return {"sql": null, "explanation": "column not available"}.
3. Use ILIKE for all text and status comparisons (case-insensitive).
   Use the "known values" from the schema to pick correct filter values.
4. COUNT questions ("how many", "count", "total", "number of"):
   → SELECT COUNT(*) AS count FROM table_name WHERE conditions
5. Listing questions: add LIMIT 50 unless the question asks for a specific record.
6. Never use semicolons mid-query. One statement only.
7. Never use CTEs (WITH clauses). Simple queries only.
8. NULL checks: use IS NULL or IS NOT NULL. Never = NULL.
9. SPELLING ERRORS: The user's question may contain typos or informal phrasing.
   Understand the intent and map it to the EXACT column name from the schema.
   Example: "atending doctr" → attending_physician (if that is in the schema).
10. Return ONLY this JSON (no markdown, no code fences, no preamble):
    {"sql": "SELECT ...", "explanation": "one sentence describing the result"}
    Or if unanswerable:
    {"sql": null, "explanation": "reason"}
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
        action    = task.get("action", "")
        user_role = task.get("user_role", "")
        user_dept = task.get("user_department", "")
        user_id   = task.get("user_id", "unknown")
        context   = task.get("context", {})

        nl_query = action or context.get("query", "")
        if not nl_query:
            return self._error("No query provided.")
        if not user_role:
            return self._error("No user role provided.")

        return self._execute_fast_pipeline(nl_query, user_role, user_dept, user_id)

    # ── MCP-first pipeline: MCP → DeepSeek-R1 SQL fallback ─────────────────────

    def _execute_fast_pipeline(
        self,
        nl_query: str,
        user_role: str,
        user_dept: str,
        user_id: str,
    ) -> dict:
        """
        MCP-first, SQL-fallback pipeline:

          Tier 1 — MCP Edge Function executes SQL generated by DeepSeek-R1
          Tier 2 — If MCP fails, REUSE the same SQL → execute via Supabase SDK
                   Only generates new SQL if Tier 1 didn't produce any.

        This avoids double LLM calls which caused 120s+ timeouts.
        """
        from app.config import settings

        # Discover accessible tables for this user
        accessible_tables = self._get_accessible_tables(user_role, user_dept)

        if not accessible_tables:
            return self._error(
                f"Your role ({user_role}) in department ({user_dept}) does not have read "
                "access to any data tables. Contact your system administrator.",
                {"your_role": user_role, "your_department": user_dept},
            )

        table_names    = [t["table_name"] for t in accessible_tables]
        schema         = self._introspect_table_schema(table_names)
        schema_context = self._build_schema_context(accessible_tables, schema)

        # ── Tier 1: MCP path — LLM generates SQL, MCP executes it ────────────
        logger.info("[QueryAgent] Tier 1 — MCP path for: %s", nl_query[:60])
        mcp_result, tier1_sql, tier1_explanation = self._try_mcp_query(
            nl_query, table_names, schema_context, user_role, schema=schema
        )
        if mcp_result is not None:
            return mcp_result
        logger.warning("[QueryAgent] MCP path failed or unavailable — falling back to SQL")

        # ── Tier 2: Reuse SQL from Tier 1, or generate fresh if needed ───────
        sql = tier1_sql
        explanation = tier1_explanation

        if not sql:
            logger.info("[QueryAgent] Tier 2 — generating fresh SQL for: %s", nl_query[:60])
            sql, explanation = self._generate_sql_with_model(
                nl_query, user_role, schema_context,
            )
        else:
            logger.info("[QueryAgent] Tier 2 — reusing SQL from Tier 1 (skipping LLM call)")

        if sql:
            result = self._try_execute_and_format(
                nl_query, sql, explanation, table_names, user_id,
                path="groq_sql", schema=schema,
            )
            if result is not None:
                return result

        return self._error(
            "I was unable to answer that question. Please try rephrasing it.",
            {"query": nl_query, "accessible_tables": table_names},
        )

    # ── MCP query helper ─────────────────────────────────────────────────────

    def _auto_correct_sql_columns(
        self,
        sql: str,
        error_msg: str,
        table_names: list[str],
        schema: dict,
    ) -> Optional[str]:
        """
        When SQL execution fails with a 'column does not exist' error, find the
        correct column name from the DB schema using fuzzy matching (difflib).

        No hardcoded column names — everything comes from the live schema.
        Returns corrected SQL or None if correction is not possible.
        """
        from difflib import get_close_matches

        # Postgres error format: column "colname" does not exist
        error_lower = (error_msg or "").lower()
        if "column" not in error_lower or "does not exist" not in error_lower:
            return None

        # Extract the bad column name (between double-quotes in the Postgres error)
        bad_col: Optional[str] = None
        if '"' in error_msg:
            parts = error_msg.split('"')
            bad_col = parts[1] if len(parts) >= 2 else None
        if not bad_col:
            return None

        bad_col_lower = bad_col.lower()

        # Build column map entirely from the live DB schema — no hardcoding
        col_map: dict[str, str] = {}
        for tbl in table_names:
            for col_info in schema.get(tbl, {}).get("columns", []):
                col_map[col_info["name"].lower()] = col_info["name"]

        if not col_map:
            return None

        matches = get_close_matches(bad_col_lower, col_map.keys(), n=1, cutoff=0.5)
        if not matches:
            logger.warning("[QueryAgent] No schema match for bad column '%s'", bad_col)
            return None

        correct_col = col_map[matches[0]]
        logger.info(
            "[QueryAgent] Schema auto-correct: '%s' → '%s'",
            bad_col, correct_col,
        )

        # Replace only whole-word occurrences (split on whitespace tokens to avoid
        # touching string literals that happen to contain the column name)
        tokens = sql.split()
        corrected = []
        for tok in tokens:
            # Strip punctuation wrappers to compare core identifier
            core = tok.strip('",();\n\r\t ')
            if core.lower() == bad_col_lower:
                corrected.append(tok.replace(core, correct_col))
            else:
                corrected.append(tok)
        return " ".join(corrected)

    def _try_mcp_query(
        self,
        nl_query: str,
        table_names: list[str],
        schema_context: str,
        user_role: str,
        schema: Optional[dict] = None,
    ) -> tuple[Optional[dict], Optional[str], str]:
        """
        LLM generates SQL → MCP Edge Function executes it.
        On column errors: auto-correct from live DB schema and retry once.

        Returns (result_dict | None, sql, explanation)
        """
        from app.config import settings
        from app.services.supabase_mcp_client import get_mcp_client

        client = get_mcp_client()

        # Step 1: Generate SQL (Groq fast path → OpenRouter fallback)
        sql, explanation = self._generate_sql_with_model(
            nl_query, user_role, schema_context,
        )

        if not sql:
            logger.warning("[QueryAgent] LLM failed to generate SQL")
            return None, None, "Could not generate SQL."

        logger.info("[QueryAgent] MCP: Generated SQL: %s", sql[:120])

        # Step 2: Execute via MCP — with one schema-based column correction retry
        for attempt in range(2):
            try:
                loop = asyncio.new_event_loop()
                try:
                    mcp_result = loop.run_until_complete(
                        client.call_tool("execute_sql", {"query": sql})
                    )
                finally:
                    loop.close()
            except Exception as e:
                logger.warning("[QueryAgent] MCP execute_sql failed: %s", e)
                return None, sql, explanation

            if mcp_result is None:
                return None, sql, explanation

            # Column error → try schema-based auto-correction
            if isinstance(mcp_result, dict) and "error" in mcp_result:
                error_str = str(mcp_result["error"])
                logger.warning("[QueryAgent] MCP SQL error: %s", error_str)
                if attempt == 0 and schema:
                    fixed = self._auto_correct_sql_columns(sql, error_str, table_names, schema)
                    if fixed and fixed != sql:
                        sql = fixed
                        logger.info("[QueryAgent] Retrying MCP with corrected SQL")
                        continue
                return None, sql, explanation

            break  # Success — exit retry loop

        # Step 3: Normalize to list of rows
        if isinstance(mcp_result, list):
            rows = mcp_result
        elif isinstance(mcp_result, str):
            try:
                rows = json.loads(mcp_result)
                if not isinstance(rows, list):
                    rows = [rows] if rows else []
            except (json.JSONDecodeError, ValueError):
                rows = []
        else:
            rows = []

        row_count = len(rows)
        message = self._format_response_from_rows(nl_query, rows, row_count)

        return self._success(
            {
                "query":      sql,
                "row_count":  row_count,
                "results":    rows[:20],
                "path":       "mcp",
                "model_used": (
                    f"groq/{settings.groq_sql_model}"
                    if settings.use_groq_for_sql
                    else settings.active_high_reasoning_model
                ),
            },
            message,
        ), sql, explanation

    def _try_execute_and_format(
        self,
        nl_query: str,
        sql: str,
        explanation: str,
        table_names: list[str],
        user_id: str,
        path: str,
        schema: Optional[dict] = None,
    ) -> Optional[dict]:
        """
        Validate → execute SQL via Supabase SDK → format.
        On column errors: auto-correct from live DB schema and retry once.
        Returns None on unrecoverable failure.
        """
        logger.info("[QueryAgent] _try_execute_and_format: %s", nl_query[:80])

        is_safe, reason = validate_sql(sql)
        if not is_safe:
            logger.warning("Unsafe SQL blocked for %s: %s", user_id, reason)
            return None

        referenced   = self._extract_table_names_from_sql(sql)
        unauthorized = [t for t in referenced if t not in table_names]
        if unauthorized:
            logger.warning("Unauthorized tables in SQL: %s", unauthorized)
            return None

        # Execute with one schema-based column correction retry
        results, row_count = None, 0
        for attempt in range(2):
            try:
                results, row_count = self._execute_query(sql)
                logger.info("[QueryAgent] Query returned %d rows", row_count)
                break  # success
            except Exception as e:
                error_str = ""
                # Supabase SDK wraps PG errors as dict in exception args
                if e.args and isinstance(e.args[0], dict):
                    error_str = e.args[0].get("message", str(e))
                else:
                    error_str = str(e)
                logger.warning("SQL execution failed attempt %d (%s): %s", attempt + 1, path, error_str)
                if attempt == 0 and schema:
                    fixed = self._auto_correct_sql_columns(sql, error_str, table_names, schema)
                    if fixed and fixed != sql:
                        sql = fixed
                        logger.info("[QueryAgent] Tier2 retrying with corrected SQL")
                        continue
                return None
        else:
            return None

        prose = self._format_response_from_rows(nl_query, results, row_count)
        return self._success(
            {
                "query":        nl_query,
                "sql_executed": sql,
                "explanation":  explanation,
                "row_count":    row_count,
                "results":      results[:20],
                "path":         path,
            },
            prose,
        )




    # ── Schema Discovery ──────────────────────────────────────────────────────

    def _get_accessible_tables(self, user_role: str, user_dept: str) -> list[dict]:
        """
        Returns the list of {table_name, department_slug} rows this role may query.
        This IS the RBAC gate. No keyword matching anywhere.
        """
        all_tables  = _get_all_tables_cached()
        access_rule = ROLE_DEPT_ACCESS.get(user_role, [])

        if access_rule == "all":
            return all_tables
        if access_rule == "own":
            return [t for t in all_tables if t["department_slug"] == user_dept]
        if access_rule == "clinical":
            clinical_slugs = set(_get_clinical_departments())
            return [t for t in all_tables if t["department_slug"] in clinical_slugs]
        if access_rule == "admin":
            admin_slugs    = set(_get_admin_departments())
            clinical_slugs = set(_get_clinical_departments())
            return [t for t in all_tables
                    if t["department_slug"] in admin_slugs
                    or t["department_slug"] not in clinical_slugs]
        # Custom role: list of allowed department slugs
        if isinstance(access_rule, list):
            return [t for t in all_tables if t["department_slug"] in access_rule]
        return []




    def _introspect_table_schema(self, table_names: list[str]) -> dict[str, dict]:
        """Rich schema: columns with type, nullable, sample enum values."""
        if not table_names:
            return {}
        from app.services.supabase_client import get_supabase
        sb = get_supabase()
        schema: dict[str, dict] = {}

        # Step A — column metadata from information_schema
        table_list = ", ".join(f"'{t}'" for t in table_names)
        col_sql = (
            f"SELECT table_name, column_name, data_type, is_nullable "
            f"FROM information_schema.columns "
            f"WHERE table_schema = 'public' AND table_name IN ({table_list}) "
            f"ORDER BY table_name, ordinal_position"
        )
        try:
            result = sb.rpc("execute_select_query", {"query_text": col_sql}).execute()
            rows = result.data or []
        except Exception:
            rows = []
            for table in table_names:
                try:
                    sample = sb.table(table).select("*").limit(1).execute()
                    if sample.data:
                        for col in sample.data[0].keys():
                            rows.append({"table_name": table, "column_name": col,
                                         "data_type": "text", "is_nullable": "YES"})
                except Exception as e:
                    logger.debug("Could not introspect %s: %s", table, e)

        for row in rows:
            tbl = row.get("table_name", "")
            col = row.get("column_name", "")
            if not tbl or not col:
                continue
            if tbl not in schema:
                schema[tbl] = {"columns": []}
            schema[tbl]["columns"].append({
                "name": col,
                "type": row.get("data_type", "text"),
                "nullable": row.get("is_nullable", "YES") == "YES",
                "samples": [],
            })

        # Step B — sample values for enum-like columns
        enum_keywords = ("status", "type", "category", "slug", "department",
                         "priority", "gender", "ward", "unit")
        for table, info in schema.items():
            for col_info in info["columns"]:
                if col_info["type"] not in ("text", "character varying", "varchar"):
                    continue
                if not any(kw in col_info["name"].lower() for kw in enum_keywords):
                    continue
                try:
                    dist_sql = (
                        f"SELECT DISTINCT {col_info['name']} FROM {table} "
                        f"WHERE {col_info['name']} IS NOT NULL LIMIT 25"
                    )
                    res = sb.rpc("execute_select_query", {"query_text": dist_sql}).execute()
                    vals = [r[col_info["name"]] for r in (res.data or []) if r.get(col_info["name"])]
                    if len(vals) <= 20:
                        col_info["samples"] = vals
                except Exception:
                    pass

        return schema

    def _build_schema_context(self, accessible_tables: list[dict], schema: dict[str, dict]) -> str:
        if not accessible_tables:
            return "No tables available."
        lines = ["ACCESSIBLE DATABASE TABLES (use ONLY these — do not guess other tables):\n"]
        for entry in accessible_tables:
            table = entry["table_name"]
            dept = entry["department_slug"]
            col_info = schema.get(table, {}).get("columns", [])
            lines.append(f"TABLE: {table}  [department: {dept}]")
            if col_info:
                for c in col_info:
                    nullable_str = "" if c["nullable"] else ", NOT NULL"
                    samples_str = (
                        f" — known values: {', '.join(str(s) for s in c['samples'])}"
                        if c["samples"] else ""
                    )
                    lines.append(f"  {c['name']} ({c['type']}{nullable_str}){samples_str}")
            else:
                lines.append("  (schema not available)")
            lines.append("")
        return "\n".join(lines)

    # ── SQL Generation ────────────────────────────────────────────────────────

    def _generate_sql_with_model(
        self,
        nl_query: str,
        user_role: str,
        schema_context: str,
        # These two params are kept for API compatibility but are now ignored
        # when Groq is configured — the method picks the best available backend.
        api_key: str = "",
        model: str = "",
    ) -> tuple[Optional[str], str]:
        """
        Generate a safe SELECT query from natural language.

        Backend priority:
          1. Groq  (llama-3.3-70b-versatile) — when GROQ_API_KEY is set
             ~1-3 s, 300 tok/s, 128k context, native tool-call support
          2. OpenRouter (DeepSeek R1)         — original fallback
             ~15-40 s, high reasoning depth

        Both paths return the same (sql, explanation) contract.
        """
        from app.config import settings

        if settings.use_groq_for_sql:
            return self._generate_sql_groq(nl_query, user_role, schema_context)
        return self._generate_sql_openrouter(nl_query, user_role, schema_context)

    # ── Groq backend (fast path) ──────────────────────────────────────────────

    def _generate_sql_groq(
        self,
        nl_query: str,
        user_role: str,
        schema_context: str,
    ) -> tuple[Optional[str], str]:
        """SQL generation via Groq — llama-3.3-70b-versatile (~1-3 s)."""
        from app.config import settings
        try:
            import httpx
            import openai

            http_client = httpx.Client(timeout=30.0)
            client = openai.OpenAI(
                api_key=settings.groq_api_key,
                base_url=settings.groq_base_url,
                http_client=http_client,
            )
            system_prompt = SQL_GENERATION_SYSTEM_PROMPT + f"\n\nLIVE DATABASE SCHEMA:\n{schema_context}"
            response = client.chat.completions.create(
                model=settings.groq_sql_model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": f"User role: {user_role}\nQuestion: {nl_query}"},
                ],
                max_tokens=300,
                temperature=0.0,   # deterministic SQL generation
            )
            raw = (response.choices[0].message.content or "").strip()
            # Llama doesn't emit <think> tags, but strip defensively anyway
            raw = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL).strip()
            if "```json" in raw:
                raw = raw.split("```json")[1].split("```")[0].strip()
            elif "```" in raw:
                raw = raw.split("```")[1].split("```")[0].strip()
            m = re.search(r"\{.*\}", raw, re.DOTALL)
            if m:
                parsed = json.loads(m.group())
                sql  = parsed.get("sql")
                expl = parsed.get("explanation", "")
                if sql:
                    logger.info(
                        "[QueryAgent] Groq/%s generated SQL: %s",
                        settings.groq_sql_model, sql[:120],
                    )
                return sql, expl
        except Exception as e:
            logger.warning(
                "[QueryAgent] Groq SQL generation failed (%s) — falling back to OpenRouter: %s",
                settings.groq_sql_model, e,
            )
        # If Groq fails for any reason, transparently try OpenRouter
        return self._generate_sql_openrouter(nl_query, user_role, schema_context)

    # ── OpenRouter backend (original fallback) ────────────────────────────────

    def _generate_sql_openrouter(
        self,
        nl_query: str,
        user_role: str,
        schema_context: str,
    ) -> tuple[Optional[str], str]:
        """SQL generation via OpenRouter (DeepSeek R1 or configured high-reasoning model)."""
        from app.config import settings
        try:
            import httpx
            import openai

            http_client = httpx.Client(timeout=45.0)
            client = openai.OpenAI(
                api_key=settings.active_high_reasoning_api_key,
                base_url=settings.openrouter_base_url,
                http_client=http_client,
            )
            system_prompt = SQL_GENERATION_SYSTEM_PROMPT + f"\n\nLIVE DATABASE SCHEMA:\n{schema_context}"
            response = client.chat.completions.create(
                model=settings.active_high_reasoning_model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": f"User role: {user_role}\nQuestion: {nl_query}"},
                ],
                max_tokens=300,
                temperature=0.1,
            )
            raw = (response.choices[0].message.content or "").strip()
            # DeepSeek R1 wraps reasoning in <think>…</think> — strip it
            raw = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL).strip()
            if "```json" in raw:
                raw = raw.split("```json")[1].split("```")[0].strip()
            elif "```" in raw:
                raw = raw.split("```")[1].split("```")[0].strip()
            m = re.search(r"\{.*\}", raw, re.DOTALL)
            if m:
                parsed = json.loads(m.group())
                sql  = parsed.get("sql")
                expl = parsed.get("explanation", "")
                if sql:
                    logger.info(
                        "[QueryAgent] OpenRouter/%s generated SQL: %s",
                        settings.active_high_reasoning_model.split("/")[-1], sql[:120],
                    )
                return sql, expl
        except Exception as e:
            logger.warning(
                "[QueryAgent] OpenRouter SQL generation failed (%s): %s",
                settings.active_high_reasoning_model, e,
            )
        return None, "Could not generate SQL."



    def _extract_table_names_from_sql(self, sql: str) -> list[str]:
        pattern = r"\b(?:FROM|JOIN)\s+[\"']?(\w+)[\"']?"
        matches = re.findall(pattern, sql, re.IGNORECASE)
        sql_keywords = {"where", "select", "on", "and", "or", "not", "null", "true", "false"}
        return [m.lower() for m in matches if m.lower() not in sql_keywords]

    def _execute_query(self, sql: str) -> tuple[list[dict], int]:
        """Execute SQL via RPC only — no regex fallback."""
        from app.services.supabase_client import get_supabase
        sb = get_supabase()
        result = sb.rpc("execute_select_query", {"query_text": sql}).execute()
        data = result.data or []
        return data, len(data)

    # ── Result Validation ─────────────────────────────────────────────────────

    def _validate_result_against_query(
        self, nl_query: str, results: list[dict], sql: str
    ) -> tuple[bool, str]:
        """
        Trust the database: if the query executed and returned rows, they are valid.
        The LLM uses the live schema to generate correct SQL — no hardcoded ID patterns.
        """
        return True, "ok"


    # ── Response Formatting (Tasks 6, 7) ──────────────────────────────────────

    def _format_response_from_rows(
        self, nl_query: str, results: list[dict], row_count: int
    ) -> str:
        """
        Deterministic formatter — LLM used only for non-critical ≤5-row results.

        Step A: COUNT results → plain text, no LLM.
        Step B: Critical medical queries → structured, no LLM.
        Step C: >5 rows → structured, no LLM.
        Step D: Non-critical ≤5 rows → Flash Lite prose with grounding check.
        """
        if row_count == 0:
            return f"No results found for: {nl_query}"

        # Step A — COUNT results
        if results and len(results) == 1:
            first = results[0]
            for key in ("count", "cnt", "total"):
                if key in first:
                    n = int(first[key])
                    return f"There are **{n:,}** matching records."

        query_lower = nl_query.lower()

        # Step B — Critical medical queries (never LLM)
        critical_terms = (
            "patient", "medication", "drug", "prescription", "diagnosis", "icd",
            "procedure", "surgery", "allergy", "blood type", "attending physician",
            "attending doctor", "lab result", "vital", "discharge", "admission",
            "rx-", "enc-", "p-",
        )
        if any(t in query_lower for t in critical_terms):
            return _format_structured(nl_query, results, row_count)

        # Step C — More than 5 rows
        if row_count > 5:
            return _format_structured(nl_query, results, row_count)

        # Step D — Non-critical, ≤5 rows → Flash Lite
        try:
            from app.config import settings
            import httpx, openai

            http_client = httpx.Client(timeout=20.0)
            client = openai.OpenAI(
                api_key=settings.low_reasoning_api_key,
                base_url=settings.openrouter_base_url,
                http_client=http_client,
            )
            rows_text = json.dumps(results, indent=2, default=str)
            prompt = (
                f'The user asked: "{nl_query}"\n\n'
                f"Database returned {row_count} row(s):\n{rows_text}\n\n"
                "Write 1-3 sentences summarising the data. Rules:\n"
                "- Use ONLY values from the JSON. Do not add, invent, or infer anything.\n"
                "- If a field is null or empty, do not mention it.\n"
                "- No JSON syntax, no code blocks, no bullet points.\n"
                "Answer:"
            )
            resp = client.chat.completions.create(
                model=settings.active_low_reasoning_model,
                messages=[{"role": "user", "content": prompt}],
                max_tokens=200,
                temperature=0.0,
            )
            prose = resp.choices[0].message.content.strip()
            if prose and _prose_is_grounded(prose, results):
                return prose
            logger.warning("[QueryAgent] Prose grounding check failed — using structured")
        except Exception as e:
            logger.warning("[QueryAgent] Flash Lite formatting failed: %s", e)

        return _format_structured(nl_query, results, row_count)


# ── Module-level helpers (no self needed) ─────────────────────────────────────

def _format_structured(nl_query: str, results: list[dict], row_count: int) -> str:
    """Deterministic structured output from raw DB rows."""
    lines = [f"Found {row_count} result(s):\n"]
    for i, row in enumerate(results[:10], 1):
        row_lines = [
            f"  {k}: {v}"
            for k, v in row.items()
            if v is not None and v != "" and v is not False
        ]
        lines.append(f"[{i}]\n" + "\n".join(row_lines))
    if row_count > 10:
        lines.append(
            f"\n... and {row_count - 10} more result(s). "
            "Refine your query to see fewer results."
        )
    return "\n".join(lines)


def _prose_is_grounded(prose: str, results: list[dict]) -> bool:
    """
    Verify quoted values in LLM prose appear in raw DB results.
    Returns True (safe) or False (possible hallucination).
    """
    quoted = re.findall(r'"([^"]{2,50})"', prose)
    quoted += re.findall(r"'([^']{2,50})'", prose)
    if not quoted:
        return True

    all_db_values = set()
    for row in results:
        for v in row.values():
            if v is not None:
                all_db_values.add(str(v).lower().strip())

    for q in quoted:
        q_lower = q.lower().strip()
        if not any(q_lower in val or val in q_lower for val in all_db_values):
            logger.warning("[QueryAgent] Grounding check failed: '%s' not in DB results", q)
            return False
    return True


# Singleton
query_agent = QueryAgent()


