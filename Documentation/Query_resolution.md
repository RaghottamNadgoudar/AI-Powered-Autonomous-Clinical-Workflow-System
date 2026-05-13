# QueryAgent Redesign: Implementation Plan & Coding Agent Prompt

## Root Cause Analysis — Why the Current Agent Returns Wrong Answers

Before prescribing solutions, here is a precise diagnosis of every failure mode in the current code:

### 1. RBAC is keyword-matching, not schema-driven
`_check_access_denial_reason()` scans the user's natural language query for strings like `"salary"`, `"budget"`, `"patient"`. This is wrong in both directions:
- **False blocks**: A doctor asking "What is the total admission cost for patient P-0381?" gets blocked because the word `"cost"` appears in `finance_keywords`.
- **False permits**: A user asking "Show me payroll breakdown by ward" bypasses the check if they phrase it as "Show me compensation distribution by ward" (not in the keyword list).
- **The actual RBAC gate already exists**: `_get_accessible_tables()` correctly filters `accessible_tables` by role. Any table the user cannot see will never appear in the schema context — the LLM simply cannot generate SQL against it. The keyword layer is redundant noise that only causes false denials.

### 2. The fallback SQL executor is a handwritten SQL parser
`_execute_simple_query()` parses WHERE clauses with regex (`re.findall`, `re.search`). It handles exactly three patterns: `col = 'val'`, `col = true/false`, and `col ILIKE '%val%'`. Any SQL with `AND`/`OR`, `IS NULL`, `BETWEEN`, `IN (...)`, `JOIN`, or a sub-select silently drops the WHERE clause and returns unfiltered rows — giving wrong answers with no error.

### 3. Count query rewriting is regex-based and breaks complex SQL
`_convert_to_count_query()` uses `re.sub` to swap `SELECT ... FROM` for `SELECT COUNT(*) FROM`. On any query with a sub-select, CTE, or multiple columns aliased with `AS`, this regex fires on the wrong `SELECT`, producing invalid SQL. The model should have been told to generate `COUNT(*)` in the first place.

### 4. MCP path trusts the LLM's prose without validation
When MCP returns a result, `_try_mcp_query()` checks `if explanation and len(explanation) > 20` and returns it raw. There is zero verification that the prose matches the rows. This is the source of "wrong answers" on the primary path.

### 5. The response formatter has conditional hallucination risk
`_format_response_humanly()` sends results to a Flash Lite model with the instruction "write a concise friendly answer." The validation in `_validate_llm_response()` only checks for six hardcoded fake names (`dr. johnson`, `dr. smith`, etc.). Any other invented detail passes silently.

### 6. Schema introspection falls back to a 1-row sample
If the RPC call to `information_schema` fails, the code does `sb.table(table).select("*").limit(1).execute()` and uses the first row's keys as column names. If the first row has `None` in some columns, those columns may be missing from the schema context — causing the model to either hallucinate column names or omit conditions.

### 7. `_execute_simple_query` does a Python-side COUNT
When the RPC is unavailable and the query is `COUNT(*)`, the fallback fetches up to 1,000 rows and counts them in Python. For a table with 50,000 rows this returns the wrong number and times out.

---

## The Correct Mental Model

The system has three independent concerns that must be cleanly separated:

```
1. RBAC Gate      → "What tables can this role/department see?"
                   Answer: a list of table names. Pure database lookup.

2. SQL Generation → "What SQL answers this question over those tables?"
                   Answer: a validated SELECT query. LLM task with schema context.

3. Response       → "How do I present these rows to the user?"
                   Answer: structured data first, prose only as a formatting layer.
```

The current code mixes all three together (keyword checks in the RBAC layer, regex SQL parsing in the execution layer, LLM prose where raw data belongs). The fix is to make each layer pure and composable.

---

## Redesigned Architecture

### Pipeline Overview

```
User query + role/dept
        │
        ▼
┌──────────────────────┐
│  1. RBAC Resolution  │  Pure DB lookup → accessible_tables[]
│     (schema-driven)  │  No keyword matching.
└──────────┬───────────┘
           │
           ▼
┌──────────────────────┐
│  2. Schema Hydration │  introspect_table_schema() → full column list
│     (with sample     │  with data_type + nullable + sample values
│      values)         │  for every accessible table
└──────────┬───────────┘
           │
           ▼
┌──────────────────────┐   timeout / subprocess error
│  3a. MCP Agentic     │──────────────────────────────┐
│      Loop (Tier 1)   │                              │
│      Flash Lite      │                              ▼
└──────────┬───────────┘               ┌──────────────────────────┐
           │ returns raw rows          │  3b. DeepSeek-R1 SQL     │
           │                          │      Generation (Tier 2)  │
           ▼                          └──────────────┬────────────┘
┌──────────────────────┐                             │ returns SQL string
│  4. Result           │◄────────────────────────────┘
│     Validation       │  verify rows match query intent
│     Layer            │  (no hallucination gate needed here —
└──────────┬───────────┘   rows are raw DB data)
           │
           ▼
┌──────────────────────┐
│  5. Response         │  Structured JSON for critical queries.
│     Formatter        │  Flash Lite prose ONLY for cosmetic formatting
│                      │  of non-critical results ≤ 5 rows.
└──────────────────────┘
```

---

## Implementation Plan

### Layer 1: RBAC Resolution (Replace `_check_access_denial_reason`)

**Delete the keyword-matching function entirely.**

The correct RBAC gate is already `_get_accessible_tables()`. Strengthen it:

```python
def _get_accessible_tables(self, user_role: str, user_dept: str) -> list[dict]:
    """
    Returns the list of {table_name, department_slug} rows this role may query.
    This IS the RBAC gate. No keyword matching anywhere.
    
    The LLM receives ONLY these tables in its schema context.
    It is structurally impossible for it to query a table not on this list
    because the table won't appear in the schema prompt.
    
    Post-execution enforcement: _extract_table_names_from_sql() cross-checks
    the generated SQL against this list as a second-layer defence.
    """
    all_tables = _get_all_tables_cached()
    access_rule = ROLE_DEPT_ACCESS.get(user_role, [])
    
    if access_rule == "all":
        return all_tables
    if access_rule == "own":
        return [t for t in all_tables if t["department_slug"] == user_dept]
    if access_rule == "clinical":
        clinical_slugs = set(_get_clinical_departments())
        return [t for t in all_tables if t["department_slug"] in clinical_slugs]
    if access_rule == "admin":
        admin_slugs = set(_get_admin_departments())
        # Admin sees admin + non-clinical (e.g. scheduling, logistics)
        # but NOT clinical patient data
        clinical_slugs = set(_get_clinical_departments())
        return [t for t in all_tables 
                if t["department_slug"] in admin_slugs 
                or t["department_slug"] not in clinical_slugs]
    # Custom role: list of allowed department slugs
    if isinstance(access_rule, list):
        return [t for t in all_tables if t["department_slug"] in access_rule]
    return []
```

**Access denial message** (if `accessible_tables` is empty after resolution):
```
"Your role ({role}) in department ({dept}) does not have read access to any 
data tables. Contact your system administrator if you believe this is an error."
```

This message is honest and non-leaky — it does not tell the user which tables exist that they can't see.

---

### Layer 2: Schema Hydration (Improve `_introspect_table_schema`)

The current schema introspection only fetches column names and types. Enhance it to also fetch:
- `is_nullable` — so the LLM knows to use `IS NULL` vs `IS NOT NULL` correctly
- A small set of distinct sample values for enum-like columns (status, type, department_slug) — so the LLM knows valid filter values without guessing

```python
def _introspect_table_schema(self, table_names: list[str]) -> dict[str, dict]:
    """
    Returns rich schema dict:
    {
      "er_visits": {
        "columns": [
          {"name": "status", "type": "text", "nullable": True, 
           "samples": ["active", "discharged", "critical"]},
          {"name": "patient_id", "type": "text", "nullable": False, "samples": []},
          ...
        ]
      }
    }
    
    Sample values are only fetched for columns with <= 20 distinct values
    (i.e. enum-like columns). Numeric and text-ID columns get empty samples.
    """
    if not table_names:
        return {}
    
    from app.services.supabase_client import get_supabase
    sb = get_supabase()
    schema = {}
    
    # Step 1: Get column metadata from information_schema
    table_list = ", ".join(f"'{t}'" for t in table_names)
    col_sql = f"""
        SELECT table_name, column_name, data_type, is_nullable
        FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name IN ({table_list})
        ORDER BY table_name, ordinal_position
    """
    try:
        rows = sb.rpc("execute_select_query", {"query_text": col_sql}).execute().data or []
    except Exception:
        # Fallback: use a 1-row sample per table, with ALL columns selected
        rows = []
        for table in table_names:
            try:
                sample = sb.table(table).select("*").limit(1).execute()
                if sample.data:
                    for col in sample.data[0].keys():
                        rows.append({
                            "table_name": table, 
                            "column_name": col,
                            "data_type": "text",
                            "is_nullable": "YES"
                        })
            except Exception as e:
                logger.debug("Could not introspect %s: %s", table, e)
    
    for row in rows:
        tbl = row["table_name"]
        if tbl not in schema:
            schema[tbl] = {"columns": []}
        schema[tbl]["columns"].append({
            "name": row["column_name"],
            "type": row["data_type"],
            "nullable": row.get("is_nullable", "YES") == "YES",
            "samples": []
        })
    
    # Step 2: Fetch distinct sample values for short-cardinality columns
    # (status, type, category, etc. — anything text with few distinct values)
    for table, info in schema.items():
        for col_info in info["columns"]:
            if col_info["type"] not in ("text", "character varying", "varchar"):
                continue
            col = col_info["name"]
            if any(kw in col.lower() for kw in ("status", "type", "category", 
                                                  "slug", "department", "priority",
                                                  "gender", "ward", "unit")):
                try:
                    dist_sql = (
                        f"SELECT DISTINCT {col} FROM {table} "
                        f"WHERE {col} IS NOT NULL LIMIT 25"
                    )
                    res = sb.rpc("execute_select_query", 
                                 {"query_text": dist_sql}).execute().data or []
                    vals = [r[col] for r in res if r.get(col)]
                    if len(vals) <= 20:
                        col_info["samples"] = vals
                except Exception:
                    pass
    
    return schema


def _build_schema_context(
    self, 
    accessible_tables: list[dict], 
    schema: dict[str, dict]
) -> str:
    """
    Builds a rich schema context string for the LLM.
    
    Format per table:
      TABLE: er_visits  [department: er]
        patient_id (text, NOT NULL)
        status (text) — known values: active, discharged, critical
        admitted_at (timestamp without time zone, NOT NULL)
        attending_physician (text)
    """
    if not accessible_tables:
        return "No tables available."
    
    lines = [
        "ACCESSIBLE DATABASE TABLES (use ONLY these — do not guess other tables):\n"
    ]
    for entry in accessible_tables:
        table = entry["table_name"]
        dept = entry["department_slug"]
        col_info = schema.get(table, {}).get("columns", [])
        
        lines.append(f"TABLE: {table}  [department: {dept}]")
        if col_info:
            for c in col_info:
                nullable_str = "" if c["nullable"] else ", NOT NULL"
                samples_str = (
                    f" — known values: {', '.join(c['samples'])}" 
                    if c["samples"] else ""
                )
                lines.append(
                    f"  {c['name']} ({c['type']}{nullable_str}){samples_str}"
                )
        else:
            lines.append("  (schema not available)")
        lines.append("")
    
    return "\n".join(lines)
```

---

### Layer 3a: MCP Path — Add Row Extraction & Validation

The current MCP path returns whatever the LLM says. Add a validation step:

```python
def _try_mcp_query(self, nl_query, table_names, schema_context, user_role) -> Optional[dict]:
    # ... existing subprocess/event loop setup unchanged ...
    
    mcp_result = future.result(timeout=40)
    if mcp_result is None:
        return None
    
    rows = mcp_result.get("results", [])
    row_count = mcp_result.get("row_count", len(rows))
    
    # VALIDATION: Verify the MCP client actually returned structured rows.
    # If the MCP LLM only returned prose and no rows, fall through to SQL path.
    if not isinstance(rows, list):
        logger.warning("[QueryAgent] MCP returned non-list results — falling back")
        return None
    
    # Format from raw rows (not from MCP's prose explanation)
    message = self._format_response_from_rows(nl_query, rows, row_count)
    
    return self._success(
        {
            "query": nl_query,
            "row_count": row_count,
            "results": rows[:20],
            "path": "mcp",
        },
        message,
    )
```

---

### Layer 3b: DeepSeek-R1 SQL Generation — Improved System Prompt

Replace `SQL_GENERATION_SYSTEM_PROMPT` with the following. Key differences:
- No regex-based COUNT rewriting needed — the model is instructed correctly upfront
- Sample values in schema prevent wrong ILIKE patterns
- Explicit instruction about nullable columns
- No hardcoded status keyword mappings (the model now sees actual values in the schema)

```python
SQL_GENERATION_SYSTEM_PROMPT = """
You are a PostgreSQL query specialist for a hospital information system.

Your task: convert a natural language question into a single safe SELECT query.

You will be given the EXACT schema of the database — table names, column names,
data types, nullable flags, and known enum values. 

ABSOLUTE RULES:
1. Only generate SELECT queries. Never INSERT, UPDATE, DELETE, DROP, ALTER.
2. Use ONLY the table names and column names shown in the schema.
   Never guess or invent column names. If unsure, return null for sql.
3. Use ILIKE for all text/status comparisons (case-insensitive).
   Use the known values provided in the schema as your filter values.
4. For "how many" / "count" / "total" / "number of" questions:
   Generate: SELECT COUNT(*) AS count FROM table WHERE conditions
   Never fetch all rows and count them.
5. For listing questions: add LIMIT 50.
6. Never use semicolons except at the very end.
7. Never use CTEs (WITH clauses) — use simple queries only.
8. For NULL checks, use IS NULL or IS NOT NULL (not = NULL).
9. Output ONLY valid JSON in this exact format:
   {"sql": "SELECT ...", "explanation": "one sentence describing what this returns"}
   If unanswerable: {"sql": null, "explanation": "reason it cannot be answered"}
   No markdown. No code fences. No preamble. Just the JSON object.

QUERY PATTERNS:
- Count all: SELECT COUNT(*) AS count FROM table_name
- Count filtered: SELECT COUNT(*) AS count FROM table_name WHERE col ILIKE '%value%'
- List recent: SELECT * FROM table_name ORDER BY created_at DESC LIMIT 50
- Specific patient: SELECT * FROM table_name WHERE patient_id = 'P-XXXX' ORDER BY admitted_at DESC LIMIT 50
"""
```

---

### Layer 3b: SQL Executor — Remove the Regex Parser

Delete `_execute_simple_query()` entirely. The "simple query" fallback exists because the `execute_select_query` RPC might fail. Instead of a regex parser, handle this correctly:

```python
def _execute_query(self, sql: str) -> tuple[list[dict], int]:
    """
    Execute a validated SELECT query against Supabase.
    
    Primary: sb.rpc("execute_select_query", {"query_text": sql})
    This is a PostgreSQL function installed in Supabase that runs arbitrary
    SELECT queries. If it doesn't exist or errors, we cannot safely execute
    complex SQL — we do NOT fall back to a regex WHERE clause parser.
    """
    from app.services.supabase_client import get_supabase
    sb = get_supabase()
    
    try:
        result = sb.rpc("execute_select_query", {"query_text": sql}).execute()
        data = result.data or []
        return data, len(data)
    except Exception as e:
        logger.error("[QueryAgent] RPC execute_select_query failed: %s | SQL: %s", e, sql[:200])
        # Re-raise so the caller can report a clean error — do NOT silently 
        # fall back to a regex parser that returns wrong results.
        raise
```

**Note for the coding agent**: If `execute_select_query` is not yet installed on the Supabase project, it must be created. The SQL to install it is:

```sql
-- Run once in Supabase SQL Editor
CREATE OR REPLACE FUNCTION execute_select_query(query_text TEXT)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
AS $$
DECLARE
  result JSONB;
BEGIN
  -- Guard: only allow SELECT
  IF UPPER(TRIM(query_text)) NOT LIKE 'SELECT%' THEN
    RAISE EXCEPTION 'Only SELECT queries are permitted';
  END IF;
  EXECUTE 'SELECT jsonb_agg(row_to_json(t)) FROM (' || query_text || ') t' 
  INTO result;
  RETURN COALESCE(result, '[]'::JSONB);
END;
$$;
```

---

### Layer 4: Result Validation (Replace `_validate_llm_response`)

The current validator checks six hardcoded fake names. Replace it with a structural validator that checks the actual data:

```python
def _validate_result_against_query(
    self, 
    nl_query: str, 
    results: list[dict],
    sql: str
) -> tuple[bool, str]:
    """
    Validate that the SQL results are plausibly answering the right question.
    Returns (is_valid, failure_reason).
    
    This is NOT a hallucination check on prose — it's a data integrity check
    on the raw rows before we format them.
    """
    if not results:
        return True, "ok"  # Empty result is always valid
    
    # Check 1: If the query mentions a specific patient ID, verify
    # the results actually contain rows for that patient.
    import re
    patient_match = re.search(r'\bP-\d+\b', nl_query, re.IGNORECASE)
    if patient_match:
        queried_id = patient_match.group().upper()
        all_values = {str(v).upper() for row in results for v in row.values() if v}
        # Check if any value in any row matches or contains the patient ID
        found = any(queried_id in val for val in all_values)
        if not found:
            return False, f"Results do not contain expected patient {queried_id}"
    
    # Check 2: If this was a COUNT query, verify the result has a count field
    if sql and "COUNT(*)" in sql.upper():
        first = results[0] if results else {}
        has_count = any(k.lower() in ("count", "cnt", "total") for k in first)
        if not has_count:
            return False, "COUNT query did not return a count field"
    
    return True, "ok"
```

---

### Layer 5: Response Formatter — Structural First, Prose Second

Replace `_format_response_humanly` with a cleaner design:

```python
def _format_response_from_rows(
    self,
    nl_query: str,
    results: list[dict],
    row_count: int,
) -> str:
    """
    Format database rows into a response.
    
    Strategy:
    - COUNT results → plain number statement (no LLM needed)
    - Critical medical data (patient IDs, medications, diagnoses) → 
      structured text from raw rows (no LLM)
    - Non-critical results ≤ 5 rows → Flash Lite for friendly prose,
      but the LLM is given ONLY the raw rows and told to restate them,
      not interpret them
    - > 5 rows → structured table format (no LLM)
    
    The LLM is NEVER used to fill in missing data or interpret ambiguous results.
    """
    if row_count == 0:
        return "No results found for your query."
    
    # --- COUNT results ---
    if results and len(results) == 1:
        first = results[0]
        for key in ("count", "cnt", "total"):
            if key in first:
                n = int(first[key])
                return f"There are **{n:,}** matching records."
    
    # --- Critical medical queries → structured output, no LLM ---
    CRITICAL_TERMS = {
        "patient", "medication", "drug", "prescription", "diagnosis",
        "icd", "procedure", "surgery", "allergy", "blood type",
        "attending physician", "attending doctor", "lab result",
        "vital", "discharge", "admission", "rx-", "enc-", "p-"
    }
    query_lower = nl_query.lower()
    is_critical = any(term in query_lower for term in CRITICAL_TERMS)
    
    if is_critical or row_count > 5:
        return _format_structured(nl_query, results, row_count)
    
    # --- Non-critical, ≤ 5 rows → Flash Lite prose ---
    try:
        from app.config import settings
        import httpx, openai, json as _json
        
        rows_json = _json.dumps(results, indent=2, default=str)
        prompt = (
            f'The user asked: "{nl_query}"\n\n'
            f"The database returned these {row_count} row(s):\n{rows_json}\n\n"
            "Write 1-3 sentences summarising what the data shows. "
            "Rules:\n"
            "- Use ONLY the values in the JSON above. Do not add, invent, "
            "  or infer any information not present in the rows.\n"
            "- If a field is null or empty, do not mention it.\n"
            "- Do not use JSON syntax, code blocks, or bullet points.\n"
            "- If the data clearly doesn't answer the question, say so.\n"
            "Answer:"
        )
        client = openai.OpenAI(
            api_key=settings.low_reasoning_api_key,
            base_url=settings.openrouter_base_url,
            http_client=httpx.Client(timeout=15.0),
        )
        resp = client.chat.completions.create(
            model=settings.active_low_reasoning_model,
            messages=[{"role": "user", "content": prompt}],
            max_tokens=200,
            temperature=0.0,  # Zero temperature — restate, don't create
        )
        prose = resp.choices[0].message.content.strip()
        
        # Hard validation: every quoted value in the prose must appear
        # in the raw data. Use a simple token check.
        if _prose_is_grounded(prose, results):
            return prose
        else:
            logger.warning("[QueryAgent] Flash Lite prose failed grounding check — using structured")
            return _format_structured(nl_query, results, row_count)
            
    except Exception as e:
        logger.warning("[QueryAgent] Flash Lite formatting failed: %s", e)
        return _format_structured(nl_query, results, row_count)


def _format_structured(nl_query: str, results: list[dict], row_count: int) -> str:
    """Pure structured formatter — no LLM involved."""
    lines = [f"Found {row_count} result(s):\n"]
    for i, row in enumerate(results[:10], 1):
        row_lines = [
            f"  {k}: {v}" 
            for k, v in row.items() 
            if v is not None and v != "" and v is not False
        ]
        lines.append(f"[{i}]\n" + "\n".join(row_lines))
    if row_count > 10:
        lines.append(f"\n... and {row_count - 10} more result(s). Refine your query to narrow results.")
    return "\n".join(lines)


def _prose_is_grounded(prose: str, results: list[dict]) -> bool:
    """
    Verify that no quoted value in the LLM prose is absent from the DB rows.
    Catches the most dangerous hallucination: inventing specific values
    (names, IDs, numbers) that aren't in the data.
    
    Strategy: extract all tokens inside quotation marks from the prose,
    then verify each appears in the raw result values.
    """
    import re
    # Extract quoted strings
    quoted = re.findall(r'"([^"]{2,50})"', prose)
    quoted += re.findall(r"'([^']{2,50})'", prose)
    
    if not quoted:
        return True  # No quoted specifics to check
    
    all_db_values = set()
    for row in results:
        for v in row.values():
            if v is not None:
                all_db_values.add(str(v).lower().strip())
    
    for q in quoted:
        q_lower = q.lower().strip()
        if not any(q_lower in val or val in q_lower for val in all_db_values):
            logger.warning("[QueryAgent] Grounding check: '%s' not found in DB results", q)
            return False
    
    return True
```

---

## Prompting Strategy: When to Use Which Model

| Task | Model | Reason |
|---|---|---|
| MCP agentic loop (tool selection, schema navigation) | Flash Lite | Low latency, tool-calling is a pattern-match task, not reasoning |
| SQL generation from natural language | DeepSeek-R1 | Requires understanding ambiguous phrasing, knowing which joins are needed, handling edge cases |
| Friendly prose formatting of ≤ 5 rows | Flash Lite | Simple restatement task, temperature=0 |
| Schema sample-value fetching | Direct Supabase (no LLM) | Deterministic, no model needed |
| RBAC table filtering | Direct lookup (no LLM) | Deterministic |

**Do not use DeepSeek-R1 for prose formatting.** It costs 10-20x more and adds latency with no accuracy benefit for a restatement task.

**Do not use Flash Lite for SQL generation.** The failure mode (wrong column names, missing WHERE clauses, incorrect COUNT syntax) is exactly the source of wrong answers you're fighting. The small latency saving is not worth it.

---

## Coding Agent Prompt

Below is the exact prompt to give your coding agent for implementing this plan.

---

### CODING AGENT PROMPT (copy verbatim)

```
You are tasked with rewriting query_agent.py for a hospital clinical workflow system.
The file currently returns wrong answers due to the specific bugs described below.
Follow every instruction precisely. Do not add features not listed here.

CONTEXT:
- Backend: FastAPI (Python), async event loop
- Database: Supabase (PostgreSQL)
- Models: DeepSeek-R1 (high-reasoning, via OpenRouter), Flash Lite (low-reasoning, via OpenRouter)  
- Primary query path: Supabase MCP subprocess (LLM agentic loop)
- Fallback path: DeepSeek-R1 generates SQL → execute via sb.rpc("execute_select_query")
- RBAC: role → list of accessible tables → injected into LLM schema context

═══════════════════════════════════════════
TASK 1: DELETE the following — do not refactor, delete
═══════════════════════════════════════════

1a. Delete the entire `_check_access_denial_reason()` method and all call sites.
    RBAC is enforced by table whitelisting only. Keyword matching causes false 
    denials (e.g. a doctor asking about "billing for patient P-0381" gets blocked
    because "billing" is in the keyword list).

1b. Delete the entire `_execute_simple_query()` method and all call sites.
    This method parses SQL WHERE clauses with regex. It handles only three 
    patterns and silently drops all other conditions, returning unfiltered rows.
    There is no safe way to fix a regex SQL parser. Remove it entirely.
    The only execution path for SQL must be: sb.rpc("execute_select_query", 
    {"query_text": sql}). If this RPC call fails, raise the exception — do not 
    fall back to a regex parser.

1c. Delete `_convert_to_count_query()` and its call site in `_try_execute_and_format`.
    Instead, fix the SQL generation prompt (Task 3) so the model generates 
    COUNT(*) correctly from the start. Never rewrite SQL after generation.

1d. Delete the `_validate_llm_response()` method and all call sites.
    Replace with `_validate_result_against_query()` per Task 4 below.

1e. Delete the `_format_response()` method (the one that uses regex for patient IDs 
    and "attending physician"). Replace with `_format_structured()` per Task 5.

═══════════════════════════════════════════
TASK 2: Rewrite `_get_accessible_tables()` 
═══════════════════════════════════════════

Keep the existing logic for "all", "own", "clinical", "admin" access rules.
Add support for custom roles (where access_rule is a list of dept slugs):

    if isinstance(access_rule, list):
        return [t for t in all_tables if t["department_slug"] in access_rule]

This is needed because config_agent.py creates custom hospital roles with 
granular per-department permissions. The ROLE_DEPT_ACCESS dict may contain 
a list of slugs for custom roles.

If the returned list is empty, return an error:
    "Your role ({user_role}) in department ({user_dept}) does not have read 
    access to any data tables. Contact your system administrator."

Do NOT add keyword checks anywhere in this method or its callers.

═══════════════════════════════════════════
TASK 3: Rewrite `_introspect_table_schema()` 
═══════════════════════════════════════════

Current problem: if the information_schema RPC fails, it falls back to a 
1-row sample. If a column is NULL in the first row, that column is invisible
to the LLM, which then either hallucinates the column name or omits conditions.

New implementation:

Step A — Column metadata:
Query information_schema for table_name, column_name, data_type, is_nullable.
If this RPC fails, fall back to fetching all columns from a 1-row sample
using SELECT * (not by inspecting row values — use sample.data[0].keys() 
regardless of whether values are null).

Step B — Sample values for enum-like columns:
After fetching columns, for each column whose name contains any of:
  "status", "type", "category", "slug", "department", "priority", 
  "gender", "ward", "unit"
AND whose data_type is "text" or "character varying":
    Run: SELECT DISTINCT {col} FROM {table} WHERE {col} IS NOT NULL LIMIT 25
    If the result has <= 20 rows, store the values as samples for that column.
    Wrap in try/except — a failure here is non-fatal, just skip.

The return type changes from dict[str, list[str]] to dict[str, dict]:
{
  "table_name": {
    "columns": [
      {
        "name": "status",
        "type": "text", 
        "nullable": True,
        "samples": ["active", "discharged", "critical"]
      },
      ...
    ]
  }
}

Update `_build_schema_context()` to format this new structure as:

  TABLE: er_visits  [department: er]
    patient_id (text, NOT NULL)
    status (text) — known values: active, discharged, critical
    admitted_at (timestamp without time zone, NOT NULL)
    attending_physician (text)

═══════════════════════════════════════════
TASK 4: Rewrite SQL_GENERATION_SYSTEM_PROMPT
═══════════════════════════════════════════

Replace the entire constant with:

SQL_GENERATION_SYSTEM_PROMPT = """
You are a PostgreSQL query specialist for a hospital information system.

Your task: convert a natural language question into a single safe SELECT query.

You will be given the EXACT schema — table names, column names, data types,
nullable flags, and known enum values for status/type columns.

ABSOLUTE RULES (violating any of these makes the query unusable):
1. ONLY SELECT queries. Never INSERT, UPDATE, DELETE, DROP, ALTER, TRUNCATE.
2. Use ONLY the exact table names and column names shown in the schema.
   Never guess or invent a column name. If the answer requires a column not
   in the schema, return {"sql": null, "explanation": "column not available"}.
3. Use ILIKE for all text and status comparisons (case-insensitive).
   Use the "known values" from the schema to pick correct filter values.
4. COUNT questions ("how many", "count", "total", "number of"):
   → SELECT COUNT(*) AS count FROM table_name WHERE conditions
   Never fetch rows and count them in application code.
5. Listing questions: add LIMIT 50 unless the question asks for a specific record.
6. Never use semicolons mid-query. One statement only.
7. Never use CTEs (WITH clauses). Simple queries only.
8. NULL checks: use IS NULL or IS NOT NULL. Never = NULL.
9. Return ONLY this JSON (no markdown, no code fences, no preamble):
   {"sql": "SELECT ...", "explanation": "one sentence describing the result"}
   Or if unanswerable:
   {"sql": null, "explanation": "reason"}
"""

═══════════════════════════════════════════
TASK 5: Add `_validate_result_against_query()`
═══════════════════════════════════════════

Add this new method to QueryAgent:

def _validate_result_against_query(
    self, nl_query: str, results: list[dict], sql: str
) -> tuple[bool, str]:
    """
    Data integrity check on raw rows before formatting.
    NOT a hallucination check on prose — that's handled by _prose_is_grounded().
    
    Returns (is_valid, failure_reason).
    """
    import re
    if not results:
        return True, "ok"
    
    # If query mentions a specific patient ID (P-XXXXX), verify
    # at least one row contains a value matching that ID.
    patient_match = re.search(r'\bP-\d+\b', nl_query, re.IGNORECASE)
    if patient_match:
        queried_id = patient_match.group().upper()
        all_values = {str(v).upper() for row in results for v in row.values() if v}
        if not any(queried_id in val for val in all_values):
            return False, f"Results do not contain expected patient {queried_id}"
    
    # If query mentions a specific encounter ID (ENC-XXXXX), verify same.
    enc_match = re.search(r'\bENC-\d+\b', nl_query, re.IGNORECASE)
    if enc_match:
        queried_id = enc_match.group().upper()
        all_values = {str(v).upper() for row in results for v in row.values() if v}
        if not any(queried_id in val for val in all_values):
            return False, f"Results do not contain expected encounter {queried_id}"
    
    # If SQL has COUNT(*), verify result has a count field.
    if sql and "COUNT(*)" in sql.upper():
        first = results[0]
        has_count = any(k.lower() in ("count", "cnt", "total") for k in first)
        if not has_count:
            return False, "COUNT query did not return expected count field"
    
    return True, "ok"

Call this method in `_try_execute_and_format()` after `_execute_query()`:

    results, row_count = self._execute_query(sql)
    is_valid, reason = self._validate_result_against_query(nl_query, results, sql)
    if not is_valid:
        logger.error("[QueryAgent] Result validation failed: %s | SQL: %s", reason, sql)
        return None  # Triggers fallback or final error

═══════════════════════════════════════════
TASK 6: Rewrite `_format_response_humanly()` → rename to `_format_response_from_rows()`
═══════════════════════════════════════════

New logic (implement exactly as described):

Step A — COUNT results:
If results has exactly 1 row and that row contains a key named "count", "cnt",
or "total", return:
    f"There are **{n:,}** matching records."
No LLM needed.

Step B — Critical queries → structured output:
If any of these terms appear in nl_query.lower():
  "patient", "medication", "drug", "prescription", "diagnosis", "icd",
  "procedure", "surgery", "allergy", "blood type", "attending physician",
  "attending doctor", "lab result", "vital", "discharge", "admission",
  "rx-", "enc-", "p-"
→ Call _format_structured(nl_query, results, row_count) and return.
No LLM. No exceptions.

Step C — More than 5 rows → structured output:
If row_count > 5: call _format_structured() and return. No LLM.

Step D — Non-critical, ≤ 5 rows → Flash Lite:
Send this prompt to Flash Lite (temperature=0.0, max_tokens=200):

  f'The user asked: "{nl_query}"\n\n'
  f"Database returned {row_count} row(s):\n{json.dumps(results, indent=2, default=str)}\n\n"
  "Write 1-3 sentences summarising the data. Rules:\n"
  "- Use ONLY values from the JSON. Do not add, invent, or infer anything.\n"
  "- If a field is null or empty, do not mention it.\n"
  "- No JSON syntax, no code blocks, no bullet points.\n"
  "Answer:"

After getting prose, call _prose_is_grounded(prose, results).
If it returns False: log a warning and call _format_structured() instead.
If True: return the prose.
On any exception from the LLM call: fall back to _format_structured().

═══════════════════════════════════════════
TASK 7: Add `_format_structured()` and `_prose_is_grounded()` 
═══════════════════════════════════════════

Add as module-level functions (not methods — they don't need self):

def _format_structured(nl_query: str, results: list[dict], row_count: int) -> str:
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
    Returns True (safe to use) or False (possible hallucination, use structured).
    """
    import re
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

═══════════════════════════════════════════
TASK 8: Update `_try_mcp_query()` to use the new formatter
═══════════════════════════════════════════

Replace the MCP result formatting block:

    # BEFORE (wrong — trusts MCP LLM's prose):
    if explanation and len(explanation) > 20:
        message = explanation
    else:
        message = self._format_response(nl_query, rows, row_count, explanation)

    # AFTER (correct — formats from raw rows):
    if not isinstance(rows, list):
        logger.warning("[QueryAgent] MCP returned non-list results — falling back to SQL")
        return None
    
    is_valid, reason = self._validate_result_against_query(nl_query, rows, "")
    if not is_valid:
        logger.warning("[QueryAgent] MCP result failed validation: %s — falling back", reason)
        return None
    
    message = self._format_response_from_rows(nl_query, rows, row_count)

═══════════════════════════════════════════
TASK 9: Update `_try_execute_and_format()`
═══════════════════════════════════════════

Remove the COUNT rewriting block (lines ~369-378). Remove call to 
`_convert_to_count_query`. The model now generates COUNT(*) correctly.

Add the validation call after execution:

    results, row_count = self._execute_query(sql)
    
    # NEW: validate before formatting
    is_valid, reason = self._validate_result_against_query(nl_query, results, sql)
    if not is_valid:
        logger.error("[QueryAgent] Post-execution validation failed: %s | SQL: %s", reason, sql)
        return None

Replace the formatting call:
    # BEFORE:
    prose = self._format_response_humanly(nl_query, results, actual_count, explanation)
    # AFTER:
    prose = self._format_response_from_rows(nl_query, results, row_count)

═══════════════════════════════════════════
TASK 10: Remove all remaining `import re` usage in non-approved locations
═══════════════════════════════════════════

After the above changes, `re` should only be used in:
- `_prose_is_grounded()` — finding quoted strings
- `_validate_result_against_query()` — finding patient/encounter IDs  
- `_generate_sql_with_model()` — stripping DeepSeek <think> tags and code fences
- `_extract_table_names_from_sql()` — finding table names in FROM/JOIN clauses

Every other use of `re` was part of the deleted regex SQL parser or the
deleted COUNT rewriter. Verify no regex SQL parsing remains anywhere.

═══════════════════════════════════════════
IMPORTANT: Do NOT change
═══════════════════════════════════════════

- `_execute_fast_pipeline()` — keep the MCP → SQL fallback flow unchanged
- `_get_accessible_tables()` core logic (just add the list case from Task 2)
- `_generate_sql_with_model()` — keep as-is, just update the system prompt
- `_extract_table_names_from_sql()` — keep as-is (this is fine)
- `validate_sql()` — keep as-is (this is correct)
- `_try_mcp_query()` subprocess/event loop boilerplate — only change the 
  result-handling block per Task 8
- All `_success()`, `_error()` patterns from BaseAgent
- The ROLE_DEPT_ACCESS dict
- The department/table caching logic (_DEPT_CACHE, _TABLE_CACHE)
- The singleton `query_agent = QueryAgent()` at the bottom

═══════════════════════════════════════════
VERIFICATION CHECKLIST (run through mentally after writing)
═══════════════════════════════════════════

□ No method named _check_access_denial_reason exists
□ No method named _execute_simple_query exists  
□ No method named _convert_to_count_query exists
□ No method named _validate_llm_response exists
□ No method named _format_response (the old one with regex) exists
□ _execute_query() has no try/except fallback that calls a regex parser
□ SQL_GENERATION_SYSTEM_PROMPT has no hardcoded status keyword mappings
  (no "vacant maps to available" etc. — the schema context provides actual values)
□ _format_response_from_rows() never uses LLM for COUNT results
□ _format_response_from_rows() never uses LLM for critical medical queries
□ _prose_is_grounded() is called before returning any LLM prose
□ _validate_result_against_query() is called after every SQL execution
□ Custom role support (isinstance(access_rule, list)) is present in 
  _get_accessible_tables()
□ Schema context includes "known values" for enum-like columns
□ No `re.sub` or `re.findall` operates on SQL strings anywhere
  (the only regex on SQL is `re.search(r"\b(?:FROM|JOIN)\s+[\"']?(\w+)[\"']?")` 
  in _extract_table_names_from_sql — this is fine)
```

---

## Files You May Need to Share with the Coding Agent

To complete this implementation cleanly, the coding agent will benefit from seeing:

1. **`app/agents/base_agent.py`** — to understand `_success()`, `_error()` signatures
2. **`app/services/supabase_mcp_client.py`** — to understand what `natural_language_query()` returns (specifically: does it return `{"results": [...], "row_count": N}` or a different shape?)
3. **`app/core/auth/rbac.py`** — to understand the `HospitalRole` enum and any custom role storage schema
4. **`app/config.py`** — to verify `settings.active_low_reasoning_model`, `settings.active_high_reasoning_api_key`, `settings.active_high_reasoning_model`, `settings.low_reasoning_api_key`
5. **The Supabase `department_tables` schema** — to verify the `department_slug` and `table_name` column names used in caching

The plan above is self-contained for query_agent.py. The only external dependency is confirming that `execute_select_query` RPC exists in Supabase (see the SQL function definition in Layer 3b).