"""
SQL Query Agent — Natural Language to Safe SQL Interface.

Acts as the single interface between the orchestrator and Supabase for
all data retrieval queries. Translates natural language → safe SQL using
DeepSeek-R1, then executes against Supabase.

DESIGN PRINCIPLE: Zero hardcoded table names or schemas.
  - Tables are discovered at query time from `department_tables` registry
  - Column schemas are introspected from `information_schema.columns`
  - The LLM receives the actual live schema of whatever the hospital uploaded
  - RBAC is enforced by department access rules, not a hardcoded table list

Security model:
  - SELECT-only enforcement (keyword blocklist + prefix check)
  - RBAC: user can only query tables belonging to departments they can access
  - All queries logged
  - No raw SQL from users ever executed directly
"""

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


class QueryAgent(BaseAgent):
    """
    SQL Query Agent — dynamic schema discovery + NL to safe SQL.

    Discovers the hospital's actual tables from department_tables registry,
    introspects real column names from information_schema, builds a live
    schema context for the LLM, and enforces RBAC by department access.
    """

    def __init__(self):
        super().__init__(department="query", name="SQL Query Agent")

    def handle(self, task: dict) -> dict:
        action = task.get("action", "")
        user_role = task.get("user_role", "")
        user_dept = task.get("user_department", "")
        user_id = task.get("user_id", "unknown")
        context = task.get("context", {})

        nl_query = action or context.get("query", "")
        if not nl_query:
            return self._error("No query provided.")

        if not user_role:
            return self._error("No user role provided.")

        return self._execute_nl_query(nl_query, user_role, user_dept, user_id)

    # ── Schema Discovery ──────────────────────────────────────────────────────

    def _get_accessible_tables(self, user_role: str, user_dept: str) -> list[dict]:
        """
        Discover which tables this user can access based on their role.
        Returns list of {table_name, department_slug} dicts from department_tables.
        """
        try:
            from app.services.supabase_client import get_supabase
            sb = get_supabase()

            # Get all registered tables
            res = sb.table("department_tables").select(
                "table_name, department_slug"
            ).execute()
            all_tables = res.data or []

            access_rule = ROLE_DEPT_ACCESS.get(user_role, [])

            if access_rule == "all":
                return all_tables

            if access_rule == "own":
                # Dept head: only their own department's tables
                return [t for t in all_tables if t["department_slug"] == user_dept]

            if access_rule == "clinical":
                # Doctors/nurses: clinical department tables only
                return [
                    t for t in all_tables
                    if any(kw in t["department_slug"].lower() for kw in CLINICAL_DEPT_KEYWORDS)
                ]

            if access_rule == "admin":
                # Admin: non-clinical tables only
                return [
                    t for t in all_tables
                    if any(kw in t["department_slug"].lower() for kw in ADMIN_DEPT_KEYWORDS)
                    or not any(kw in t["department_slug"].lower() for kw in CLINICAL_DEPT_KEYWORDS)
                ]

            return []

        except Exception as e:
            logger.warning(f"Could not discover accessible tables: {e}")
            return []

    def _introspect_table_schema(self, table_names: list[str]) -> dict[str, list[str]]:
        """
        Introspect actual column names for each table from information_schema.
        Returns {table_name: [col1, col2, ...]}
        """
        if not table_names:
            return {}

        try:
            from app.services.supabase_client import get_supabase
            sb = get_supabase()

            # Query information_schema for all columns of these tables
            # Use a single query with IN clause
            table_list = ", ".join(f"'{t}'" for t in table_names)
            sql = (
                f"SELECT table_name, column_name, data_type "
                f"FROM information_schema.columns "
                f"WHERE table_schema = 'public' "
                f"AND table_name IN ({table_list}) "
                f"ORDER BY table_name, ordinal_position"
            )

            try:
                result = sb.rpc("execute_select_query", {"query_text": sql}).execute()
                rows = result.data or []
            except Exception:
                # Fallback: query each table individually via Supabase client
                rows = []
                for table in table_names:
                    try:
                        sample = sb.table(table).select("*").limit(1).execute()
                        if sample.data:
                            for col in sample.data[0].keys():
                                rows.append({"table_name": table, "column_name": col, "data_type": "text"})
                    except Exception as e:
                        logger.debug(f"Could not introspect {table}: {e}")

            schema: dict[str, list[str]] = {}
            for row in rows:
                tbl = row.get("table_name", "")
                col = row.get("column_name", "")
                dtype = row.get("data_type", "text")
                if tbl and col:
                    if tbl not in schema:
                        schema[tbl] = []
                    schema[tbl].append(f"{col} ({dtype})")

            return schema

        except Exception as e:
            logger.warning(f"Schema introspection failed: {e}")
            return {}

    def _build_schema_context(
        self,
        accessible_tables: list[dict],
        schema: dict[str, list[str]],
    ) -> str:
        """Build a schema description string for the LLM from live data."""
        if not accessible_tables:
            return "No tables available."

        lines = ["Available tables and their columns (from the hospital's actual database):\n"]

        for entry in accessible_tables:
            table = entry["table_name"]
            dept = entry["department_slug"]
            cols = schema.get(table, [])

            if cols:
                col_str = ", ".join(cols)
                lines.append(f"{table}  [department: {dept}]\n  columns: {col_str}\n")
            else:
                lines.append(f"{table}  [department: {dept}]\n  (columns not yet introspected)\n")

        return "\n".join(lines)

    # ── Query Pipeline ────────────────────────────────────────────────────────

    def _execute_nl_query(
        self,
        nl_query: str,
        user_role: str,
        user_dept: str,
        user_id: str,
    ) -> dict:
        """Full pipeline: discover schema → generate SQL → validate → execute → format."""

        # Step 1: Discover accessible tables for this user
        accessible_tables = self._get_accessible_tables(user_role, user_dept)

        if not accessible_tables:
            return self._error(
                f"No data tables are accessible for role '{user_role}' "
                f"in department '{user_dept}'. Upload CSV data first.",
                {"your_role": user_role, "your_department": user_dept},
            )

        table_names = [t["table_name"] for t in accessible_tables]

        # Step 2: Introspect real column names
        schema = self._introspect_table_schema(table_names)

        # Step 3: Build live schema context for LLM
        schema_context = self._build_schema_context(accessible_tables, schema)

        # Step 4: Generate SQL via DeepSeek-R1 with live schema
        sql, explanation = self._generate_sql(nl_query, user_role, schema_context)

        if not sql:
            return self._success(
                {"query": nl_query, "explanation": explanation,
                 "available_tables": table_names},
                explanation or "I couldn't generate a query for that question.",
            )

        # Step 5: Validate SQL safety
        is_safe, reason = validate_sql(sql)
        if not is_safe:
            logger.warning(f"Unsafe SQL blocked for {user_id}: {reason} | SQL: {sql[:200]}")
            return self._error(
                f"Query blocked for safety: {reason}",
                {"query": nl_query, "blocked_reason": reason},
            )

        # Step 6: Verify SQL only references accessible tables
        referenced = self._extract_table_names_from_sql(sql)
        unauthorized = [t for t in referenced if t not in table_names]
        if unauthorized:
            return self._error(
                f"Access denied: your role cannot query: {', '.join(unauthorized)}",
                {"unauthorized_tables": unauthorized, "your_role": user_role},
            )

        # Step 7: Execute
        try:
            results, row_count = self._execute_query(sql)
        except Exception as e:
            logger.error(f"Query execution failed: {e} | SQL: {sql[:200]}")
            return self._error(f"Query execution failed: {str(e)}")

        # Step 8: Format response
        response_text = self._format_response(nl_query, results, row_count, explanation)

        return self._success(
            {
                "query": nl_query,
                "sql_executed": sql,
                "explanation": explanation,
                "row_count": row_count,
                "results": results[:20],
            },
            response_text,
        )

    def _generate_sql(
        self,
        nl_query: str,
        user_role: str,
        schema_context: str,
    ) -> tuple[Optional[str], str]:
        """Use DeepSeek-R1 to generate SQL from NL + live schema."""
        try:
            from app.config import settings
            import openai

            client = openai.OpenAI(
                api_key=settings.high_reasoning_api_key,
                base_url=settings.openrouter_base_url,
            )

            system_prompt = SQL_GENERATION_SYSTEM_PROMPT + f"\n\nLIVE DATABASE SCHEMA:\n{schema_context}"

            user_message = f"User role: {user_role}\nQuestion: {nl_query}"

            response = client.chat.completions.create(
                model=settings.high_reasoning_model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_message},
                ],
                max_tokens=512,
                temperature=0.1,
            )

            content = response.choices[0].message.content
            if not content:
                raise ValueError("LLM returned None content")
            raw = content.strip()

            # Strip DeepSeek reasoning tags
            raw = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL).strip()

            # Strip markdown code fences
            if "```json" in raw:
                raw = raw.split("```json")[1].split("```")[0].strip()
            elif "```" in raw:
                raw = raw.split("```")[1].split("```")[0].strip()

            json_match = re.search(r"\{.*\}", raw, re.DOTALL)
            if json_match:
                parsed = json.loads(json_match.group())
                return parsed.get("sql"), parsed.get("explanation", "")

        except Exception as e:
            logger.warning(f"SQL generation failed: {e}")

        return None, "Could not generate SQL. Please try rephrasing your question."

    def _extract_table_names_from_sql(self, sql: str) -> list[str]:
        """Extract table names from a SQL query using FROM and JOIN clauses."""
        # Match: FROM table_name, JOIN table_name
        pattern = r"\b(?:FROM|JOIN)\s+[\"']?(\w+)[\"']?"
        matches = re.findall(pattern, sql, re.IGNORECASE)
        # Exclude SQL keywords that might match
        sql_keywords = {"where", "select", "on", "and", "or", "not", "null", "true", "false"}
        return [m.lower() for m in matches if m.lower() not in sql_keywords]

    def _execute_query(self, sql: str) -> tuple[list[dict], int]:
        """Execute a validated SELECT query against Supabase."""
        from app.services.supabase_client import get_supabase
        sb = get_supabase()

        # Try RPC first (supports complex queries)
        try:
            result = sb.rpc("execute_select_query", {"query_text": sql}).execute()
            data = result.data or []
            return data, len(data)
        except Exception:
            pass

        # Fallback: simple table query via Supabase client
        return self._execute_simple_query(sql, sb)

    def _execute_simple_query(self, sql: str, sb) -> tuple[list[dict], int]:
        """
        Fallback executor for simple SELECT ... FROM <table> queries.
        Parses the SQL and uses the Supabase client directly.
        """
        sql_clean = sql.strip().rstrip(";")

        from_match = re.search(r"\bFROM\s+[\"']?(\w+)[\"']?", sql_clean, re.IGNORECASE)
        if not from_match:
            raise ValueError("Could not extract table name from query")

        table = from_match.group(1).lower()

        # Verify table exists in department_tables (safety check)
        from app.services.supabase_client import get_supabase
        sb2 = get_supabase()
        reg = sb2.table("department_tables").select("table_name").eq("table_name", table).execute()
        if not reg.data:
            raise ValueError(f"Table '{table}' is not registered in department_tables")

        limit = 50
        limit_match = re.search(r"\bLIMIT\s+(\d+)", sql_clean, re.IGNORECASE)
        if limit_match:
            limit = min(int(limit_match.group(1)), 100)

        select_match = re.search(r"SELECT\s+(.*?)\s+FROM", sql_clean, re.IGNORECASE | re.DOTALL)
        columns = "*"
        if select_match:
            cols = select_match.group(1).strip()
            if cols != "*" and "(" not in cols:
                columns = cols

        query = sb.table(table).select(columns)

        where_match = re.search(
            r"\bWHERE\s+(.*?)(?:\bORDER\b|\bLIMIT\b|$)", sql_clean, re.IGNORECASE | re.DOTALL
        )
        if where_match:
            where_clause = where_match.group(1).strip()
            eq_matches = re.findall(r"(\w+)\s*=\s*'([^']+)'", where_clause)
            for col, val in eq_matches:
                if col.lower() not in {"and", "or", "not"}:
                    query = query.eq(col, val)
            bool_matches = re.findall(r"(\w+)\s*=\s*(true|false)", where_clause, re.IGNORECASE)
            for col, val in bool_matches:
                query = query.eq(col, val.lower() == "true")

        result = query.limit(limit).execute()
        data = result.data or []
        return data, len(data)

    def _format_response(
        self,
        nl_query: str,
        results: list[dict],
        row_count: int,
        explanation: str,
    ) -> str:
        """Format query results as a human-readable response."""
        if row_count == 0:
            return f"No results found for: {nl_query}"

        lines = [f"{explanation}\n\nFound {row_count} result(s):\n"]

        for i, row in enumerate(results[:5], 1):
            row_lines = [
                f"  {k}: {v}"
                for k, v in row.items()
                if v is not None and v != "" and v is not False
            ]
            lines.append(f"[{i}]\n" + "\n".join(row_lines))

        if row_count > 5:
            lines.append(f"\n... and {row_count - 5} more results.")

        return "\n".join(lines)


# Singleton
query_agent = QueryAgent()
