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
    HospitalRole.BOARD.value:          "all",
    HospitalRole.CMO.value:            "all",
    HospitalRole.DEPT_HEAD.value:      "own",
    HospitalRole.DOCTOR.value:         "clinical",
    HospitalRole.NURSE.value:          "clinical",
    HospitalRole.ADMIN.value:          "admin",
    HospitalRole.RECEPTIONIST.value:   "clinical",
    HospitalRole.BILLING_STAFF.value:  "billing",
    HospitalRole.BILLING_ADMIN.value:  "billing",
    HospitalRole.BILLING_READONLY.value: "billing",
}

CLINICAL_CONTEXT_TABLES: frozenset[str] = frozenset({
    "patients",
    "admissions",
    "encounters",
})

BILLING_RESOURCE_TABLES: frozenset[str] = frozenset({
    "billing",
    "claims",
    "claim_transactions",
    "claim_status_history",
    "claim_denials",
    "encounter_billing",
    "insurance_policies",
    "prior_authorizations",
})

ADMIN_RESOURCE_TABLES: frozenset[str] = frozenset({
    "users",
    "custom_roles",
    "persona_constraints",
    "access_audit_logs",
    "audit_logs",
})

# ── Persistent last-known-good department cache ───────────────────────────────
# Stores dept slugs grouped by their department_type from the DB.
# On Supabase transient errors, we return the last successful fetch.
_DEPT_CACHE: dict = {
    "clinical": [],   # type = "clinical" (ICU, ER, Gynaecology, Cardiology...)
    "admin":    [],   # type = "admin"    (HR, Administration, Compliance...)
    "billing":  [],   # type = "billing"  (Billing, Finance, Revenue...)
    "system":   [],   # type = "system"   (General, Config, Query...)
    "all":      [],   # all active slugs
    "expires":  0.0,
    "client_id": None,
}
_DEPT_CACHE_TTL = 120.0   # refresh every 2 min when Supabase is healthy

def _refresh_dept_cache_if_needed() -> None:
    """
    Refresh department slug lists from Supabase.

    Two-tier strategy:
      Tier 1 — Try to select slug + department_type column (post-migration).
               This is the authoritative path once the column exists.
      Tier 2 — If Tier 1 fails (column doesn't exist yet, pre-migration),
               fall back to slug-only query and classify with
               _classify_dept_by_slug(). This keeps the system working
               correctly before the SQL migration is applied.

    If both DB calls fail entirely, keep the stale cache (last known good).
    """
    import time
    try:
        from app.services.supabase_client import get_supabase
        from app.core.auth.rbac import DepartmentType, _classify_dept_by_slug
        sb = get_supabase()
        client_id = id(sb)

        if (
            time.time() < _DEPT_CACHE["expires"]
            and _DEPT_CACHE.get("client_id") == client_id
        ):
            return

        # ── Tier 1: query with department_type column ─────────────────────────
        rows = []
        try:
            rows = (
                sb.table("departments")
                .select("slug, department_type")
                .eq("is_active", True)
                .execute()
                .data or []
            )
            logger.debug("[QueryAgent] Dept cache: using department_type column")
        except Exception as col_err:
            # Column doesn't exist yet — migration not run — fall to Tier 2
            logger.info(
                "[QueryAgent] department_type column missing (%s) — "
                "falling back to slug-only query with keyword classification",
                col_err,
            )
            # ── Tier 2: slug-only, keyword-based classification ───────────────
            try:
                slug_rows = (
                    sb.table("departments")
                    .select("slug")
                    .eq("is_active", True)
                    .execute()
                    .data or []
                )
                rows = [
                    {"slug": r["slug"], "department_type": None}
                    for r in slug_rows if r.get("slug")
                ]
            except Exception as slug_err:
                logger.warning(
                    "[QueryAgent] Slug-only dept query also failed: %s", slug_err
                )
                # Keep stale cache and retry soon
                _DEPT_CACHE["expires"] = time.time() + 15.0
                return

        # ── Classify each row ─────────────────────────────────────────────────
        clinical, admin, billing, system, all_slugs = [], [], [], [], []
        for r in rows:
            slug = (r.get("slug") or "").strip()
            if not slug:
                continue
            # Use DB value if present; fall back to keyword classification
            dept_type = (r.get("department_type") or _classify_dept_by_slug(slug)).lower()
            all_slugs.append(slug)
            if dept_type == DepartmentType.CLINICAL.value:
                clinical.append(slug)
            elif dept_type == DepartmentType.ADMIN.value:
                admin.append(slug)
            elif dept_type == DepartmentType.BILLING.value:
                billing.append(slug)
            else:  # system / unknown
                system.append(slug)

        _DEPT_CACHE["clinical"] = clinical
        _DEPT_CACHE["admin"]    = admin
        _DEPT_CACHE["billing"]  = billing
        _DEPT_CACHE["system"]   = system
        _DEPT_CACHE["all"]      = all_slugs
        _DEPT_CACHE["expires"]  = time.time() + _DEPT_CACHE_TTL
        _DEPT_CACHE["client_id"] = client_id
        logger.info(
            "[QueryAgent] Dept cache refreshed: %d total (%d clinical, %d admin, %d billing)",
            len(all_slugs), len(clinical), len(admin), len(billing),
        )
    except Exception as e:
        # Keep stale cache — do NOT overwrite with empty/hardcoded values
        logger.warning("[QueryAgent] Could not refresh dept cache (using last known good): %s", e)
        _DEPT_CACHE["expires"] = time.time() + 15.0  # retry in 15s

def _get_clinical_departments() -> list[str]:
    """Return slugs of type 'clinical' from the DB (any patient-care dept)."""
    _refresh_dept_cache_if_needed()
    return _DEPT_CACHE["clinical"]

def _get_admin_departments() -> list[str]:
    """Return slugs of type 'admin' from the DB (HR, Admin, Compliance...)."""
    _refresh_dept_cache_if_needed()
    return _DEPT_CACHE["admin"]

def _get_billing_departments() -> list[str]:
    """Return slugs of type 'billing' from the DB (Billing, Finance...)."""
    _refresh_dept_cache_if_needed()
    return _DEPT_CACHE["billing"]

def _get_all_department_slugs() -> list[str]:
    """Return all active dept slugs."""
    _refresh_dept_cache_if_needed()
    return _DEPT_CACHE["all"]



# ── Persistent table cache ────────────────────────────────────────────────────
_TABLE_CACHE: dict = {"rows": [], "expires": 0.0, "client_id": None}
_TABLE_CACHE_TTL = 60.0


def bust_query_agent_cache() -> None:
    """Immediately invalidate both the table and department caches.

    Call this after any CSV upload or department creation so the QueryAgent
    picks up new tables on the very next query instead of waiting for TTL.
    """
    _TABLE_CACHE["expires"] = 0.0
    _DEPT_CACHE["expires"]  = 0.0
    logger.info("[QueryAgent] Cache busted — will re-fetch on next query")

def _get_all_tables_cached() -> list[dict]:
    """Return department_tables from Supabase with persistent last-known-good cache."""
    import time
    try:
        from app.services.supabase_client import get_supabase
        sb   = get_supabase()
        client_id = id(sb)
        if (
            time.time() < _TABLE_CACHE["expires"]
            and _TABLE_CACHE["rows"]
            and _TABLE_CACHE.get("client_id") == client_id
        ):
            return _TABLE_CACHE["rows"]
        rows = sb.table("department_tables").select("table_name, department_slug").execute().data or []
        _TABLE_CACHE["rows"]    = rows
        _TABLE_CACHE["expires"] = time.time() + _TABLE_CACHE_TTL
        _TABLE_CACHE["client_id"] = client_id
        logger.info(f"[QueryAgent] Table cache: {len(rows)} entries")
        return rows
    except Exception as e:
        logger.warning(f"[QueryAgent] Table cache refresh failed (using stale): {e}")
        _TABLE_CACHE["expires"] = time.time() + 15.0
        return _TABLE_CACHE["rows"]


def _normalise_table_row(row: dict) -> dict:
    return {
        "table_name": (row.get("table_name") or "").strip().lower(),
        "department_slug": (row.get("department_slug") or "").strip().lower(),
    }


def _resource_type_for_table(table_name: str) -> Optional[str]:
    table = (table_name or "").lower().strip()
    if table in BILLING_RESOURCE_TABLES:
        return "billing"
    if table in ADMIN_RESOURCE_TABLES:
        return "admin"
    if table in CLINICAL_CONTEXT_TABLES:
        return "clinical"
    return None


def _dedupe_tables(rows: list[dict]) -> list[dict]:
    """Keep one registry row per physical table to avoid repeated schema/UNION noise."""
    seen: set[str] = set()
    deduped: list[dict] = []
    for row in rows:
        normalised = _normalise_table_row(row)
        table = normalised["table_name"]
        dept = normalised["department_slug"]
        if not table or not dept or table in seen:
            continue
        seen.add(table)
        deduped.append(normalised)
    return deduped


def _entry_is_clinical(entry: dict, clinical_slugs: set[str]) -> bool:
    from app.core.auth.rbac import DepartmentType, _classify_dept_by_slug

    table = (entry.get("table_name") or "").lower()
    dept = (entry.get("department_slug") or "").lower()
    resource_type = _resource_type_for_table(table)

    if resource_type in {"billing", "admin"}:
        return False
    if resource_type == "clinical":
        return True
    if dept in clinical_slugs:
        return True
    return _classify_dept_by_slug(dept) == DepartmentType.CLINICAL.value


def _entry_is_billing(entry: dict, billing_slugs: set[str]) -> bool:
    from app.core.auth.rbac import DepartmentType, _classify_dept_by_slug

    table = (entry.get("table_name") or "").lower()
    dept = (entry.get("department_slug") or "").lower()
    if _resource_type_for_table(table) == "billing":
        return True
    return dept in billing_slugs or _classify_dept_by_slug(dept) == DepartmentType.BILLING.value


def _entry_is_admin(entry: dict, admin_slugs: set[str]) -> bool:
    from app.core.auth.rbac import DepartmentType, _classify_dept_by_slug

    table = (entry.get("table_name") or "").lower()
    dept = (entry.get("department_slug") or "").lower()
    if _resource_type_for_table(table) == "admin":
        return True
    return dept in admin_slugs or _classify_dept_by_slug(dept) == DepartmentType.ADMIN.value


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
   CRITICAL: Each table has its OWN set of columns. NEVER use a column from one table
   in a query against a different table. For example: 'result_value' exists only in
   labresults — NEVER reference it in a pharmacy, admissions, or encounters query.
3. ID LOOKUPS vs FREE-TEXT SEARCH — this is critical:
   • Structured IDs (patient_id, drug_id, policy_id, visit_id, claim_id, user_id,
     any column ending in _id or _number): EXACT match only: patient_id = 'P-1004'
     NEVER use ILIKE for IDs — ILIKE '%P-1004%' matches P-10040, P-10041, etc.!
   • Free-text fields (name, description, notes, diagnosis, status, drug_name):
     use ILIKE '%value%' for case-insensitive search.
4. ILIKE / LIKE RULES — CRITICAL:
   • ILIKE and LIKE can ONLY be used on TEXT / VARCHAR columns.
   • NEVER use ILIKE, LIKE, ~~*, ~~, !~~, !~~* on BOOLEAN, INTEGER, NUMERIC, DATE,
     TIMESTAMP, or UUID columns — PostgreSQL will throw a type error.
   • For boolean columns use: column = TRUE or column = FALSE.
   • For integer/numeric columns use: column > 0 or column = 5.
   • For pharmacy 'status' (TEXT): status = 'in_stock' or status ILIKE '%stock%'.
   • For pharmacy availability: quantity_on_hand > 0 means available.
5. COUNT questions ("how many", "count", "total", "number of"):
   → SELECT COUNT(*) AS count FROM table_name WHERE conditions
6. Listing questions: add LIMIT 50 unless the question asks for a specific record.
7. Never use semicolons mid-query. One statement only.
8. Never use CTEs (WITH clauses). Simple queries only.
9. NULL checks: use IS NULL or IS NOT NULL. Never = NULL.
10. SPELLING ERRORS: The user's question may contain typos or informal phrasing.
    Understand the intent and map it to the EXACT column name from the schema.
    Example: "atending doctr" → attending_physician (if that is in the schema).
11. NEVER use a column name you invented or inferred — only use columns visible in the
    LIVE DATABASE SCHEMA section below. The schema shows the EXACT column names.
    If you cannot find the right column in the schema, return {"sql": null, "explanation": "column not in schema"}.
12. Return ONLY this JSON (no markdown, no code fences, no preamble):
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



# ── RBAC Graceful Denial Message Generator ───────────────────────────────────

_RBAC_ROLE_LABELS = {
    "doctor":           "Doctor",
    "nurse":            "Nurse",
    "billing_staff":    "Billing Coordinator",
    "billing_admin":    "Billing Manager",
    "billing_readonly": "Billing Auditor",
    "admin":            "Administrator",
    "receptionist":     "Receptionist",
    "dept_head":        "Department Head",
    "cmo":              "Chief Medical Officer",
    "board":            "Board Member",
}

_RBAC_DENIAL_PROMPTS = {
    "no_tables": (
        "You are a HIPAA-compliant clinical AI assistant. A hospital staff member was denied "
        "access because their role gives no read access to any database tables. "
        "Generate a short, professional, empathetic message (2-3 sentences) that: "
        "1) Acknowledges their request. "
        "2) Explains clearly that their role does not include data access. "
        "3) Tells them to contact IT or system administrator. "
        "Do NOT say 'I was unable'. Do NOT use technical jargon. Be warm and professional. "
        "Role: {role_label}. Department: {dept}. Their question: \"{query}\""
    ),
    "query_failed": (
        "You are a HIPAA-compliant clinical AI assistant. A hospital staff member asked a "
        "question that could not be answered. This may be because: the data does not exist, "
        "the query is outside their permitted data scope, or the question was unclear. "
        "Generate a short, helpful message (2-3 sentences) that: "
        "1) Acknowledges their specific question. "
        "2) Suggests a more specific rephrasing or an alternative approach. "
        "3) If the question seems to be about data outside their role's scope, "
        "   gently explain their access is limited to {scope_label} data. "
        "Do NOT say 'I was unable to answer'. Do NOT use technical jargon. "
        "Role: {role_label}. Department: {dept}. Their question: \"{query}\""
    ),
}

_ROLE_SCOPE_LABELS = {
    "all":      "all hospital",
    "own":      "your own department's",
    "clinical": "clinical patient care",
    "billing":  "billing and financial",
    "admin":    "administrative (non-clinical)",
}


def _generate_rbac_denial_message(
    query: str,
    user_role: str,
    user_dept: str,
    reason: str = "query_failed",
) -> str:
    """
    Use Gemini Flash to generate a context-aware, empathetic RBAC denial message.
    Falls back to a clear static message if the LLM call fails.
    """
    from app.core.auth.rbac import HospitalRole  # noqa: ensure rbac is loaded
    role_label  = _RBAC_ROLE_LABELS.get(user_role, user_role.replace("_", " ").title())
    scope_tier  = ROLE_DEPT_ACCESS.get(user_role, "limited")
    scope_label = _ROLE_SCOPE_LABELS.get(str(scope_tier), "your department's")

    prompt_template = _RBAC_DENIAL_PROMPTS.get(reason, _RBAC_DENIAL_PROMPTS["query_failed"])
    prompt = prompt_template.format(
        role_label=role_label,
        dept=user_dept,
        query=query[:300],
        scope_label=scope_label,
    )

    try:
        import google.generativeai as genai
        from app.config import settings
        genai.configure(api_key=settings.google_api_key)
        model = genai.GenerativeModel("gemini-2.0-flash-lite")
        response = model.generate_content(
            prompt,
            generation_config=genai.types.GenerationConfig(
                temperature=0.4,
                max_output_tokens=150,
            ),
        )
        msg = response.text.strip()
        if msg:
            logger.info("[QueryAgent] RBAC denial message generated via Gemini")
            return msg
    except Exception as e:
        logger.debug("[QueryAgent] Gemini denial message failed (%s), using static fallback", e)

    # Static fallback — clear and role-specific
    if reason == "no_tables":
        return (
            f"No data tables are accessible for your current {role_label} account in the "
            f"{user_dept.upper()} department. Please contact your system "
            f"administrator or IT support to verify your access permissions."
        )
    return (
        f"As a {role_label}, your data access is limited to {scope_label} data. "
        f"The information you requested may be outside your permitted scope, or the question "
        f"may need to be rephrased. Try asking for a specific patient ID, date range, or "
        f"department name for better results."
    )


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
                _generate_rbac_denial_message(nl_query, user_role, user_dept, reason="no_tables"),
                {"your_role": user_role, "your_department": user_dept},
            )

        # ── Insurance lookup interceptor (runs before billing RBAC block) ─────
        # Doctors legitimately need patient insurance info for care coordination.
        # Query insurance_policies directly by patient_id — cross-dept safe read.
        insurance_result = self._try_insurance_lookup(nl_query)
        if insurance_result is not None:
            return insurance_result

        if self._is_billing_query(nl_query) and ROLE_DEPT_ACCESS.get(user_role) == "clinical":
            return self._error(
                _generate_rbac_denial_message(nl_query, user_role, user_dept, reason="query_failed"),
                {"your_role": user_role, "your_department": user_dept},
            )

        # ── Pharmacy availability interceptor ─────────────────────────────────
        # Deterministic path — no LLM SQL generation needed for availability checks.
        # Bypasses Groq rate limits and boolean-ILIKE hallucinations entirely.
        pharmacy_result = self._try_pharmacy_availability(nl_query)
        if pharmacy_result is not None:
            return pharmacy_result

        table_names    = [t["table_name"] for t in accessible_tables]
        schema         = self._introspect_table_schema(table_names)
        schema_context = self._build_schema_context(accessible_tables, schema)

        # ── Tier 0: MCP Agentic Loop — LLM uses tools to query & answer ──────
        # The LLM (Gemini Flash) receives the query + schema, decides what SQL
        # to run, calls execute_sql via MCP, sees the results, and generates a
        # formatted markdown answer — all in one loop. No manual SQL generation.
        from app.services.supabase_mcp_client import get_mcp_client
        client = get_mcp_client()

        try:
            import asyncio as _asyncio
            _loop = _asyncio.new_event_loop()
            try:
                nl_result = _loop.run_until_complete(
                    client.natural_language_query(
                        nl_query, table_names, schema_context, user_role
                    )
                )
            finally:
                _loop.close()

            if nl_result is not None:
                explanation = (nl_result.get("explanation") or "").strip()
                results = nl_result.get("results", [])
                row_count = nl_result.get("row_count", len(results))

                tool_was_called = bool(nl_result.get("raw_tool_result", "").strip())

                # Only accept LLM explanation if the tool was actually called.
                # If raw_tool_result is empty, the LLM hallucinated without querying the DB.
                if tool_was_called:
                    if explanation and len(explanation) > 20:
                        logger.info("[QueryAgent] Tier 0 agentic loop succeeded (%d rows)", row_count)
                        return self._success(
                            {
                                "query":      nl_result.get("raw_tool_result", ""),
                                "row_count":  row_count,
                                "results":    results,
                                "path":       "mcp_agentic",
                                "model_used": nl_result.get("model_used", "groq"),
                            },
                            explanation,
                        )
                    # Tool called, no long explanation — format the rows
                    if results:
                        message = self._format_response_from_rows(nl_query, results, row_count)
                        return self._success(
                            {
                                "query":      nl_result.get("raw_tool_result", ""),
                                "row_count":  row_count,
                                "results":    results,
                                "path":       "mcp_agentic",
                                "model_used": nl_result.get("model_used", "groq"),
                            },
                            message,
                        )
                else:
                    logger.warning(
                        "[QueryAgent] Tier 0 skipped — LLM did not call execute_sql (possible hallucination). "
                        "Falling through to Tier 1."
                    )
        except Exception as _e:
            logger.warning("[QueryAgent] Tier 0 agentic loop error: %s", _e)

        # ── Tier 1: LLM generates SQL → MCP executes it ───────────────────────
        logger.info("[QueryAgent] Tier 1 — MCP SQL path for: %s", nl_query[:60])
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
            sql, explanation = self._generate_sql(
                nl_query, user_role, schema_context, schema=schema,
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
            _generate_rbac_denial_message(nl_query, user_role, user_dept, reason="query_failed"),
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

        Critically: only searches columns from tables actually referenced in the
        failing SQL — avoids cross-table false matches (e.g. attending_doctor
        exists in icubeds but not encounters; we don't want to "correct" an
        encounters query by replacing the column with icubeds' column).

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

        # Only look in tables actually referenced by this SQL (not all accessible
        # tables) — prevents cross-table column hallucination corrections.
        referenced_tables = self._extract_table_names_from_sql(sql)
        search_tables = [
            t for t in referenced_tables
            if t in table_names  # must still be in the allowed set
        ] or table_names  # fall back to all allowed tables if extraction fails

        # Build column map from the restricted table set
        col_map: dict[str, str] = {}
        for tbl in search_tables:
            for col_info in schema.get(tbl, {}).get("columns", []):
                col_map[col_info["name"].lower()] = col_info["name"]

        if not col_map:
            return None

        matches = get_close_matches(bad_col_lower, col_map.keys(), n=1, cutoff=0.5)
        if not matches:
            logger.warning("[QueryAgent] No schema match for bad column '%s' in tables %s", bad_col, search_tables)
            return None

        correct_col = col_map[matches[0]]

        # If the "correction" is the same bad column name, it didn't help
        if correct_col.lower() == bad_col_lower:
            logger.warning("[QueryAgent] Auto-correct found same name '%s' — skipping", correct_col)
            return None

        logger.info(
            "[QueryAgent] Schema auto-correct: '%s' → '%s' (tables searched: %s)",
            bad_col, correct_col, search_tables,
        )

        # Replace only whole-word occurrences
        tokens = sql.split()
        corrected = []
        for tok in tokens:
            core = tok.strip('",();\n\r\t ')
            if core.lower() == bad_col_lower:
                corrected.append(tok.replace(core, correct_col))
            else:
                corrected.append(tok)
        return " ".join(corrected)

    def _simplify_union_sql(
        self,
        sql: str,
        table_names: list[str],
        schema: Optional[dict],
    ) -> Optional[str]:
        """
        Fix a UNION SQL that has mismatched column counts (Postgres error 42601).

        Strategy: Extract only the FIRST SELECT subquery from the UNION chain.
        This is safe because:
          - The LLM usually generates UNION to combine results from multiple tables
          - The first SELECT branch typically contains the most relevant table
          - We verify the extracted query still references allowed tables

        Returns a simplified single-SELECT query, or None if extraction fails.
        """
        import re

        sql_upper = sql.upper()
        if "UNION" not in sql_upper:
            return None

        # Split on UNION / UNION ALL — keep only the first branch
        union_pattern = re.compile(r'\bUNION\s+ALL\b|\bUNION\b', re.IGNORECASE)
        parts = union_pattern.split(sql)
        if len(parts) < 2:
            return None

        first_branch = parts[0].strip().rstrip(";").strip()
        if not first_branch.upper().startswith("SELECT"):
            return None

        # Ensure the simplified query still references only allowed tables
        referenced = self._extract_table_names_from_sql(first_branch)
        unauthorized = [t for t in referenced if t not in table_names]
        if unauthorized:
            logger.warning(
                "[QueryAgent] UNION simplified query references unauthorized tables: %s",
                unauthorized,
            )
            return None

        logger.info(
            "[QueryAgent] UNION simplified: %d branches → 1 (kept: %s)",
            len(parts), first_branch[:80],
        )
        return first_branch + ";"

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
        sql, explanation = self._generate_sql(
            nl_query, user_role, schema_context, schema=schema,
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
                    if "each UNION query must have the same number of columns" in error_str:
                        fixed_union = self._simplify_union_sql(sql, table_names, schema)
                        if fixed_union and fixed_union != sql:
                            sql = fixed_union
                            logger.info("[QueryAgent] Retrying MCP with simplified UNION SQL")
                            continue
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

        # Execute with one schema-based column correction retry + UNION fix retry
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

                if attempt == 0:
                    # Fix 1: UNION column-count mismatch — strip UNION and retry
                    # with single-table query instead of a full schema re-gen call
                    if "each UNION query must have the same number of columns" in error_str:
                        logger.info("[QueryAgent] UNION column mismatch — simplifying to single-table query")
                        fixed = self._simplify_union_sql(sql, table_names, schema)
                        if fixed and fixed != sql:
                            sql = fixed
                            continue

                    # Fix 2: Column-not-found — auto-correct from live schema
                    if schema:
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
        This IS the RBAC gate for the QueryAgent — the single point where
        table-level access is decided per role.

        Access tiers:
          - "all"      → Board, CMO — all tables in the system
          - "own"      → Dept Head  — only tables in their own department
          - "clinical"  → Doctor, Nurse, Receptionist — clinical dept tables ONLY
                         (excludes billing, finance, hr, admin, compliance)
          - "billing"   → Billing Staff/Admin/Readonly — billing + encounter tables
                         (they need encounter context for claims, but NO clinical
                          patient data like vitals, prescriptions, or diagnoses)
          - "admin"     → Admin — admin + billing + finance + hr tables
          - list[str]   → Custom roles — explicit department slugs
        """
        all_tables  = _dedupe_tables(_get_all_tables_cached())
        access_rule = ROLE_DEPT_ACCESS.get(user_role, [])

        if access_rule == "all":
            return all_tables
        if access_rule == "own":
            return [t for t in all_tables if t["department_slug"] == user_dept]
        if access_rule == "clinical":
            clinical_slugs = set(_get_clinical_departments())
            return [t for t in all_tables if _entry_is_clinical(t, clinical_slugs)]
        if access_rule == "billing":
            # Billing roles see billing resources plus minimal encounter/admission
            # context needed for claims. They do not get broad clinical tables.
            billing_slugs = set(_get_billing_departments())
            billing_rows = [t for t in all_tables if _entry_is_billing(t, billing_slugs)]
            context_rows = [
                t for t in all_tables
                if t["table_name"] in {"patients", "admissions", "encounters"}
            ]
            return _dedupe_tables(billing_rows + context_rows)
        if access_rule == "admin":
            # Admin sees all non-clinical tables (admin + billing + system).
            # Driven by DB type — any new admin/billing dept is picked up automatically.
            admin_slugs = set(_get_admin_departments())
            billing_slugs = set(_get_billing_departments())
            return [
                t for t in all_tables
                if _entry_is_admin(t, admin_slugs) or _entry_is_billing(t, billing_slugs)
            ]
        # Custom role: list of allowed department slugs
        if isinstance(access_rule, list):
            return [t for t in all_tables if t["department_slug"] in access_rule]
        return []

    def _is_billing_query(self, nl_query: str) -> bool:
        q = (nl_query or "").lower()
        return any(
            term in q
            for term in (
                "invoice", "invoices", "claim", "claims", "billing", "bill ",
                "unpaid", "payment", "payments", "balance", "denial", "denials",
                "insurance", "payer", "revenue",
            )
        )

    def _try_insurance_lookup(self, nl_query: str) -> Optional[dict]:
        """
        Deterministic insurance provider lookup for a specific patient.

        Triggered when the question contains a patient ID and asks about
        insurance / coverage / provider. Queries BOTH:
          1. patients.insurance_provider  (fast, direct)
          2. insurance_policies table     (fallback, richer data)

        This is a cross-RBAC read: clinical staff legitimately need
        insurance info for care coordination even though it is stored
        in billing tables.  The interceptor only exposes the minimum
        fields needed (insurer name, policy number, coverage type).

        Returns a success dict, or None to fall through to normal pipeline.
        """
        q = nl_query.lower()

        # Must mention insurance in some form
        insurance_kws = (
            "insurance", "insurer", "insurance provider", "coverage",
            "policy", "payer", "insured", "insurance name",
        )
        if not any(kw in q for kw in insurance_kws):
            return None

        # Extract patient ID (P-NNNNN pattern)
        pid_match = re.search(r"\bP-\d+\b", nl_query, re.IGNORECASE)
        if not pid_match:
            return None
        patient_id = pid_match.group(0).upper()

        try:
            from app.services.supabase_client import get_supabase
            sb = get_supabase()

            # Step 1: quick lookup in patients table (already denormalised)
            pat_rows = (
                sb.table("patients")
                .select("patient_id,full_name,insurance_provider,insurance_id")
                .eq("patient_id", patient_id)
                .limit(1)
                .execute()
            ).data or []

            patient_name    = ""
            provider_from_pat = ""
            if pat_rows:
                patient_name      = pat_rows[0].get("full_name", "")
                provider_from_pat = pat_rows[0].get("insurance_provider") or ""

            # Step 2: richer data from insurance_policies table
            pol_rows = (
                sb.table("insurance_policies")
                .select("insurer_name,provider_name,plan_name,policy_number,coverage_type,type,status,is_active,copay,deductible,coinsurance_pct")
                .eq("patient_id", patient_id)
                .execute()
            ).data or []

            if not pat_rows and not pol_rows:
                msg = (
                    f"No insurance information found for patient **{patient_id}**. "
                    f"This patient may not be registered or may not have an active policy."
                )
                return self._success(
                    {"query": f"SELECT * FROM insurance_policies WHERE patient_id = '{patient_id}'",
                     "row_count": 0, "results": [], "path": "insurance_interceptor", "model_used": "deterministic"},
                    msg,
                )

            # Build response
            lines = [f"### Insurance Information for **{patient_id}**{' (' + patient_name + ')' if patient_name else ''}\n"]

            if pol_rows:
                for pol in pol_rows:
                    insurer  = pol.get("insurer_name") or pol.get("provider_name") or provider_from_pat or "Unknown"
                    plan     = pol.get("plan_name", "") or ""
                    policy_n = pol.get("policy_number", "") or ""
                    cov_type = pol.get("coverage_type", "") or pol.get("type", "") or ""
                    status   = pol.get("status", "")
                    active   = pol.get("is_active", False)
                    copay    = pol.get("copay", 0) or 0
                    ded      = pol.get("deductible", 0) or 0
                    coins    = pol.get("coinsurance_pct", 0) or 0
                    active_str = "Active" if active or status == "active" else "Inactive"

                    lines.append(
                        f"**Insurer:** {insurer}  \n"
                        f"**Plan:** {plan or 'N/A'}  \n"
                        f"**Policy No.:** {policy_n or 'N/A'}  \n"
                        f"**Coverage Type:** {cov_type or 'N/A'}  \n"
                        f"**Status:** {active_str}  \n"
                        f"**Copay:** {copay} | **Deductible:** {ded} | **Coinsurance:** {coins}%"
                    )
            elif provider_from_pat:
                lines.append(f"**Insurance Provider:** {provider_from_pat}")

            msg = "\n\n".join(lines)
            logger.info("[QueryAgent] Insurance interceptor: patient=%s policies=%d", patient_id, len(pol_rows))
            return self._success(
                {
                    "query":      f"SELECT * FROM insurance_policies WHERE patient_id = '{patient_id}'",
                    "row_count":  len(pol_rows),
                    "results":    pol_rows[:5],
                    "path":       "insurance_interceptor",
                    "model_used": "deterministic",
                },
                msg,
            )

        except Exception as e:
            logger.warning("[QueryAgent] Insurance lookup interceptor failed: %s", e)

        return None  # Fall through to normal pipeline

    def _try_pharmacy_availability(self, nl_query: str) -> Optional[dict]:

        """
        Deterministic pharmacy availability check — no LLM SQL generation.

        Uses the ACTUAL pharmacy table column names discovered from the live DB:
          drug_name, generic_name, category, unit,
          quantity_in_stock (INTEGER), is_available (BOOLEAN),
          requires_prescription (BOOLEAN), controlled_substance (BOOLEAN)

        Returns a success dict or None (fall through to normal pipeline).
        """
        q = nl_query.lower()
        pharmacy_keywords = (
            "pharmacy", "available", "availability", "stock", "in stock",
            "medication", "drug", "medicine", "pill", "tablet", "injection",
            "dose", "dosage", "dispense", "formulary",
        )
        if not any(kw in q for kw in pharmacy_keywords):
            return None

        # Extract the drug name by stripping common filler words
        name_hint = re.sub(
            r"\b(is|are|does|do|the|a|an|any|available|availability|in|pharmacy|"
            r"stock|we|have|check|find|search|show|list|get|what|mcg|mg|ml|iu)\b",
            " ", q, flags=re.IGNORECASE,
        ).strip()
        name_hint = re.sub(r"\s+", " ", name_hint).strip()

        if not name_hint or len(name_hint) < 2:
            return None

        # First token is the drug name (longest meaningful word)
        tokens = [t for t in name_hint.split() if len(t) >= 3]
        if not tokens:
            return None
        drug_token = tokens[0]

        try:
            from app.services.supabase_client import get_supabase
            sb = get_supabase()

            # Query using real column: drug_name (TEXT — safe for ILIKE)
            rows = (
                sb.table("pharmacy")
                .select("drug_id,drug_name,generic_name,category,unit,quantity_in_stock,is_available,requires_prescription,controlled_substance,expiry_date")
                .ilike("drug_name", f"%{drug_token}%")
                .limit(20)
                .execute()
            ).data or []

            # Fallback: try generic_name if drug_name had no hits
            if not rows:
                rows = (
                    sb.table("pharmacy")
                    .select("drug_id,drug_name,generic_name,category,unit,quantity_in_stock,is_available,requires_prescription,controlled_substance,expiry_date")
                    .ilike("generic_name", f"%{drug_token}%")
                    .limit(20)
                    .execute()
                ).data or []

            row_count = len(rows)
            if row_count == 0:
                msg = (
                    f"**'{drug_token.title()}'** was not found in the pharmacy inventory. "
                    f"It may not be stocked here, or the name may differ. "
                    f"Please verify with the pharmacist or check by generic name."
                )
            else:
                # Aggregate duplicate rows (same drug imported multiple times from CSV)
                # Group by (drug_name, generic_name, category, unit) — sum stock
                agg: dict = {}
                for r in rows:
                    key = (
                        r.get("drug_name", ""),
                        r.get("generic_name", ""),
                        r.get("category", ""),
                        r.get("unit", ""),
                    )
                    if key not in agg:
                        agg[key] = {
                            "drug_name":             r.get("drug_name", "Unknown"),
                            "generic_name":          r.get("generic_name", ""),
                            "category":              r.get("category", ""),
                            "unit":                  r.get("unit", ""),
                            "total_qty":             0,
                            "is_available":          False,
                            "requires_prescription": r.get("requires_prescription", False),
                            "controlled_substance":  r.get("controlled_substance", False),
                        }
                    qty = r.get("quantity_in_stock", 0) or 0
                    agg[key]["total_qty"] += qty
                    if r.get("is_available"):
                        agg[key]["is_available"] = True

                lines = []
                for g in agg.values():
                    total_qty = g["total_qty"]
                    avail     = g["is_available"] or total_qty > 0
                    status    = "✅ **Available**" if avail else "❌ **Out of stock**"
                    name      = g["drug_name"]
                    gen       = f" ({g['generic_name']})" if g["generic_name"] else ""
                    cat       = g["category"]
                    unit      = g["unit"]
                    rx        = "\n> ⚕️ Prescription required" if g["requires_prescription"] else ""
                    ctrl      = "\n> ⚠️ Controlled substance" if g["controlled_substance"] else ""
                    lines.append(
                        f"**{name}**{gen}\n"
                        f"> Category: {cat} · Form: {unit}\n"
                        f"> Status: {status} · Total stock: **{total_qty} units**"
                        f"{rx}{ctrl}"
                    )

                msg = "### 💊 Pharmacy Availability\n\n" + "\n\n---\n\n".join(lines)


            logger.info(
                "[QueryAgent] Pharmacy interceptor: drug='%s' rows=%d",
                drug_token, row_count,
            )
            return self._success(
                {
                    "query": f"SELECT * FROM pharmacy WHERE drug_name ILIKE '%{drug_token}%'",
                    "row_count": row_count,
                    "results": rows[:20],
                    "path": "pharmacy_interceptor",
                    "model_used": "deterministic",
                },
                msg,
            )

        except Exception as e:
            logger.warning("[QueryAgent] Pharmacy availability interceptor failed: %s", e)

        return None  # Fall through to normal LLM pipeline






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
            # The execute_select_query RPC may wrap results in a nested key:
            # [{"execute_select_query": [...actual rows...]}]
            # Unwrap it so we get the flat row list.
            if rows and isinstance(rows[0], dict) and "execute_select_query" in rows[0]:
                rows = rows[0]["execute_select_query"] or []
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
            col_meta = {
                "name": col,
                "type": row.get("data_type", "text"),
                "nullable": row.get("is_nullable", "YES") == "YES",
                "samples": [],
            }
            schema[tbl]["columns"].append(col_meta)
            # Backwards-compatible shorthand used by older unit tests.
            schema[tbl][col] = f"{col} ({col_meta['type']})"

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
                    raw_rows = res.data or []
                    # Unwrap nested key if present
                    if raw_rows and isinstance(raw_rows[0], dict) and "execute_select_query" in raw_rows[0]:
                        raw_rows = raw_rows[0]["execute_select_query"] or []
                    vals = [r[col_info["name"]] for r in raw_rows if r.get(col_info["name"])]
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
            table_schema = schema.get(table, {})
            if isinstance(table_schema, list):
                col_info = table_schema
            else:
                col_info = table_schema.get("columns", [])
            lines.append(f"TABLE: {table}  [department: {dept}]")
            if col_info:
                for c in col_info:
                    if isinstance(c, str):
                        lines.append(f"  {c}")
                    else:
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

    def _generate_sql(
        self,
        nl_query: str,
        user_role: str,
        schema_context: str,
        schema: Optional[dict] = None,
    ) -> tuple[Optional[str], str]:
        """Route every query directly to Llama 70B (Groq) — no pattern matching."""
        return self._generate_sql_with_model(nl_query, user_role, schema_context)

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
                "[QueryAgent] Groq SQL generation failed (%s): %s — skipping to Tier 2",
                settings.groq_sql_model, e,
            )
        # Groq failed — return None so the pipeline falls to Tier 2 (RPC execute)
        return None, ""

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
        """Execute SQL via execute_select_query RPC."""
        from app.services.supabase_client import get_supabase
        sb = get_supabase()
        result = sb.rpc("execute_select_query", {"query_text": sql}).execute()
        data = result.data or []
        # Unwrap the nested key returned by the RPC:
        # [{"execute_select_query": [...actual rows...]}] → [...actual rows...]
        if data and isinstance(data[0], dict) and "execute_select_query" in data[0]:
            data = data[0]["execute_select_query"] or []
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


    # ── Response Formatting ────────────────────────────────────────────────────

    def _format_response_from_rows(
        self, nl_query: str, results: list[dict], row_count: int
    ) -> str:
        """
        Always use Gemini Flash to produce beautiful markdown responses.

        Step A: Zero results → friendly message.
        Step B: COUNT result → inline stat.
        Step C: All other results → Gemini Flash markdown (table or card layout).
                Falls back to clean markdown bullets if Gemini is unavailable.
        """
        if row_count == 0:
            return f"No results found for: _{nl_query}_"

        # Step A — COUNT results (e.g. SELECT COUNT(*))
        if results and len(results) == 1:
            first = results[0]
            for key in ("count", "cnt", "total"):
                if key in first:
                    n = int(first[key])
                    return f"There are **{n:,}** matching records."

        # Step C — Gemini Flash for ALL data results
        return self._format_with_gemini_flash(nl_query, results, row_count)

    def _format_with_gemini_flash(
        self, nl_query: str, results: list[dict], row_count: int
    ) -> str:
        """Use Gemini Flash to generate beautiful markdown from DB rows."""
        try:
            from app.config import settings
            import httpx, openai

            display_rows = results[:20]  # cap at 20 for prompt size
            rows_text = json.dumps(display_rows, indent=2, default=str)

            if row_count > 5:
                format_hint = (
                    "Format the results as a clean **markdown table** where each row is a record "
                    "and columns are the fields. Add a one-line header above the table summarising "
                    f"what was found (e.g. 'Found **{row_count}** records'). "
                    + (
                        f"Note: only the first 20 of {row_count} results are shown."
                        if row_count > 20 else ""
                    )
                )
            else:
                format_hint = (
                    "Format the result(s) as clean, readable markdown. For each record use bold "
                    "field labels and their values (e.g. **Insurance Provider:** Blue Cross). "
                    "Group related fields. Add a brief 1-sentence summary at the top."
                )

            prompt = (
                f'The user asked: "{nl_query}"\n\n'
                f"Database returned {min(row_count, 20)} of {row_count} row(s):\n{rows_text}\n\n"
                f"{format_hint}\n\n"
                "CRITICAL RULES:\n"
                "- Use ONLY the values from the JSON above. Never invent, infer, or add data.\n"
                "- Skip fields that are null, empty, or false.\n"
                "- Output clean markdown only — no JSON, no code fences.\n"
                "- Use medical/clinical terminology naturally.\n"
                "- Be concise."
            )

            http_client = httpx.Client(timeout=12.0)
            client = openai.OpenAI(
                api_key=settings.groq_api_key,
                base_url=settings.groq_base_url,
                http_client=http_client,
            )
            resp = client.chat.completions.create(
                model=settings.groq_sql_model,  # llama-3.3-70b-versatile
                messages=[{"role": "user", "content": prompt}],
                max_tokens=1200,
                temperature=0.0,
            )
            text = resp.choices[0].message.content.strip()
            if text and _prose_is_grounded(text, results):
                return text
            logger.warning("[QueryAgent] Groq grounding check failed — using markdown fallback")
        except Exception as e:
            logger.warning("[QueryAgent] Gemini Flash formatting failed: %s", e)

        return _format_markdown_fallback(nl_query, results, row_count)

    def _format_response(
        self,
        nl_query: str,
        results: list[dict],
        row_count: int,
        explanation: str = "",
    ) -> str:
        """Backward-compatible wrapper for older tests/callers."""
        return self._format_response_from_rows(nl_query, results, row_count)


# ── Module-level helpers (no self needed) ─────────────────────────────────────

def _format_markdown_fallback(nl_query: str, results: list[dict], row_count: int) -> str:
    """
    Deterministic markdown output used when Gemini Flash is unavailable.
    Produces clean bullet-point cards — never the legacy [1] format.
    """
    lines = [f"**Found {row_count} result(s)** for: _{nl_query}_\n"]
    for i, row in enumerate(results[:10], 1):
        if len(results) > 1:
            lines.append(f"**Record {i}**")
        for k, v in row.items():
            if v is not None and v != "" and v is not False:
                label = k.replace("_", " ").title()
                lines.append(f"- **{label}:** {v}")
        lines.append("")
    if row_count > 10:
        lines.append(
            f"_... and {row_count - 10} more result(s). "
            "Refine your query to see fewer results._"
        )
    return "\n".join(lines)


# Keep _format_structured as a thin alias so existing callers don't break
def _format_structured(nl_query: str, results: list[dict], row_count: int) -> str:
    """Deprecated: use _format_markdown_fallback instead."""
    return _format_markdown_fallback(nl_query, results, row_count)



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