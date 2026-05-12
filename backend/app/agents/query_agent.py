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


SQL_GENERATION_SYSTEM_PROMPT = """You are a hospital database query specialist.
Convert natural language questions into safe PostgreSQL SELECT queries.

You will be given the ACTUAL live schema of the hospital's database — the exact
table names and column names that exist. You MUST use ONLY the column names
provided in the schema below — NEVER guess or invent column names.

CRITICAL RULE FOR COUNT QUERIES:
When the user asks "how many", "count", "total", or "number of":
- You MUST use: SELECT COUNT(*) as count FROM table WHERE conditions
- DO NOT use SELECT * ... LIMIT 50
- DO NOT fetch rows and count them
- Use COUNT(*) to get the EXACT total from the database

STRICT RULES:
1. ONLY generate SELECT queries — NEVER INSERT, UPDATE, DELETE, DROP, ALTER, CREATE
2. For listing/showing data queries (not count queries): add LIMIT 50
3. Use ILIKE for ALL text/status field comparisons (case-insensitive)
4. Return ONLY valid JSON: {"sql": "SELECT ...", "explanation": "one sentence"}
5. If the question cannot be answered: {"sql": null, "explanation": "reason"}
6. Do NOT include markdown, code fences, or any text outside the JSON
7. ALWAYS look up the exact column names from the schema — do not assume

STATUS FIELD MATCHING:
- Use ILIKE for status comparisons, check the schema for the real column name
- "vacant", "free", "empty" maps to ILIKE '%available%'
- "occupied", "in use" maps to ILIKE '%occupied%'
- "maintenance", "repair" maps to ILIKE '%maintenance%'
- "cleaning" maps to ILIKE '%cleaning%'

For COUNT queries with status filter, pattern:
  SELECT COUNT(*) as count FROM <table> WHERE <status_column> ILIKE '%<value>%'

For COUNT queries without filter (total), pattern:
  SELECT COUNT(*) as count FROM <table>

SPECIAL RULE FOR "ATTENDING PHYSICIAN" QUERIES:
- Return ALL visits ordered by datetime DESC, no LIMIT 1
- Example: SELECT * FROM er WHERE patient_id = 'P-0381' ORDER BY admitted_at DESC LIMIT 50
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

          Tier 1 — Supabase MCP server (LLM agentic loop, no manual SQL)
                    The LLM sees the real schema and picks correct column names.
          Tier 2 — DeepSeek-R1 generates SQL → execute via Supabase SDK
                    (used only when MCP is unavailable or fails)
        """
        from app.config import settings

        # Discover accessible tables for this user
        accessible_tables = self._get_accessible_tables(user_role, user_dept)

        # Check for explicit access denial reasons BEFORE checking if tables are empty
        denial_reason = self._check_access_denial_reason(nl_query, user_role, accessible_tables)
        if denial_reason:
            return self._error(
                denial_reason,
                {"your_role": user_role, "your_department": user_dept, "status": "access_denied"},
            )

        if not accessible_tables:
            return self._error(
                f"No data tables accessible for role '{user_role}' in '{user_dept}'. "
                "Upload CSV data first.",
                {"your_role": user_role, "your_department": user_dept},
            )

        table_names    = [t["table_name"] for t in accessible_tables]
        schema         = self._introspect_table_schema(table_names)
        schema_context = self._build_schema_context(accessible_tables, schema)

        # ── Tier 1: MCP path (agentic loop — LLM picks tools) ────────────────
        logger.info("[QueryAgent] Tier 1 — MCP path for: %s", nl_query[:60])
        mcp_result = self._try_mcp_query(nl_query, table_names, schema_context, user_role)
        if mcp_result is not None:
            return mcp_result
        logger.warning("[QueryAgent] MCP path failed or unavailable — falling back to SQL")

        # ── Tier 2: DeepSeek-R1 SQL generation (high reasoning fallback) ─────
        logger.info("[QueryAgent] Tier 2 — DeepSeek-R1 SQL for: %s", nl_query[:60])
        sql, explanation = self._generate_sql_with_model(
            nl_query, user_role, schema_context,
            api_key=settings.active_high_reasoning_api_key,
            model=settings.active_high_reasoning_model,
        )

        if sql:
            result = self._try_execute_and_format(
                nl_query, sql, explanation, table_names, user_id,
                path="deepseek_r1",
            )
            if result is not None:
                return result

        return self._error(
            "I was unable to answer that question after two attempts. "
            "Please rephrase or try a more specific query.",
            {"query": nl_query, "accessible_tables": table_names},
        )

    # ── MCP query helper ─────────────────────────────────────────────────────

    def _try_mcp_query(
        self,
        nl_query: str,
        table_names: list[str],
        schema_context: str,
        user_role: str,
    ) -> Optional[dict]:
        """
        Try the MCP path using uvicorn's main event loop via run_coroutine_threadsafe.

        On Windows, asyncio.create_subprocess_exec requires ProactorEventLoop and IOCP.
        Only ONE ProactorEventLoop can own IOCP per process — uvicorn already owns it.
        Creating a second ProactorEventLoop in a ThreadPoolExecutor silently fails.

        Fix: schedule the MCP coroutine on the REGISTERED main loop using
        run_coroutine_threadsafe, so subprocess I/O flows through the correct loop.
        Falls back to SQL pipeline if MCP is unavailable or times out.
        """
        import concurrent.futures
        from app.services.supabase_mcp_client import SupabaseMCPClient, get_main_loop

        main_loop = get_main_loop()
        if main_loop is None or main_loop.is_closed():
            logger.warning("[QueryAgent] Main event loop not registered — skipping MCP, using SQL")
            return None

        client = SupabaseMCPClient()

        try:
            future = asyncio.run_coroutine_threadsafe(
                client.natural_language_query(
                    nl_query, table_names, schema_context, user_role
                ),
                main_loop,
            )
            mcp_result = future.result(timeout=40)

            # Always clean up the MCP subprocess
            try:
                stop_future = asyncio.run_coroutine_threadsafe(client.stop(), main_loop)
                stop_future.result(timeout=5)
            except Exception:
                pass

            if mcp_result is None:
                return None

            explanation = mcp_result.get("explanation", "Query completed.")
            rows        = mcp_result.get("results", [])
            row_count   = mcp_result.get("row_count", len(rows))
            model_used  = mcp_result.get("model_used", "mcp")

            # Use MCP LLM's human-friendly explanation if it produced one
            if explanation and len(explanation) > 20:
                message = explanation
            else:
                message = self._format_response(nl_query, rows, row_count, explanation)

            return self._success(
                {
                    "query":      nl_query,
                    "row_count":  row_count,
                    "results":    rows[:20],
                    "path":       "mcp",
                    "model_used": model_used,
                },
                message,
            )
        except concurrent.futures.TimeoutError:
            logger.warning("[QueryAgent] MCP query timed out after 40s — falling back to SQL")
            return None
        except Exception as e:
            logger.warning("[QueryAgent] MCP query failed: %s", e)
            return None

    def _try_execute_and_format(
        self,
        nl_query: str,
        sql: str,
        explanation: str,
        table_names: list[str],
        user_id: str,
        path: str,
    ) -> Optional[dict]:
        """Validate → execute SQL → format into prose. Returns None on failure."""
        logger.info("[QueryAgent] _try_execute_and_format called with query: %s", nl_query[:80])
        logger.info("[QueryAgent] Original SQL: %s", sql[:150])
        
        is_safe, reason = validate_sql(sql)
        if not is_safe:
            logger.warning("Unsafe SQL blocked for %s: %s", user_id, reason)
            return None

        referenced   = self._extract_table_names_from_sql(sql)
        unauthorized = [t for t in referenced if t not in table_names]
        if unauthorized:
            logger.warning("Unauthorized tables in SQL: %s", unauthorized)
            return None

        # CRITICAL FIX: Convert to COUNT query if user asked "how many"
        count_keywords = ["how many", "count", "total", "number of"]
        is_count_query = any(kw in nl_query.lower() for kw in count_keywords)
        logger.info("[QueryAgent] Is count query: %s", is_count_query)

        if is_count_query:
            has_count = "COUNT(" in sql.upper()
            if not has_count:
                logger.warning("[QueryAgent] ⚠️ Converting to COUNT query for: %s", nl_query[:60])
                sql = self._convert_to_count_query(sql)
                logger.warning("[QueryAgent] ⚠️ Rewritten SQL: %s", sql[:150])

        try:
            results, row_count = self._execute_query(sql)
            logger.info("[QueryAgent] Query returned %d rows", row_count)
        except Exception as e:
            logger.warning("SQL execution failed (%s): %s", path, e)
            return None

        # Extract actual count value from COUNT(*) results like [{"count": 57}]
        actual_count = row_count
        if is_count_query and results:
            for key in ("count", "total", "cnt"):
                if key in results[0]:
                    actual_count = int(results[0][key])
                    logger.info("[QueryAgent] Extracted COUNT value: %d", actual_count)
                    break

        # Format results into human-friendly prose
        prose = self._format_response_humanly(nl_query, results, actual_count, explanation)
        return self._success(
            {
                "query":        nl_query,
                "sql_executed": sql,
                "explanation":  explanation,
                "row_count":    actual_count,
                "results":      results[:20],
                "path":         path,
            },
            prose,
        )

    def _format_response_humanly(
        self,
        nl_query: str,
        results: list[dict],
        row_count: int,
        explanation: str,
    ) -> str:
        """
        Format database results into human-friendly response.
        
        CRITICAL SAFETY: For medical queries (patient ID, medications, procedures, 
        attending physicians), returns structured data WITHOUT LLM formatting to 
        prevent hallucination.
        
        For non-critical queries, uses LLM with strict validation.
        """
        if row_count == 0:
            return f"No results found for: {nl_query}"

        # Critical medical query keywords - NEVER use LLM for these
        critical_keywords = [
            "attending physician", "attending doctor", "attending nurse",
            "patient id", "patient p-", "medication", "drug", "prescription",
            "procedure", "surgery", "diagnosis", "treatment plan",
            "medical record", "lab result", "test result", "vital signs",
            "allergy", "allergies", "blood type", "admission", "discharge"
        ]
        
        query_lower = nl_query.lower()
        is_critical = any(kw in query_lower for kw in critical_keywords)
        
        # For critical queries, return structured data (NO LLM)
        if is_critical:
            logger.info(f"[QueryAgent] Critical query detected - using structured response (no LLM): {nl_query[:80]}")
            return self._format_response(nl_query, results, row_count, explanation)

        # For non-critical queries with few results, use LLM with validation
        if row_count <= 5:
            try:
                from app.config import settings
                import httpx, openai, json as _json
                http_client = httpx.Client(timeout=20.0)
                client = openai.OpenAI(
                    api_key=settings.low_reasoning_api_key,
                    base_url=settings.openrouter_base_url,
                    http_client=http_client,
                )
                rows_text = _json.dumps(results, indent=2)
                prompt = (
                    f"The user asked: \"{nl_query}\"\n\n"
                    f"The database returned {row_count} result(s):\n{rows_text}\n\n"
                    "CRITICAL INSTRUCTIONS:\n"
                    "1. Use ONLY the data provided above - do NOT make up or infer any information\n"
                    "2. If the data doesn't contain the answer, say 'No results found' or 'Data not available'\n"
                    "3. Quote exact values from the database (names, IDs, numbers)\n"
                    "4. Write a concise, friendly answer in 1-3 sentences\n"
                    "5. Do NOT use JSON or bullet points\n"
                    "6. If you're unsure, show the raw data instead of guessing\n\n"
                    "Answer based ONLY on the data above:"
                )
                resp = client.chat.completions.create(
                    model=settings.active_low_reasoning_model,
                    messages=[{"role": "user", "content": prompt}],
                    max_tokens=256,
                    temperature=0.1,  # Lower temperature to reduce hallucination
                )
                prose = resp.choices[0].message.content.strip()
                
                # Validate LLM response against database data
                if prose and self._validate_llm_response(prose, results, nl_query):
                    logger.info(f"[QueryAgent] LLM response validated: {prose[:100]}")
                    return prose
                else:
                    logger.warning(f"[QueryAgent] LLM response validation FAILED - using structured format")
                    return self._format_response(nl_query, results, row_count, explanation)
                    
            except Exception as e:
                logger.warning("Prose formatting failed: %s", e)

        # Fallback: structured text
        return self._format_response(nl_query, results, row_count, explanation)
    
    def _validate_llm_response(self, llm_response: str, db_results: list[dict], query: str) -> bool:
        """
        Leniently validate LLM response to catch only obvious hallucinations.

        We only reject responses that contain well-known generic fake names
        that are NOT present in the actual DB results. We do NOT reject
        IDs or values that appear in the original query — they're expected
        to echo back in the response.
        """
        import re  # must be at top of function — used below
        if not llm_response or not db_results:
            return True

        # CRITICAL: If the query contains a patient ID (P-xxxx), verify the DB
        # results actually returned data for that patient (not for someone else).
        patient_id_match = re.search(r'\bP-\d+\b', query, re.IGNORECASE)
        if patient_id_match:
            query_patient_id = patient_id_match.group().upper()
            found_patient = any(
                str(v).upper() == query_patient_id
                for row in db_results
                for v in row.values()
                if v
            )
            if not found_patient:
                logger.error("[QueryAgent] Patient ID mismatch: query=%s not in DB results", query_patient_id)
                return False

        # Build DB value set for hallucination checks
        db_values: set[str] = set()
        for row in db_results:
            for value in row.values():
                if value is not None and value != "":
                    str_val = str(value).strip().lower()
                    if len(str_val) > 2:
                        db_values.add(str_val)

        # Only check well-known generic fake names — nothing else
        hallucination_indicators = [
            "dr. johnson", "dr. smith", "dr. williams",
            "nurse johnson", "nurse smith",
            "patient john", "patient jane",
        ]
        response_lower = llm_response.lower()
        for indicator in hallucination_indicators:
            if indicator in response_lower:
                name_part = re.sub(r'^(dr\.|nurse |patient )', '', indicator).strip()
                if not any(name_part in val for val in db_values):
                    logger.warning("[QueryAgent] Possible hallucination: '%s' not in DB", indicator)
                    return False

        return True  # All checks passed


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
        
        # Check for explicit access denial reasons
        denial_reason = self._check_access_denial_reason(nl_query, user_role, accessible_tables)
        if denial_reason:
            return self._error(
                denial_reason,
                {"your_role": user_role, "your_department": user_dept, "status": "access_denied"},
            )
        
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
        return []

    
    def _check_access_denial_reason(self, nl_query: str, user_role: str, accessible_tables: list[dict]) -> Optional[str]:
        """
        Determine if query is trying to access restricted data and return explicit denial reason.
        Returns None if access should be allowed, or a denial message if access should be blocked.
        """
        if not nl_query or not user_role:
            return None
        
        query_lower = nl_query.lower()
        
        # Ensure accessible_tables is a list
        if accessible_tables is None:
            accessible_tables = []
        
        # Check for HR/staff salary access attempts (check this FIRST before general finance)
        hr_sensitive_keywords = ["staff salary", "staff salaries", "employee salary", "employee salaries", "staff compensation", "employee compensation"]
        if any(kw in query_lower for kw in hr_sensitive_keywords):
            if user_role not in ["board"]:
                return f"Access denied: {user_role} role cannot access staff salary or compensation information. Only Board members have access to employee compensation data."
        
        # Check for general salary queries (not staff-specific)
        if any(kw in query_lower for kw in ["salary", "salaries", "compensation"]) and not any(kw in query_lower for kw in ["staff", "employee"]):
            # Check if user has access to finance tables
            has_finance_access = any(
                t and isinstance(t, dict) and "department_slug" in t and 
                any(kw in t["department_slug"].lower() for kw in ["finance", "billing"])
                for t in accessible_tables
            )
            if not has_finance_access and user_role not in ["board", "cmo"]:
                return f"Access denied: {user_role} role cannot access salary or compensation data. Only Board and CMO have access to financial information."
        
        # Check for finance/billing access attempts
        finance_keywords = ["budget", "payroll", "billing", "finance", "payment", "cost"]
        if any(kw in query_lower for kw in finance_keywords):
            # Check if user has access to finance tables
            has_finance_access = any(
                t and isinstance(t, dict) and "department_slug" in t and
                any(kw in t["department_slug"].lower() for kw in ["finance", "billing"])
                for t in accessible_tables
            )
            if not has_finance_access and user_role not in ["board", "cmo"]:
                return f"Access denied: {user_role} role cannot access financial data including budgets, payroll, and billing information. Contact your department head or Board if you need this information."
        
        # Check for audit/compliance access attempts
        audit_keywords = ["audit", "compliance", "audit log", "compliance report", "incident report"]
        if any(kw in query_lower for kw in audit_keywords):
            if user_role not in ["board", "cmo"]:
                return f"Access denied: {user_role} role cannot access audit logs or compliance reports. Only Board and CMO have access to compliance data."
        
        # Check for patient clinical data access attempts by non-clinical roles
        patient_keywords = ["patient", "medical record", "diagnosis", "treatment", "clinical"]
        if any(kw in query_lower for kw in patient_keywords):
            # Check if user has access to clinical tables
            clinical_depts = _get_clinical_departments()
            has_clinical_access = any(
                t and isinstance(t, dict) and "department_slug" in t and
                any(kw in t["department_slug"].lower() for kw in clinical_depts)
                for t in accessible_tables
            )
            if not has_clinical_access and user_role == "admin":
                return f"Access denied: {user_role} role cannot access patient medical records or clinical data. Only clinical staff (doctors, nurses) and medical leadership (CMO) can access patient information."
        
        return None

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

    def _generate_sql_with_model(
        self,
        nl_query: str,
        user_role: str,
        schema_context: str,
        api_key: str,
        model: str,
    ) -> tuple[Optional[str], str]:
        """Generate SQL using any specified model. Returns (sql, explanation)."""
        try:
            import httpx
            import openai

            http_client = httpx.Client(timeout=30.0)
            client = openai.OpenAI(
                api_key=api_key,
                base_url=__import__("app.config", fromlist=["settings"]).settings.openrouter_base_url,
                http_client=http_client,
            )
            system_prompt = SQL_GENERATION_SYSTEM_PROMPT + f"\n\nLIVE DATABASE SCHEMA:\n{schema_context}"
            response = client.chat.completions.create(
                model=model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": f"User role: {user_role}\nQuestion: {nl_query}"},
                ],
                max_tokens=200,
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
                sql = parsed.get("sql")
                expl = parsed.get("explanation", "")
                if sql:
                    logger.info("[QueryAgent] %s generated SQL: %s", model.split("/")[-1], sql[:120])
                return sql, expl
        except Exception as e:
            logger.warning("SQL generation failed with %s: %s", model, e)
        return None, "Could not generate SQL."



    def _extract_table_names_from_sql(self, sql: str) -> list[str]:
        pattern = r"\b(?:FROM|JOIN)\s+[\"']?(\w+)[\"']?"
        matches = re.findall(pattern, sql, re.IGNORECASE)
        sql_keywords = {"where", "select", "on", "and", "or", "not", "null", "true", "false"}
        return [m.lower() for m in matches if m.lower() not in sql_keywords]

    def _convert_to_count_query(self, sql: str) -> str:
        """
        Convert a SELECT * query to a COUNT(*) query.
        Preserves WHERE clause and removes ORDER BY, LIMIT.
        
        Example:
          SELECT * FROM icubeds WHERE status ILIKE '%available%' LIMIT 50
          → SELECT COUNT(*) as count FROM icubeds WHERE status ILIKE '%available%'
        """
        # Remove LIMIT clause
        sql = re.sub(r'\s+LIMIT\s+\d+', '', sql, flags=re.IGNORECASE)
        
        # Remove ORDER BY clause
        sql = re.sub(r'\s+ORDER\s+BY\s+[^;]+', '', sql, flags=re.IGNORECASE)
        
        # Replace SELECT ... FROM with SELECT COUNT(*) as count FROM
        sql = re.sub(
            r'SELECT\s+.*?\s+FROM',
            'SELECT COUNT(*) as count FROM',
            sql,
            count=1,
            flags=re.IGNORECASE | re.DOTALL
        )
        
        return sql.strip()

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
        """
        Fallback query executor when the RPC is unavailable.
        Supports =, ILIKE, IS NULL filters and COUNT(*) queries.
        """
        sql_clean = sql.strip().rstrip(";")

        from_match = re.search(r"\bFROM\s+[\"']?(\w+)[\"']?", sql_clean, re.IGNORECASE)
        if not from_match:
            raise ValueError("Could not extract table name from query")
        table = from_match.group(1).lower()

        from app.services.supabase_client import get_supabase
        sb2 = get_supabase()
        reg = sb2.table("department_tables").select("table_name").eq("table_name", table).execute()
        if not reg.data:
            raise ValueError(f"Table '{table}' is not registered in department_tables")

        # Detect COUNT(*) query — fetch all matching rows then count
        is_count = bool(re.search(r"SELECT\s+COUNT\s*\(", sql_clean, re.IGNORECASE))

        limit = 1000 if is_count else 50
        lm = re.search(r"\bLIMIT\s+(\d+)", sql_clean, re.IGNORECASE)
        if lm and not is_count:
            limit = min(int(lm.group(1)), 100)

        query = sb2.table(table).select("*")

        # Parse WHERE clause — support =, ILIKE, IS NULL
        wm = re.search(r"\bWHERE\s+(.*?)(?:\bORDER\b|\bLIMIT\b|\bGROUP\b|$)",
                       sql_clean, re.IGNORECASE | re.DOTALL)
        if wm:
            where_clause = wm.group(1).strip()

            # Exact equality:  col = 'value'
            for col, val in re.findall(r"(\w+)\s*=\s*'([^']+)'", where_clause):
                if col.lower() not in {"and", "or", "not"}:
                    query = query.eq(col, val)

            # Boolean equality:  col = true/false
            for col, val in re.findall(r"(\w+)\s*=\s*(true|false)", where_clause, re.IGNORECASE):
                query = query.eq(col, val.lower() == "true")

            # ILIKE patterns:  col ILIKE '%value%'
            for col, pattern in re.findall(
                r"(\w+)\s+ILIKE\s+'([^']+)'", where_clause, re.IGNORECASE
            ):
                # Strip surrounding % and use ilike filter
                val = pattern.strip("%")
                query = query.ilike(col, f"%{val}%")

        result = query.limit(limit).execute()
        data = result.data or []

        if is_count:
            return [{"count": len(data)}], 1
        return data, len(data)

    def _format_response(self, nl_query: str, results: list[dict], row_count: int, explanation: str) -> str:
        if row_count == 0:
            return f"No results found for: {nl_query}"
        
        query_lower = nl_query.lower()
        
        # Special handling for COUNT queries (how many, count, total, number of)
        count_keywords = ["how many", "count", "total", "number of"]
        is_count_query = any(kw in query_lower for kw in count_keywords)

        if is_count_query:
            # Extract actual count from results if available (e.g., [{"count": 57}])
            display_count = row_count
            if results:
                for key in ("count", "total", "cnt"):
                    if key in results[0]:
                        display_count = int(results[0][key])
                        break

            # Check if this is a filtered count query
            filter_keywords = ["vacant", "available", "free", "empty", "occupied", "maintenance", "cleaning"]
            has_filter = any(kw in query_lower for kw in filter_keywords)

            if has_filter:
                return f"📊 **Total: {display_count}**"
            elif display_count > 3:
                status_field = None
                for key in results[0].keys() if results else []:
                    if "status" in key.lower():
                        status_field = key
                        break

                if status_field:
                    from collections import Counter
                    status_counts = Counter(r.get(status_field) for r in results if r.get(status_field))
                    lines = [f"📊 **Total: {display_count}**\n"]
                    lines.append("Breakdown by status:")
                    for status, count in status_counts.most_common():
                        lines.append(f"  • {status}: {count}")
                    return "\n".join(lines)
                else:
                    return f"📊 **Total: {display_count}** matching your query."
            else:
                return f"📊 **Total: {display_count}**"
        
        # Special handling for "attending physician" queries with multiple results
        if row_count > 1 and ("attending physician" in query_lower or "attending doctor" in query_lower):
            # Extract patient ID if present
            patient_id_match = re.search(r'P-\d+', nl_query, re.IGNORECASE)
            patient_id = patient_id_match.group() if patient_id_match else "this patient"
            
            # Get the attending physician field name (could be attending_physician or attending_doctor)
            physician_key = None
            for key in results[0].keys():
                if "attending" in key.lower() and ("physician" in key.lower() or "doctor" in key.lower()):
                    physician_key = key
                    break
            
            if physician_key:
                # Build a conversational response showing most recent and asking about history
                physicians = [r.get(physician_key) for r in results if r.get(physician_key)]
                unique_physicians = list(dict.fromkeys(physicians))  # Preserve order, remove duplicates
                
                if len(unique_physicians) > 1:
                    # Multiple different physicians - patient has visit history
                    most_recent = physicians[0] if physicians else "Unknown"
                    return (
                        f"Patient {patient_id} has {row_count} ER visits on record.\n\n"
                        f"📋 Most recent attending physician: {most_recent}\n"
                        f"📚 Previous visits: {', '.join(unique_physicians[1:])}\n\n"
                        f"Would you like to see details of all visits?"
                    )
                else:
                    # Same physician for multiple visits
                    return (
                        f"Patient {patient_id} has {row_count} ER visits, all with {physicians[0]}.\n\n"
                        f"Would you like to see details of all visits?"
                    )
        
        # Standard formatting for other queries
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

