"""
Improved SQL Query Agent with Iterative Prompting and Validation.

Fixes SQL generation issues with:
1. Two-stage SQL generation (generate + validate)
2. Schema-aware prompting with examples
3. Query validation and correction
4. Self-healing SQL generation
"""

import json
import logging
import re
from typing import Optional, Tuple, List, Dict

from app.agents.base_agent import BaseAgent
from app.core.auth.rbac import HospitalRole
from app.agents.query_agent import (
    validate_sql, 
    ROLE_DEPT_ACCESS, 
    CLINICAL_DEPT_KEYWORDS,
    ADMIN_DEPT_KEYWORDS
)

logger = logging.getLogger(__name__)


# ── Improved SQL Generation Prompt with Examples ──────────────────────────────
SQL_GENERATION_PROMPT_V2 = """You are an expert PostgreSQL query generator for a hospital database.

CRITICAL RULES:
1. Generate ONLY SELECT queries (no INSERT, UPDATE, DELETE, DROP, ALTER, CREATE)
2. Use ONLY the tables and columns provided in the schema below
3. Always add LIMIT 50 unless doing aggregations (COUNT, SUM, AVG, etc.)
4. Use ILIKE for case-insensitive text searches
5. For availability: check columns like quantity_in_stock, status, is_available
6. For bed availability: look for status = 'available' or is_occupied = false

LIVE DATABASE SCHEMA:
{schema_context}

EXAMPLES OF CORRECT QUERIES:

Example 1: Drug availability
Question: "Is paracetamol available?"
Schema: hospital_pharmacy (drug_name text, quantity_in_stock integer, status text)
SQL: SELECT drug_name, quantity_in_stock, status FROM hospital_pharmacy WHERE drug_name ILIKE '%paracetamol%' AND status = 'available' LIMIT 50
Explanation: Check pharmacy inventory for paracetamol with available status

Example 2: Count query
Question: "How many ICU beds are free?"
Schema: icu_beds (bed_number text, status text, ward text)
SQL: SELECT COUNT(*) as free_beds FROM icu_beds WHERE status = 'available'
Explanation: Count beds with available status (no LIMIT needed for aggregation)

Example 3: Critical results
Question: "Show me critical lab results"
Schema: lab_results (patient_id text, test_name text, result_value text, is_critical boolean)
SQL: SELECT patient_id, test_name, result_value FROM lab_results WHERE is_critical = true ORDER BY created_at DESC LIMIT 50
Explanation: Retrieve critical lab results ordered by most recent

Example 4: Staff count
Question: "How many doctors are there?"
Schema: hospital_staff (staff_id text, full_name text, role text, department text)
SQL: SELECT COUNT(*) as doctor_count FROM hospital_staff WHERE role = 'doctor'
Explanation: Count staff members with doctor role

Example 5: Patient list
Question: "List all patients in ICU"
Schema: patients (mrn text, full_name text, current_department text, status text)
SQL: SELECT mrn, full_name, status FROM patients WHERE current_department = 'icu' LIMIT 50
Explanation: Retrieve patients currently in ICU department

Example 6: Bed status
Question: "Show ICU bed status"
Schema: icu_beds (bed_number text, status text, ward text, patient_mrn text)
SQL: SELECT bed_number, ward, status, patient_mrn FROM icu_beds ORDER BY bed_number LIMIT 50
Explanation: Show all ICU beds with their current status

COMMON MISTAKES TO AVOID:
❌ Using table names not in the schema
❌ Using column names not in the schema
❌ Forgetting LIMIT for non-aggregation queries
❌ Using = instead of ILIKE for text searches
❌ Forgetting to check status/availability columns
❌ Using wrong data types (e.g., true instead of 'true' for text columns)

Now generate SQL for this query:
User role: {user_role}
Question: {query}

Think through your SQL generation in <think> tags:
- Which table(s) should I query?
- Which columns do I need?
- What WHERE conditions are needed?
- Do I need aggregation or LIMIT?
- Are there any status/availability checks?

Then output ONLY valid JSON:
{{
  "sql": "SELECT ...",
  "explanation": "one sentence describing what this query does",
  "tables_used": ["table1", "table2"],
  "confidence": 0.95
}}
"""


# ── SQL Validation Prompt ──────────────────────────────────────────────────────
SQL_VALIDATION_PROMPT = """You are a SQL validator. Review this generated SQL query and validate it.

ORIGINAL QUESTION: {query}
GENERATED SQL: {sql}
EXPLANATION: {explanation}

AVAILABLE SCHEMA:
{schema_context}

VALIDATION CHECKS:
1. Does the SQL use only tables from the schema?
2. Does the SQL use only columns from those tables?
3. Is the SQL syntactically correct?
4. Does it answer the original question?
5. Are there any security issues?
6. Is LIMIT included (unless aggregation)?

COMMON ISSUES TO CHECK:
- Table name typos or non-existent tables
- Column name typos or non-existent columns
- Missing LIMIT clause
- Wrong data types in WHERE conditions
- Case-sensitive comparisons (should use ILIKE)
- Missing status/availability checks

Think through the validation in <think> tags, then output ONLY valid JSON:
{{
  "is_valid": true/false,
  "issues": ["issue1", "issue2"],
  "corrected_sql": "SELECT ... (if corrections needed, else null)",
  "confidence": 0.95,
  "reasoning": "explanation of validation"
}}
"""


class ImprovedQueryAgent(BaseAgent):
    """
    Improved SQL Query Agent with iterative prompting and validation.
    """

    def __init__(self):
        super().__init__(department="query", name="Improved SQL Query Agent")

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

        return self._execute_nl_query_with_validation(nl_query, user_role, user_dept, user_id)

    def _execute_nl_query_with_validation(
        self,
        nl_query: str,
        user_role: str,
        user_dept: str,
        user_id: str,
    ) -> dict:
        """
        Execute NL query with two-stage SQL generation and validation.
        """
        
        # Step 1: Discover accessible tables
        accessible_tables = self._get_accessible_tables(user_role, user_dept)
        
        if not accessible_tables:
            return self._error(
                f"No data tables are accessible for role '{user_role}' "
                f"in department '{user_dept}'. Upload CSV data first.",
                {"your_role": user_role, "your_department": user_dept},
            )
        
        table_names = [t["table_name"] for t in accessible_tables]
        
        # Step 2: Introspect schemas
        schema = self._introspect_table_schema(table_names)
        schema_context = self._build_schema_context(accessible_tables, schema)
        
        # Step 3: Generate SQL with improved prompt
        sql, explanation, confidence = self._generate_sql_v2(
            nl_query, user_role, schema_context
        )
        
        if not sql:
            return self._success(
                {"query": nl_query, "explanation": explanation, "available_tables": table_names},
                explanation or "I couldn't generate a query for that question.",
            )
        
        # Step 4: Validate and potentially correct SQL
        sql, validation_result = self._validate_and_correct_sql(
            nl_query, sql, explanation, schema_context
        )
        
        # Step 5: Safety validation
        is_safe, reason = validate_sql(sql)
        if not is_safe:
            logger.warning(f"Unsafe SQL blocked for {user_id}: {reason} | SQL: {sql[:200]}")
            return self._error(
                f"Query blocked for safety: {reason}",
                {"query": nl_query, "blocked_reason": reason},
            )
        
        # Step 6: Verify table access
        referenced = self._extract_table_names_from_sql(sql)
        unauthorized = [t for t in referenced if t not in table_names]
        if unauthorized:
            return self._error(
                f"Access denied: your role cannot query: {', '.join(unauthorized)}",
                {"unauthorized_tables": unauthorized, "your_role": user_role},
            )
        
        # Step 7: Execute query
        try:
            results, row_count = self._execute_query(sql)
        except Exception as e:
            logger.error(f"Query execution failed: {e} | SQL: {sql[:200]}")
            
            # Try to self-heal: regenerate SQL with error context
            logger.info("Attempting self-healing SQL regeneration...")
            sql_healed, explanation_healed, _ = self._generate_sql_with_error_context(
                nl_query, user_role, schema_context, sql, str(e)
            )
            
            if sql_healed and sql_healed != sql:
                try:
                    results, row_count = self._execute_query(sql_healed)
                    sql = sql_healed
                    explanation = explanation_healed
                    logger.info("Self-healing successful!")
                except Exception as e2:
                    logger.error(f"Self-healing failed: {e2}")
                    return self._error(f"Query execution failed: {str(e)}")
            else:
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
                "validation": validation_result,
                "confidence": confidence,
            },
            response_text,
        )

    def _generate_sql_v2(
        self,
        nl_query: str,
        user_role: str,
        schema_context: str,
    ) -> Tuple[Optional[str], str, float]:
        """
        Generate SQL with improved prompt and examples.
        Returns: (sql, explanation, confidence)
        """
        try:
            from app.config import settings
            import openai

            client = openai.OpenAI(
                api_key=settings.high_reasoning_api_key,
                base_url=settings.openrouter_base_url,
            )

            prompt = SQL_GENERATION_PROMPT_V2.format(
                schema_context=schema_context,
                user_role=user_role,
                query=nl_query
            )

            response = client.chat.completions.create(
                model=settings.high_reasoning_model,
                messages=[
                    {"role": "system", "content": "You are an expert SQL generator. Output only valid JSON."},
                    {"role": "user", "content": prompt},
                ],
                max_tokens=1024,
                temperature=0.1,  # Low temperature for consistent SQL
            )

            content = response.choices[0].message.content
            if not content:
                raise ValueError("LLM returned None content")
            raw = content.strip()
            
            # Extract JSON
            raw = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL)
            raw = re.sub(r'```(?:json)?\s*', '', raw)
            
            json_match = re.search(r'\{.*\}', raw, re.DOTALL)
            if json_match:
                parsed = json.loads(json_match.group())
                return (
                    parsed.get("sql"),
                    parsed.get("explanation", ""),
                    parsed.get("confidence", 0.8)
                )

        except Exception as e:
            logger.warning(f"SQL generation failed: {e}")

        return None, "Could not generate SQL. Please try rephrasing your question.", 0.0

    def _validate_and_correct_sql(
        self,
        nl_query: str,
        sql: str,
        explanation: str,
        schema_context: str,
    ) -> Tuple[str, Dict]:
        """
        Validate SQL and potentially correct it.
        Returns: (corrected_sql, validation_result)
        """
        try:
            from app.config import settings
            import openai

            client = openai.OpenAI(
                api_key=settings.high_reasoning_api_key,
                base_url=settings.openrouter_base_url,
            )

            prompt = SQL_VALIDATION_PROMPT.format(
                query=nl_query,
                sql=sql,
                explanation=explanation,
                schema_context=schema_context
            )

            response = client.chat.completions.create(
                model=settings.high_reasoning_model,
                messages=[
                    {"role": "system", "content": "You are a SQL validator. Output only valid JSON."},
                    {"role": "user", "content": prompt},
                ],
                max_tokens=1024,
                temperature=0.1,
            )

            content = response.choices[0].message.content
            if not content:
                return sql, {"is_valid": True, "issues": [], "confidence": 0.5}
            raw = content.strip()
            
            # Extract JSON
            raw = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL)
            raw = re.sub(r'```(?:json)?\s*', '', raw)
            
            json_match = re.search(r'\{.*\}', raw, re.DOTALL)
            if json_match:
                validation = json.loads(json_match.group())
                
                # If validation found issues and provided corrected SQL
                if not validation.get("is_valid") and validation.get("corrected_sql"):
                    logger.info(f"SQL corrected by validator: {validation.get('issues')}")
                    return validation["corrected_sql"], validation
                
                return sql, validation

        except Exception as e:
            logger.warning(f"SQL validation failed: {e}")

        # Return original SQL if validation fails
        return sql, {"is_valid": True, "issues": [], "confidence": 0.5}

    def _generate_sql_with_error_context(
        self,
        nl_query: str,
        user_role: str,
        schema_context: str,
        failed_sql: str,
        error_message: str,
    ) -> Tuple[Optional[str], str, float]:
        """
        Regenerate SQL with error context for self-healing.
        """
        try:
            from app.config import settings
            import openai

            client = openai.OpenAI(
                api_key=settings.high_reasoning_api_key,
                base_url=settings.openrouter_base_url,
            )

            prompt = f"""The previous SQL query failed. Generate a corrected version.

ORIGINAL QUESTION: {nl_query}
FAILED SQL: {failed_sql}
ERROR MESSAGE: {error_message}

AVAILABLE SCHEMA:
{schema_context}

Analyze the error and generate corrected SQL. Common issues:
- Table or column doesn't exist (check schema carefully)
- Wrong data type in WHERE clause
- Syntax error
- Missing quotes around text values

Output ONLY valid JSON:
{{
  "sql": "SELECT ...",
  "explanation": "what was fixed",
  "confidence": 0.9
}}
"""

            response = client.chat.completions.create(
                model=settings.high_reasoning_model,
                messages=[
                    {"role": "system", "content": "You are a SQL error fixer. Output only valid JSON."},
                    {"role": "user", "content": prompt},
                ],
                max_tokens=1024,
                temperature=0.1,
            )

            content = response.choices[0].message.content
            if not content:
                return None, "", 0.0
            raw = content.strip()
            raw = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL)
            raw = re.sub(r'```(?:json)?\s*', '', raw)
            
            json_match = re.search(r'\{.*\}', raw, re.DOTALL)
            if json_match:
                parsed = json.loads(json_match.group())
                return (
                    parsed.get("sql"),
                    parsed.get("explanation", ""),
                    parsed.get("confidence", 0.7)
                )

        except Exception as e:
            logger.warning(f"SQL self-healing failed: {e}")

        return None, "", 0.0

    # ── Reuse methods from original QueryAgent ────────────────────────────────
    
    def _get_accessible_tables(self, user_role: str, user_dept: str) -> list[dict]:
        """Reuse from original QueryAgent."""
        from app.agents.query_agent import QueryAgent
        agent = QueryAgent()
        return agent._get_accessible_tables(user_role, user_dept)
    
    def _introspect_table_schema(self, table_names: list[str]) -> dict[str, list[str]]:
        """Reuse from original QueryAgent."""
        from app.agents.query_agent import QueryAgent
        agent = QueryAgent()
        return agent._introspect_table_schema(table_names)
    
    def _build_schema_context(self, accessible_tables: list[dict], schema: dict[str, list[str]]) -> str:
        """Reuse from original QueryAgent."""
        from app.agents.query_agent import QueryAgent
        agent = QueryAgent()
        return agent._build_schema_context(accessible_tables, schema)
    
    def _extract_table_names_from_sql(self, sql: str) -> list[str]:
        """Reuse from original QueryAgent."""
        from app.agents.query_agent import QueryAgent
        agent = QueryAgent()
        return agent._extract_table_names_from_sql(sql)
    
    def _execute_query(self, sql: str) -> tuple[list[dict], int]:
        """Reuse from original QueryAgent."""
        from app.agents.query_agent import QueryAgent
        agent = QueryAgent()
        return agent._execute_query(sql)
    
    def _format_response(self, nl_query: str, results: list[dict], row_count: int, explanation: str) -> str:
        """Reuse from original QueryAgent."""
        from app.agents.query_agent import QueryAgent
        agent = QueryAgent()
        return agent._format_response(nl_query, results, row_count, explanation)


# Singleton
improved_query_agent = ImprovedQueryAgent()
