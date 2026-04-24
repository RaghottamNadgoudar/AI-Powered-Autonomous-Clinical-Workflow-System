"""
SQL Query Agent — Natural Language to Safe SQL Interface.

Acts as the single interface between the orchestrator and Supabase for
all data retrieval queries. Translates natural language → safe parameterized
SQL using DeepSeek-R1, then executes against Supabase.

Security model:
  - SELECT-only enforcement (keyword blocklist + prefix check)
  - RBAC table access filter per role (nurses can't query billing, etc.)
  - All queries logged to audit trail
  - No raw SQL from users ever executed directly

Routing examples:
  "Is paracetamol available?"          → pharmacy table
  "How many ICU beds are free?"        → icubeds table
  "Show critical lab results today"    → labresults table
  "What's the average ER wait time?"   → er table
  "List admitted patients in ICU"      → patients table
"""

import json
import logging
import re
from typing import Optional

from app.agents.base_agent import BaseAgent
from app.core.auth.rbac import HospitalRole

logger = logging.getLogger(__name__)

# ── RBAC Table Access Map ─────────────────────────────────────────────────────
# Defines which tables each role can query
ROLE_TABLE_ACCESS: dict[str, list[str]] = {
    HospitalRole.BOARD.value:     ["patients", "icubeds", "pharmacy", "labresults", "er", "billing", "radio", "beds"],
    HospitalRole.CMO.value:       ["patients", "icubeds", "pharmacy", "labresults", "er", "radio", "beds"],
    HospitalRole.DEPT_HEAD.value: ["patients", "icubeds", "pharmacy", "labresults", "er", "radio", "beds"],
    HospitalRole.DOCTOR.value:    ["patients", "icubeds", "pharmacy", "labresults", "er", "radio", "beds"],
    HospitalRole.NURSE.value:     ["patients", "icubeds", "pharmacy", "labresults", "beds"],
    HospitalRole.ADMIN.value:     ["icubeds", "er", "billing", "beds"],
}

# ── SQL Safety ────────────────────────────────────────────────────────────────
FORBIDDEN_SQL_KEYWORDS = [
    "INSERT", "UPDATE", "DELETE", "DROP", "TRUNCATE",
    "ALTER", "CREATE", "GRANT", "REVOKE", "EXEC",
    "EXECUTE", "CALL", "MERGE", "REPLACE", "--", ";--",
    "/*", "*/", "XP_", "SP_",
]

# ── Schema Context for LLM ────────────────────────────────────────────────────
DB_SCHEMA_CONTEXT = """
Available tables and their columns:

patients(
  patient_id TEXT, mrn TEXT, full_name TEXT, date_of_birth DATE,
  gender TEXT, blood_type TEXT, nationality TEXT, phone TEXT, email TEXT,
  address TEXT, city TEXT, emergency_contact_name TEXT, emergency_contact_phone TEXT,
  insurance_provider TEXT, insurance_id TEXT, admission_type TEXT,
  admission_date TIMESTAMP, discharge_date TIMESTAMP,
  primary_diagnosis TEXT, diagnosis_description TEXT,
  department TEXT, room_number TEXT, bed_number TEXT,
  status TEXT,  -- 'registered','admitted','icu','discharged','transferred','deceased'
  allergies TEXT, current_medications TEXT,
  height_cm NUMERIC, weight_kg NUMERIC, blood_pressure TEXT,
  heart_rate INTEGER, temperature NUMERIC, oxygen_saturation NUMERIC
)

icubeds(
  bed_id TEXT, bed_number TEXT, ward TEXT, department TEXT, bed_type TEXT,
  status TEXT,  -- 'available','occupied','maintenance','cleaning'
  patient_id TEXT, admission_datetime TIMESTAMP, discharge_datetime TIMESTAMP,
  ventilator_required BOOLEAN, ventilator_equipped BOOLEAN, monitor_equipped BOOLEAN,
  acuity_score INTEGER,  -- 1 (low) to 5 (critical)
  attending_nurse TEXT, attending_doctor TEXT
)

pharmacy(
  drug_id TEXT, drug_name TEXT, generic_name TEXT, category TEXT, unit TEXT,
  quantity_in_stock INTEGER, reorder_level INTEGER, expiry_date DATE,
  controlled_substance BOOLEAN, requires_prescription BOOLEAN,
  price_per_unit NUMERIC, supplier TEXT, last_restocked TIMESTAMP,
  is_available BOOLEAN
)

labresults(
  result_id TEXT, patient_id TEXT, test_name TEXT, test_category TEXT,
  ordered_by TEXT, ordered_at TIMESTAMP, resulted_at TIMESTAMP,
  result_value NUMERIC, unit TEXT,
  reference_range_low NUMERIC, reference_range_high NUMERIC,
  is_critical BOOLEAN,
  status TEXT,  -- 'pending','resulted','reviewed','critical_notified'
  reviewed_by TEXT
)

er(
  visit_id TEXT, patient_id TEXT, arrival_datetime TIMESTAMP,
  triage_level INTEGER,  -- 1 (critical) to 5 (non-urgent)
  triage_description TEXT, chief_complaint TEXT,
  attending_physician TEXT, nurse_assigned TEXT,
  wait_time_minutes INTEGER, disposition TEXT,
  discharge_datetime TIMESTAMP, diagnosis TEXT, diagnosis_code TEXT
)

billing(
  bill_id TEXT, patient_id TEXT, visit_date TIMESTAMP, department TEXT,
  service_description TEXT, cpt_code TEXT, amount NUMERIC,
  insurance_provider TEXT, insurance_covered NUMERIC,
  patient_responsibility NUMERIC, payment_status TEXT,
  invoice_date TIMESTAMP, due_date TIMESTAMP
)

radio(
  scan_id TEXT, patient_id TEXT, scan_type TEXT,
  ordered_by TEXT, ordered_at TIMESTAMP, performed_at TIMESTAMP,
  radiologist TEXT, body_part TEXT, findings TEXT, impression TEXT,
  is_critical BOOLEAN, dicom_reference TEXT, status TEXT
)

beds(
  id UUID, bed_number TEXT, room_number TEXT, ward TEXT,
  department TEXT, bed_type TEXT,
  status TEXT,  -- 'available','occupied','cleaning','maintenance','reserved'
  current_patient_id UUID, ventilator_equipped BOOLEAN,
  monitor_equipped BOOLEAN, last_cleaned_at TIMESTAMP
)
"""

SQL_GENERATION_SYSTEM_PROMPT = f"""You are a hospital database query specialist. 
Convert natural language questions into safe PostgreSQL SELECT queries.

{DB_SCHEMA_CONTEXT}

STRICT RULES:
1. ONLY generate SELECT queries — NEVER INSERT, UPDATE, DELETE, DROP, ALTER, CREATE
2. Always add LIMIT 50 unless the user asks for counts, averages, or aggregates
3. For drug availability: check quantity_in_stock > 0 AND expiry_date > CURRENT_DATE AND is_available = true
4. For bed availability: check status = 'available'
5. For critical patients: check status IN ('icu', 'admitted') or is_critical = true
6. Use ILIKE for case-insensitive text searches (e.g. drug_name ILIKE '%paracetamol%')
7. Return ONLY valid JSON in this exact format:
   {{"sql": "SELECT ...", "explanation": "one sentence describing what this query does"}}
8. If the question cannot be answered with a SELECT query, return:
   {{"sql": null, "explanation": "reason why query cannot be generated"}}
9. Do NOT include markdown, code fences, or any text outside the JSON
"""


def validate_sql(sql: str) -> tuple[bool, str]:
    """
    Validate that SQL is safe to execute.
    Returns (is_safe, reason).
    """
    if not sql or not sql.strip():
        return False, "Empty SQL"

    upper = sql.upper().strip()

    if not upper.startswith("SELECT"):
        return False, "Only SELECT queries are allowed"

    for keyword in FORBIDDEN_SQL_KEYWORDS:
        if keyword in upper:
            return False, f"Forbidden keyword detected: {keyword}"

    # Prevent multiple statements
    if ";" in sql.rstrip(";"):
        return False, "Multiple SQL statements not allowed"

    return True, "OK"


class QueryAgent(BaseAgent):
    """
    SQL Query Agent — translates natural language to safe SQL and executes it.

    This agent is the authoritative interface for all read queries against
    the hospital database. It enforces RBAC at the table level and ensures
    only SELECT queries are ever executed.
    """

    def __init__(self):
        super().__init__(department="query", name="SQL Query Agent")

    def handle(self, task: dict) -> dict:
        action = task.get("action", "")
        user_role = task.get("user_role", "")
        user_dept = task.get("user_department", "")
        user_id = task.get("user_id", "unknown")
        context = task.get("context", {})

        # Get the natural language query
        nl_query = action or context.get("query", "")
        if not nl_query:
            return self._error("No query provided.")

        # Get allowed tables for this role
        allowed_tables = ROLE_TABLE_ACCESS.get(user_role, [])
        if not allowed_tables:
            return self._error(
                f"Role '{user_role}' does not have database query access.",
                {"your_role": user_role},
            )

        return self._execute_nl_query(nl_query, user_role, user_dept, user_id, allowed_tables)

    def _execute_nl_query(
        self,
        nl_query: str,
        user_role: str,
        user_dept: str,
        user_id: str,
        allowed_tables: list[str],
    ) -> dict:
        """
        Full pipeline: NL → SQL generation → validation → execution → formatting.
        """
        # Step 1: Generate SQL via DeepSeek-R1
        sql, explanation = self._generate_sql(nl_query, user_role, allowed_tables)

        if not sql:
            return self._success(
                {"query": nl_query, "explanation": explanation},
                explanation or "I couldn't generate a query for that question.",
            )

        # Step 2: Validate SQL safety
        is_safe, reason = validate_sql(sql)
        if not is_safe:
            logger.warning(f"Unsafe SQL blocked for user {user_id}: {reason} | SQL: {sql[:200]}")
            return self._error(
                f"Query blocked for safety: {reason}",
                {"query": nl_query, "blocked_reason": reason},
            )

        # Step 3: Check table access (RBAC)
        tables_in_query = self._extract_tables(sql)
        unauthorized = [t for t in tables_in_query if t not in allowed_tables]
        if unauthorized:
            return self._error(
                f"Access denied: your role cannot query table(s): {', '.join(unauthorized)}",
                {"unauthorized_tables": unauthorized, "your_role": user_role},
            )

        # Step 4: Execute query
        try:
            results, row_count = self._execute_query(sql)
        except Exception as e:
            logger.error(f"Query execution failed: {e} | SQL: {sql[:200]}")
            return self._error(f"Query execution failed: {str(e)}")

        # Step 5: Format response
        response_text = self._format_response(nl_query, results, row_count, explanation)

        return self._success(
            {
                "query": nl_query,
                "sql_executed": sql,
                "explanation": explanation,
                "row_count": row_count,
                "results": results[:20],  # Cap results in response payload
            },
            response_text,
        )

    def _generate_sql(self, nl_query: str, user_role: str, allowed_tables: list[str]) -> tuple[Optional[str], str]:
        """Use DeepSeek-R1 to generate SQL from natural language."""
        try:
            from app.config import settings
            import openai

            client = openai.OpenAI(
                api_key=settings.high_reasoning_api_key,
                base_url=settings.openrouter_base_url,
            )

            # Add role context to the query
            role_context = (
                f"User role: {user_role}. "
                f"Accessible tables: {', '.join(allowed_tables)}. "
                f"Query: {nl_query}"
            )

            response = client.chat.completions.create(
                model=settings.high_reasoning_model,
                messages=[
                    {"role": "system", "content": SQL_GENERATION_SYSTEM_PROMPT},
                    {"role": "user", "content": role_context},
                ],
                max_tokens=512,
                temperature=0.1,
            )

            raw = response.choices[0].message.content.strip()

            # Strip DeepSeek reasoning tags
            raw = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL).strip()

            # Strip markdown code fences
            if "```json" in raw:
                raw = raw.split("```json")[1].split("```")[0].strip()
            elif "```" in raw:
                raw = raw.split("```")[1].split("```")[0].strip()

            # Extract JSON
            json_match = re.search(r"\{.*\}", raw, re.DOTALL)
            if json_match:
                parsed = json.loads(json_match.group())
                sql = parsed.get("sql")
                explanation = parsed.get("explanation", "")
                return sql, explanation

        except Exception as e:
            logger.warning(f"SQL generation failed, using fallback: {e}")

        # Fallback: rule-based SQL for common patterns
        return self._fallback_sql(nl_query, allowed_tables)

    def _fallback_sql(self, nl_query: str, allowed_tables: list[str]) -> tuple[Optional[str], str]:
        """Rule-based SQL fallback for common query patterns."""
        q = nl_query.lower()

        # Drug availability
        if any(w in q for w in ["available", "stock", "pharmacy", "drug", "medicine", "medication"]):
            if "pharmacy" in allowed_tables:
                # Try to extract drug name
                drug_match = re.search(r"(?:is|check|find)\s+(\w+(?:\s+\w+)?)\s+(?:available|in stock)", q)
                if drug_match:
                    drug_name = drug_match.group(1)
                    return (
                        f"SELECT drug_name, generic_name, quantity_in_stock, unit, expiry_date, is_available "
                        f"FROM pharmacy WHERE drug_name ILIKE '%{drug_name}%' "
                        f"AND quantity_in_stock > 0 AND expiry_date > CURRENT_DATE LIMIT 10",
                        f"Checking availability of {drug_name} in pharmacy",
                    )
                return (
                    "SELECT drug_name, generic_name, quantity_in_stock, unit, expiry_date "
                    "FROM pharmacy WHERE quantity_in_stock > 0 AND expiry_date > CURRENT_DATE "
                    "ORDER BY drug_name LIMIT 50",
                    "Listing all available drugs in pharmacy",
                )

        # Bed availability
        if any(w in q for w in ["bed", "beds", "available bed", "free bed"]):
            if "icubeds" in allowed_tables:
                return (
                    "SELECT bed_number, ward, status, ventilator_equipped, acuity_score "
                    "FROM icubeds WHERE status = 'available' ORDER BY ward LIMIT 50",
                    "Listing available ICU beds",
                )

        # Critical patients
        if any(w in q for w in ["critical", "critical patient"]):
            if "patients" in allowed_tables:
                return (
                    "SELECT full_name, mrn, department, primary_diagnosis, status, blood_pressure, oxygen_saturation "
                    "FROM patients WHERE status = 'icu' OR oxygen_saturation < 92 ORDER BY oxygen_saturation LIMIT 50",
                    "Listing critical patients",
                )

        # Lab results
        if any(w in q for w in ["lab", "result", "test"]):
            if "labresults" in allowed_tables:
                return (
                    "SELECT test_name, result_value, unit, reference_range_low, reference_range_high, is_critical, status "
                    "FROM labresults WHERE is_critical = true ORDER BY resulted_at DESC LIMIT 50",
                    "Listing critical lab results",
                )

        # ER wait time
        if any(w in q for w in ["wait", "er", "emergency"]):
            if "er" in allowed_tables:
                return (
                    "SELECT AVG(wait_time_minutes) as avg_wait, MAX(wait_time_minutes) as max_wait, "
                    "COUNT(*) as total_visits FROM er WHERE arrival_datetime > NOW() - INTERVAL '24 hours'",
                    "Average ER wait time in the last 24 hours",
                )

        return None, "I couldn't understand that query. Please try rephrasing."

    def _extract_tables(self, sql: str) -> list[str]:
        """Extract table names referenced in a SQL query."""
        known_tables = ["patients", "icubeds", "pharmacy", "labresults", "er", "billing", "radio", "beds"]
        sql_upper = sql.upper()
        found = []
        for table in known_tables:
            if table.upper() in sql_upper:
                found.append(table)
        return found

    def _execute_query(self, sql: str) -> tuple[list[dict], int]:
        """Execute a validated SELECT query against Supabase."""
        from app.services.supabase_client import get_supabase
        sb = get_supabase()

        # Use Supabase's rpc for raw SQL execution
        # Falls back to table-based queries for simple cases
        try:
            result = sb.rpc("execute_select_query", {"query_text": sql}).execute()
            data = result.data or []
            return data, len(data)
        except Exception:
            # Fallback: parse simple SELECT * FROM table WHERE ... queries
            return self._execute_simple_query(sql, sb)

    def _execute_simple_query(self, sql: str, sb) -> tuple[list[dict], int]:
        """
        Execute simple table queries directly via Supabase client.
        Handles: SELECT ... FROM <table> WHERE ... LIMIT ...
        """
        sql_clean = sql.strip().rstrip(";")

        # Extract table name
        from_match = re.search(r"\bFROM\s+(\w+)", sql_clean, re.IGNORECASE)
        if not from_match:
            raise ValueError("Could not extract table name from query")

        table = from_match.group(1).lower()
        known_tables = ["patients", "icubeds", "pharmacy", "labresults", "er", "billing", "radio", "beds"]
        if table not in known_tables:
            raise ValueError(f"Unknown table: {table}")

        # Extract LIMIT
        limit = 50
        limit_match = re.search(r"\bLIMIT\s+(\d+)", sql_clean, re.IGNORECASE)
        if limit_match:
            limit = min(int(limit_match.group(1)), 100)

        # Extract SELECT columns
        select_match = re.search(r"SELECT\s+(.*?)\s+FROM", sql_clean, re.IGNORECASE | re.DOTALL)
        columns = "*"
        if select_match:
            cols = select_match.group(1).strip()
            if cols != "*" and "(" not in cols:  # Skip aggregates for simple path
                columns = cols

        # Build query
        query = sb.table(table).select(columns)

        # Extract simple WHERE conditions (basic equality only for safety)
        where_match = re.search(r"\bWHERE\s+(.*?)(?:\bORDER\b|\bLIMIT\b|$)", sql_clean, re.IGNORECASE | re.DOTALL)
        if where_match:
            where_clause = where_match.group(1).strip()
            # Handle status = 'available' type conditions
            eq_matches = re.findall(r"(\w+)\s*=\s*'([^']+)'", where_clause)
            for col, val in eq_matches:
                if col.lower() not in ["and", "or", "not"]:
                    query = query.eq(col, val)
            # Handle boolean conditions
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

        # Show first 5 results in a readable format
        for i, row in enumerate(results[:5], 1):
            row_lines = []
            for k, v in row.items():
                if v is not None and v != "" and v is not False:
                    row_lines.append(f"  {k}: {v}")
            lines.append(f"[{i}]\n" + "\n".join(row_lines))

        if row_count > 5:
            lines.append(f"\n... and {row_count - 5} more results.")

        return "\n".join(lines)


# Singleton
query_agent = QueryAgent()
