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

# Dynamic department classification - loaded from database
def _get_clinical_departments() -> list[str]:
    """Get list of clinical department slugs from database."""
    try:
        from app.services.supabase_client import get_supabase
        sb = get_supabase()
        result = sb.table("departments").select("slug").eq("is_active", True).execute()
        # Filter for clinical departments (exclude admin, finance, hr)
        admin_keywords = ["admin", "finance", "billing", "hr", "compliance"]
        clinical_depts = [
            d["slug"] for d in (result.data or [])
            if not any(kw in d["slug"].lower() for kw in admin_keywords)
        ]
        return clinical_depts
    except Exception:
        # Fallback to common clinical departments
        return ["icu", "er", "surgery", "pharmacy", "radiology", "lab"]

def _get_admin_departments() -> list[str]:
    """Get list of administrative department slugs from database."""
    try:
        from app.services.supabase_client import get_supabase
        sb = get_supabase()
        result = sb.table("departments").select("slug").eq("is_active", True).execute()
        # Filter for admin departments
        admin_keywords = ["admin", "finance", "billing", "hr", "compliance"]
        admin_depts = [
            d["slug"] for d in (result.data or [])
            if any(kw in d["slug"].lower() for kw in admin_keywords)
        ]
        return admin_depts
    except Exception:
        # Fallback to common admin departments
        return ["billing", "finance", "admin", "hr", "compliance"]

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

    # ── Fast 2-tier pipeline: Gemini Flash SQL → DeepSeek-R1 SQL → Supabase ───

    def _execute_fast_pipeline(
        self,
        nl_query: str,
        user_role: str,
        user_dept: str,
        user_id: str,
    ) -> dict:
        """
        Primary pipeline — no subprocess, no MCP server startup delay:

          Tier 1 — Gemini Flash generates SQL → execute via Supabase SDK
                    (~3-5 seconds total)
          Tier 2 — DeepSeek-R1 generates SQL → execute via Supabase SDK
                    (used when Gemini Flash fails)

        After getting rows, one final Gemini Flash call converts the raw rows
        into a human-friendly natural language answer.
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

        # ── Tier 1: Gemini Flash SQL generation ──────────────────────────────
        logger.info("[QueryAgent] Tier 1 — Gemini Flash SQL for: %s", nl_query[:60])
        sql, explanation = self._generate_sql_with_model(
            nl_query, user_role, schema_context,
            api_key=settings.low_reasoning_api_key,
            model=settings.low_reasoning_model,
        )

        if sql:
            result = self._try_execute_and_format(
                nl_query, sql, explanation, table_names, user_id,
                path="gemini_flash",
            )
            if result is not None:
                return result
            logger.warning("[QueryAgent] Gemini Flash SQL executed but failed — escalating")
        else:
            logger.warning("[QueryAgent] Gemini Flash SQL generation failed — escalating")

        # ── Tier 2: DeepSeek-R1 SQL generation ───────────────────────────────
        logger.info("[QueryAgent] Tier 2 — DeepSeek-R1 SQL for: %s", nl_query[:60])
        sql, explanation = self._generate_sql_with_model(
            nl_query, user_role, schema_context,
            api_key=settings.high_reasoning_api_key,
            model=settings.high_reasoning_model,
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
        is_safe, reason = validate_sql(sql)
        if not is_safe:
            logger.warning("Unsafe SQL blocked for %s: %s", user_id, reason)
            return None

        referenced   = self._extract_table_names_from_sql(sql)
        unauthorized = [t for t in referenced if t not in table_names]
        if unauthorized:
            logger.warning("Unauthorized tables in SQL: %s", unauthorized)
            return None

        try:
            results, row_count = self._execute_query(sql)
        except Exception as e:
            logger.warning("SQL execution failed (%s): %s", path, e)
            return None

        # Format results into human-friendly prose
        prose = self._format_response_humanly(nl_query, results, row_count, explanation)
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

    def _format_response_humanly(
        self,
        nl_query: str,
        results: list[dict],
        row_count: int,
        explanation: str,
    ) -> str:
        """Use Gemini Flash to convert raw DB rows into natural language prose."""
        if row_count == 0:
            return f"No results found for: {nl_query}"

        # For single-row lookup queries, ask LLM for prose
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
                    "Write a concise, friendly, natural language answer in 1-3 sentences. "
                    "Include all key facts from the data. Do NOT use JSON or bullet points."
                )
                resp = client.chat.completions.create(
                    model=settings.low_reasoning_model,
                    messages=[{"role": "user", "content": prompt}],
                    max_tokens=256,
                    temperature=0.3,
                )
                prose = resp.choices[0].message.content.strip()
                if prose:
                    return prose
            except Exception as e:
                logger.warning("Prose formatting failed: %s", e)

        # Fallback: structured text
        return self._format_response(nl_query, results, row_count, explanation)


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
                clinical_depts = _get_clinical_departments()
                return [t for t in all_tables
                        if any(kw in t["department_slug"].lower() for kw in clinical_depts)]
            if access_rule == "admin":
                clinical_depts = _get_clinical_departments()
                admin_depts = _get_admin_departments()
                return [t for t in all_tables
                        if any(kw in t["department_slug"].lower() for kw in admin_depts)
                        or not any(kw in t["department_slug"].lower() for kw in clinical_depts)]
            return []
        except Exception as e:
            logger.warning("Could not discover accessible tables: %s", e)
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

        query = sb2.table(table).select(columns)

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

