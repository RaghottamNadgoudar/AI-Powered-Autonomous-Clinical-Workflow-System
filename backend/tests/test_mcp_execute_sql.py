"""
Diagnostic test — call execute_sql directly via MCP to see the exact error.
Run from backend/ directory:
    python tests/test_mcp_execute_sql.py
"""
import asyncio, sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

async def main():
    from app.services.supabase_mcp_client import SupabaseMCPClient
    client = SupabaseMCPClient()

    print("Starting MCP server...")
    ok = await client._ensure_started()
    if not ok:
        print("FAILED: MCP server did not start")
        return

    print("MCP server started\n")

    # 1. list_tables — should always work (uses Management API)
    print("=== list_tables ===")
    try:
        result = await client.call_tool("list_tables", {"schemas": ["public"]})
        print("SUCCESS:", str(result)[:300])
    except Exception as e:
        print("ERROR:", e)

    print()

    # 2. execute_sql — this is the one that fails
    print("=== execute_sql ===")
    try:
        result = await client.call_tool("execute_sql", {
            "query": "SELECT COUNT(*) FROM icubeds"
        })
        print("SUCCESS:", str(result)[:300])
    except Exception as e:
        print("ERROR:", e)

    print()

    # 3. Try with 'sql' key instead of 'query' (some versions differ)
    print("=== execute_sql (key='sql') ===")
    try:
        result = await client.call_tool("execute_sql", {
            "sql": "SELECT COUNT(*) FROM icubeds"
        })
        print("SUCCESS:", str(result)[:300])
    except Exception as e:
        print("ERROR:", e)

    await client.stop()

asyncio.run(main())
