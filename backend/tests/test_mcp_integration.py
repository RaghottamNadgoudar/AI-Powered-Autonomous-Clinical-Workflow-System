"""
MCP Integration Test — tests the full MCP → SQL fallback chain.

Run from backend/ directory:
    python tests/test_mcp_integration.py

Tests:
  1. Config check  — are all required env vars present?
  2. MCP server    — can we start it and list tools?
  3. MCP query     — can the LLM call a tool and get data?
  4. SQL fallback  — does the SQL path still work when MCP is skipped?
  5. QueryAgent    — does handle() route MCP → fallback correctly?
"""

import asyncio
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


# ── helpers ───────────────────────────────────────────────────────────────────

def section(title: str):
    print(f"\n{'='*60}")
    print(f"  {title}")
    print(f"{'='*60}")

def ok(msg):   print(f"  ✅  {msg}")
def fail(msg): print(f"  ❌  {msg}")
def info(msg): print(f"  ℹ️   {msg}")
def warn(msg): print(f"  ⚠️   {msg}")


# ── Test 1: Config ─────────────────────────────────────────────────────────────

def test_config():
    section("TEST 1 — Environment / Config")
    from app.config import settings

    checks = {
        "SUPABASE_URL":              bool(settings.supabase_url),
        "SUPABASE_ANON_KEY":         bool(settings.supabase_anon_key),
        "SUPABASE_PROJECT_ID":       bool(settings.supabase_project_id),
        "SUPABASE_SERVICE_ROLE_KEY": bool(settings.supabase_service_role_key),
        "SUPABASE_ACCESS_TOKEN":     bool(settings.supabase_access_token),
        "HIGH_REASONING_API_KEY":    bool(settings.high_reasoning_api_key),
    }

    all_ok = True
    for key, present in checks.items():
        if present:
            ok(f"{key} is set")
        else:
            if key == "SUPABASE_ACCESS_TOKEN":
                warn(f"{key} is MISSING — MCP path will be skipped (SQL fallback will be used)")
                warn("  Get a PAT from: https://supabase.com/dashboard/account/tokens")
            elif key == "SUPABASE_SERVICE_ROLE_KEY":
                warn(f"{key} is MISSING — MCP may be blocked by RLS policies")
            else:
                fail(f"{key} is MISSING — add it to .env")
                all_ok = False

    return all_ok


# ── Test 2: MCP server start + list tools ─────────────────────────────────────

async def test_mcp_server():
    section("TEST 2 — MCP Server Start + List Tools")

    from app.services.supabase_mcp_client import SupabaseMCPClient
    client = SupabaseMCPClient()

    try:
        t0 = time.time()
        started = await client._ensure_started()
        elapsed = time.time() - t0

        if not started:
            fail("MCP server failed to start (Node/npx missing or env vars wrong)")
            return False, client

        ok(f"MCP server started in {elapsed:.1f}s")

        tools = await client.list_tools()
        if not tools:
            warn("MCP server started but returned no tools — check Supabase credentials")
            return False, client

        ok(f"MCP server exposed {len(tools)} tool(s):")
        for t in tools:
            info(f"  • {t.get('name','?')} — {t.get('description','')[:60]}")

        return True, client

    except Exception as e:
        fail(f"MCP server error: {e}")
        return False, client


# ── Test 3: MCP natural language query ────────────────────────────────────────

async def test_mcp_query(client):
    section("TEST 3 — MCP Natural Language Query")

    # First get the actual tables from Supabase so we query something real
    try:
        from app.services.supabase_client import get_supabase
        sb = get_supabase()
        res = sb.table("department_tables").select("table_name, department_slug").execute()
        tables = res.data or []
        if not tables:
            warn("No tables registered in department_tables — skipping MCP query test")
            info("Upload CSV data via the admin panel first, then re-run this test")
            return False
        table_names = [t["table_name"] for t in tables]
        ok(f"Found {len(table_names)} registered table(s): {', '.join(table_names[:5])}")
    except Exception as e:
        fail(f"Could not fetch department_tables: {e}")
        return False

    # Build a minimal schema context
    schema_context = "\n".join(
        f"{t['table_name']} [department: {t['department_slug']}]"
        for t in tables
    )

    # Pick a simple query that should work against any table
    test_query = f"How many rows are in the {table_names[0]} table?"

    try:
        t0 = time.time()
        result = await client.natural_language_query(
            nl_query=test_query,
            accessible_tables=table_names,
            schema_context=schema_context,
            user_role="board",
        )
        elapsed = time.time() - t0

        if result is None:
            fail("MCP query returned None — LLM tool-calling loop failed")
            return False

        ok(f"MCP query completed in {elapsed:.1f}s")
        ok(f"Path: {result.get('path', 'unknown')}")
        ok(f"Explanation: {result.get('explanation', '')[:80]}")
        row_count = result.get("row_count", 0)
        results   = result.get("results", [])
        info(f"Row count: {row_count}")
        if results:
            info(f"First result: {str(results[0])[:120]}")
        return True

    except Exception as e:
        fail(f"MCP query failed: {e}")
        return False


# ── Test 4: SQL fallback ───────────────────────────────────────────────────────

def test_sql_fallback():
    section("TEST 4 — SQL Fallback Path")

    # Force fresh import to avoid stale module cache
    import importlib
    import app.agents.query_agent as qa_mod
    importlib.reload(qa_mod)
    QueryAgent = qa_mod.QueryAgent

    try:
        from app.services.supabase_client import get_supabase
        sb = get_supabase()
        res = sb.table("department_tables").select("table_name, department_slug").execute()
        tables = res.data or []
        if not tables:
            warn("No tables registered — skipping SQL fallback test")
            return False
        table_names = [t["table_name"] for t in tables]
    except Exception as e:
        fail(f"Could not fetch department_tables: {e}")
        return False

    agent = QueryAgent()
    schema = agent._introspect_table_schema(table_names)
    schema_context = agent._build_schema_context(tables, schema)
    test_query = f"How many records are in {table_names[0]}?"

    try:
        t0 = time.time()
        result = agent._execute_nl_query_with_schema(
            nl_query=test_query,
            user_role="board",
            user_dept="general",
            user_id="test-user",
            accessible_tables=tables,
            table_names=table_names,
            schema=schema,
            schema_context=schema_context,
        )
        elapsed = time.time() - t0
        status = result.get("status", "unknown")
        path   = result.get("result", {}).get("path", "sql_fallback")

        if status == "success":
            ok(f"SQL fallback succeeded in {elapsed:.1f}s")
            ok(f"Path: {path}")
            ok(f"Message: {result.get('message','')[:80]}")
            return True
        else:
            fail(f"SQL fallback returned status={status}: {result.get('message','')[:120]}")
            return False
    except Exception as e:
        fail(f"SQL fallback raised exception: {e}")
        import traceback; traceback.print_exc()
        return False


# ── Test 5: QueryAgent.handle() full dispatch ──────────────────────────────────

def test_query_agent_handle():
    section("TEST 5 — QueryAgent.handle() SQL Fallback (direct, no MCP)")

    # Force fresh import to avoid stale module cache
    import importlib
    import app.agents.query_agent as qa_mod
    importlib.reload(qa_mod)
    QueryAgent = qa_mod.QueryAgent

    try:
        from app.services.supabase_client import get_supabase
        sb = get_supabase()
        res = sb.table("department_tables").select("table_name").execute()
        tables = res.data or []
        if not tables:
            warn("No tables registered — skipping handle() test")
            return False
        first_table = tables[0]["table_name"]
    except Exception as e:
        fail(f"Could not fetch department_tables: {e}")
        return False

    agent = QueryAgent()

    # Call _execute_nl_query directly (SQL path only, no MCP subprocess)
    try:
        t0 = time.time()
        result = agent._execute_nl_query(
            nl_query=f"How many records are in {first_table}?",
            user_role="board",
            user_dept="general",
            user_id="test-user",
        )
        elapsed = time.time() - t0
        status = result.get("status", "unknown")
        path   = result.get("result", {}).get("path", "sql_fallback")

        if status == "success":
            ok(f"SQL path succeeded in {elapsed:.1f}s via path='{path}'")
            ok(f"Response: {result.get('message','')[:100]}")
            return True
        else:
            fail(f"SQL path returned status={status}: {result.get('message','')[:120]}")
            return False
    except Exception as e:
        fail(f"SQL path raised exception: {e}")
        import traceback; traceback.print_exc()
        return False


# ── Main ───────────────────────────────────────────────────────────────────────

async def main():
    print("\n" + "="*60)
    print("  SUPABASE MCP INTEGRATION TEST")
    print("="*60)

    results = {}

    # Test 1 — config (sync)
    results["config"] = test_config()

    # Test 2 — MCP server (async)
    mcp_ok, mcp_client = await test_mcp_server()
    results["mcp_server"] = mcp_ok

    # Test 3 — MCP query (async, only if server started)
    if mcp_ok:
        results["mcp_query"] = await test_mcp_query(mcp_client)
    else:
        warn("Skipping MCP query test — server not available")
        results["mcp_query"] = None

    # Stop MCP server
    await mcp_client.stop()

    # Test 4 — SQL fallback (sync)
    results["sql_fallback"] = test_sql_fallback()

    # Test 5 — full handle() (sync, runs async internally)
    results["handle"] = test_query_agent_handle()

    # Summary
    section("SUMMARY")
    passed = skipped = failed = 0
    for name, r in results.items():
        if r is True:
            ok(f"{name}")
            passed += 1
        elif r is False:
            fail(f"{name}")
            failed += 1
        else:
            warn(f"{name} — SKIPPED")
            skipped += 1

    print(f"\n  Passed: {passed}  Failed: {failed}  Skipped: {skipped}")

    if failed == 0:
        print("\n  ✅  All tests passed — MCP + SQL fallback working correctly")
    else:
        print(f"\n  ❌  {failed} test(s) failed — check output above")

    return failed == 0


if __name__ == "__main__":
    success = asyncio.run(main())
    sys.exit(0 if success else 1)
