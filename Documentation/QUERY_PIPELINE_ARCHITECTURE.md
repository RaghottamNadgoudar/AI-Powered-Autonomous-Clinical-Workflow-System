# Query Pipeline Architecture

## Overview
The `QueryAgent` serves as the central data retrieval engine for the Autonomous Clinical Workflow System. To ensure zero-trust security, ultra-low latency, and high accuracy, the system employs a **Dual-Tier Execution Architecture** backed by schema introspection and structural validation.

---

## 1. Zero-Trust Role-Based Access Control (RBAC)
All data access requests must first pass through the agent's internal RBAC engine (`_get_accessible_tables`). This process ensures that:
- **No Hallucinations on Forbidden Data:** The Large Language Model (LLM) is *never* provided the schema for tables the user isn't authorized to access.
- **Departmental Scoping:** A nurse in the ER only sees ER schemas; a billing administrator only sees finance/billing schemas.
- **Centralized Enforcement:** The `AccessControlEngine` (which handles global authorization) works in tandem with the QueryAgent to definitively whitelist allowed tables.

---

## 2. Dynamic Schema Introspection
To prevent the LLM from writing syntactically invalid SQL or guessing column names, the `QueryAgent` performs dynamic schema introspection:
- **Table Definitions:** It pulls exact column names, data types, and primary/foreign keys.
- **Enum Hydration:** It injects unique categorical values (e.g., status flags like `available`, `occupied`, `maintenance`) directly into the prompt so the LLM knows exactly what `WHERE` clauses to use.
- **Nullability Checks:** The LLM is informed which fields can be null, improving `JOIN` and `WHERE` accuracy.

---

## 3. Dual-Tier Execution Engine

The core of the QueryAgent is its dual-tier fallback mechanism, designed to balance latency and complex reasoning.

### Tier 1: Supabase MCP Edge Function (Fast Path)
1. The user's natural language query is translated into SQL by DeepSeek-R1.
2. The query is immediately executed via the **Model Context Protocol (MCP)** Edge Function hosted on Supabase.
3. **Latency Profile:** Ultra-fast (< 500ms execution).
4. **Safety Mechanisms:** The edge function operates in a sandbox with a read-only database connection, preventing `DROP`, `UPDATE`, or `INSERT` attacks.

### Tier 2: SDK Fallback (Robust Path)
If Tier 1 fails (e.g., due to an MCP timeout or edge function downtime), the system automatically gracefully degrades to Tier 2:
1. **Double-LLM Avoidance:** The agent *reuses* the exact SQL query generated during the Tier 1 attempt. It does not waste time and tokens asking the LLM to write the query again.
2. **SDK Execution:** The query is routed through the standard Postgres SDK.
3. **Thread Safety:** Because the standard pipeline runs in a synchronous `uvicorn` loop, the fallback query is wrapped in `run_in_executor` to prevent blocking the event loop and causing a system deadlock.

---

## 4. Structural Result Validation
LLMs are prone to confidently hallucinating answers. The QueryAgent enforces strict structural validation on the results returned from the database *before* formatting them for the user:
- **Result Type Checking:** Ensures that queries meant to return rows actually return arrays, and queries meant to return a single value (like `COUNT(*)`) return a scalar or single-item dictionary.
- **Boolean & Aggregate Handlers:** The `_validate_result_against_query` method specifically parses derived values. If a user asks "Are there any available beds?", the LLM translates this to a `COUNT(*) > 0` query. The validator ensures that a truthy/falsy evaluation maps correctly to the final JSON payload without failing validation.
- **Deterministic Formatting:** Once data is retrieved and validated, a smaller, ultra-fast model (Gemini Flash Lite) is used strictly for formatting the raw JSON into the final structured agent response payload.
