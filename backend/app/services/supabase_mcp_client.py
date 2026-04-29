"""
Supabase MCP Client — talks to the official Supabase MCP server via subprocess.

PRIMARY PATH for QueryAgent:
  Natural language → LLM picks MCP tool (execute_sql) → MCP server → Postgres

ROBUSTNESS FEATURES:
  - Auto-restart: if the subprocess dies or times out, a new one is spawned
  - Health check: before each query, verify the process is alive
  - Per-query timeout: 60s hard limit, then restart + retry once
  - Graceful fallback: if MCP is unavailable, QueryAgent falls back to SQL

Requirements:
  - Node.js / npx installed
  - SUPABASE_ACCESS_TOKEN set in .env (Personal Access Token from supabase.com/dashboard/account/tokens)
  - SUPABASE_PROJECT_ID set in .env
"""

import asyncio
import json
import logging
import os
import re
from typing import Any, Optional

logger = logging.getLogger(__name__)

# Per-query timeout in seconds. If exceeded, the MCP process is killed and
# restarted, then the query is retried once before giving up.
MCP_QUERY_TIMEOUT = 60


class SupabaseMCPClient:
    """
    Async client wrapping the Supabase MCP server subprocess.

    One process is kept alive for the lifetime of the backend.
    On timeout or crash it is automatically restarted.
    """

    def __init__(self):
        self._proc: Optional[asyncio.subprocess.Process] = None
        self._lock = asyncio.Lock()
        self._req_id = 0
        self._initialized = False

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    def _is_alive(self) -> bool:
        """Return True if the subprocess is running."""
        return self._proc is not None and self._proc.returncode is None

    async def _start(self) -> bool:
        """Start the MCP server subprocess. Returns True on success."""
        from app.config import settings
        import shutil

        access_token = (
            settings.supabase_access_token
            or os.environ.get("SUPABASE_ACCESS_TOKEN", "")
        )
        if not access_token:
            logger.warning(
                "SUPABASE_ACCESS_TOKEN not set — MCP unavailable. "
                "Get a PAT from https://supabase.com/dashboard/account/tokens"
            )
            return False

        if not settings.supabase_project_id:
            logger.warning("SUPABASE_PROJECT_ID not set — MCP unavailable")
            return False

        npx_cmd = shutil.which("npx") or shutil.which("npx.cmd") or "npx"

        env = {**os.environ}
        db_url = settings.supabase_db_url or os.environ.get("SUPABASE_DB_URL", "")
        if db_url:
            env["SUPABASE_DB_URL"] = db_url
            env["DATABASE_URL"] = db_url

        try:
            self._proc = await asyncio.create_subprocess_exec(
                npx_cmd, "-y", "@supabase/mcp-server-supabase@latest",
                "--project-ref", settings.supabase_project_id,
                "--access-token", access_token,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=env,
            )
            logger.info("Supabase MCP server started (pid=%s)", self._proc.pid)

            # MCP initialize handshake
            await self._send_request_raw("initialize", {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "clinical-workflow", "version": "1.0"},
            })
            self._initialized = True
            return True

        except FileNotFoundError:
            logger.warning("npx not found — MCP unavailable. Install Node.js.")
            return False
        except Exception as e:
            logger.warning("Failed to start MCP server: %s", e)
            return False

    async def _ensure_started(self) -> bool:
        """Start the server if not running. Thread-safe."""
        async with self._lock:
            if self._is_alive():
                return True
            self._initialized = False
            return await self._start()

    async def _restart(self) -> bool:
        """Kill the current process and start a fresh one."""
        logger.warning("Restarting MCP server...")
        if self._proc and self._proc.returncode is None:
            try:
                self._proc.kill()
                await asyncio.wait_for(self._proc.wait(), timeout=5)
            except Exception:
                pass
        self._proc = None
        self._initialized = False
        return await self._start()

    async def stop(self):
        """Terminate the MCP server subprocess."""
        if self._proc and self._proc.returncode is None:
            self._proc.terminate()
            try:
                await asyncio.wait_for(self._proc.wait(), timeout=5)
            except asyncio.TimeoutError:
                self._proc.kill()
            logger.info("Supabase MCP server stopped")

    # ── JSON-RPC transport ────────────────────────────────────────────────────

    async def _send_request_raw(self, method: str, params: dict) -> dict:
        """Send a JSON-RPC request and read the response. No timeout."""
        if not self._proc:
            raise RuntimeError("MCP server not started")

        self._req_id += 1
        payload = {
            "jsonrpc": "2.0",
            "id": self._req_id,
            "method": method,
            "params": params,
        }
        line = json.dumps(payload) + "\n"
        self._proc.stdin.write(line.encode())
        await self._proc.stdin.drain()

        raw = await self._proc.stdout.readline()
        if not raw:
            raise RuntimeError("MCP server closed stdout unexpectedly")

        response = json.loads(raw.decode())
        if "error" in response:
            raise RuntimeError(f"MCP error: {response['error']}")
        return response.get("result", {})

    async def _send_request(self, method: str, params: dict, timeout: float = MCP_QUERY_TIMEOUT) -> dict:
        """Send a JSON-RPC request with a timeout. Raises asyncio.TimeoutError on timeout."""
        return await asyncio.wait_for(
            self._send_request_raw(method, params),
            timeout=timeout,
        )

    # ── Public API ────────────────────────────────────────────────────────────

    async def list_tools(self) -> list[dict]:
        """Return the list of tools the MCP server exposes."""
        if not await self._ensure_started():
            return []
        try:
            result = await self._send_request("tools/list", {})
            return result.get("tools", [])
        except Exception as e:
            logger.warning("MCP list_tools failed: %s", e)
            return []

    async def call_tool(self, tool_name: str, arguments: dict) -> Any:
        """
        Call a specific MCP tool and return its result.
        On timeout: restart the server and retry once.
        """
        if not await self._ensure_started():
            raise RuntimeError("MCP server unavailable")

        try:
            return await self._call_tool_once(tool_name, arguments)
        except asyncio.TimeoutError:
            logger.warning("MCP tool call timed out — restarting server and retrying")
            restarted = await self._restart()
            if not restarted:
                raise RuntimeError("MCP server failed to restart after timeout")
            return await self._call_tool_once(tool_name, arguments)

    async def _call_tool_once(self, tool_name: str, arguments: dict) -> Any:
        """Single attempt to call an MCP tool."""
        result = await self._send_request("tools/call", {
            "name": tool_name,
            "arguments": arguments,
        })

        content = result.get("content", [])
        if content and isinstance(content, list):
            text_blocks = [c["text"] for c in content if c.get("type") == "text"]
            combined = "\n".join(text_blocks)
            try:
                return json.loads(combined)
            except json.JSONDecodeError:
                return combined
        return result

    async def natural_language_query(
        self,
        nl_query: str,
        accessible_tables: list[str],
        schema_context: str,
        user_role: str,
    ) -> Optional[dict]:
        """
        Use the LLM + MCP tools to answer a natural language query.

        On timeout: MCP server is restarted and the query is retried once.
        Returns None only if MCP is completely unavailable.
        """
        if not await self._ensure_started():
            return None

        tools = await self.list_tools()
        if not tools:
            return None

        try:
            return await asyncio.wait_for(
                self._run_agentic_loop(nl_query, accessible_tables, schema_context, user_role, tools),
                timeout=MCP_QUERY_TIMEOUT,
            )
        except asyncio.TimeoutError:
            logger.warning("MCP agentic loop timed out — restarting and retrying once")
            restarted = await self._restart()
            if not restarted:
                logger.error("MCP server failed to restart — giving up")
                return None
            # Refresh tools after restart
            tools = await self.list_tools()
            if not tools:
                return None
            try:
                return await asyncio.wait_for(
                    self._run_agentic_loop(nl_query, accessible_tables, schema_context, user_role, tools),
                    timeout=MCP_QUERY_TIMEOUT,
                )
            except Exception as e:
                logger.error("MCP retry also failed: %s", e)
                return None
        except Exception as e:
            logger.warning("MCP agentic loop failed: %s", e)
            return None

    async def _run_agentic_loop(
        self,
        nl_query: str,
        accessible_tables: list[str],
        schema_context: str,
        user_role: str,
        tools: list[dict],
    ) -> Optional[dict]:
        """
        Core agentic loop: LLM picks MCP tools until it has an answer.
        Uses Gemini Flash (fast + cheap) for tool-calling decisions.
        """
        from app.config import settings
        import httpx
        import openai

        http_client = httpx.AsyncClient(timeout=55.0)
        client = openai.AsyncOpenAI(
            api_key=settings.low_reasoning_api_key,
            base_url=settings.openrouter_base_url,
            http_client=http_client,
        )
        model = settings.low_reasoning_model

        openai_tools = _mcp_tools_to_openai(tools, accessible_tables)

        system_prompt = (
            "You are a hospital database assistant. "
            "Use the provided tools to answer the user's question. "
            "Only query tables the user has access to. "
            f"Accessible tables: {', '.join(accessible_tables)}.\n\n"
            f"Database schema:\n{schema_context}\n\n"
            "WORKFLOW:\n"
            "1. Use execute_sql to run a SELECT query against the database.\n"
            "2. The execute_sql tool accepts a 'query' parameter with a SQL string.\n"
            "3. Only use SELECT queries — never INSERT, UPDATE, DELETE, DROP.\n"
            "4. Always add LIMIT 50 to SELECT queries unless doing COUNT/aggregation.\n"
            "5. Use the exact table names from the schema above.\n\n"
            "IMPORTANT: Only use SELECT operations. Never modify data."
        )

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": nl_query},
        ]

        max_iterations = 5
        for _ in range(max_iterations):
            response = await client.chat.completions.create(
                model=model,
                messages=messages,
                tools=openai_tools if openai_tools else None,
                tool_choice="auto" if openai_tools else None,
                max_tokens=512,
                temperature=0.1,
            )

            msg = response.choices[0].message

            if not msg.tool_calls:
                # LLM has a final answer — extract data from last tool response
                last_tool_data = []
                last_tool_text = ""
                for m in reversed(messages):
                    if m.get("role") == "tool":
                        last_tool_text = m.get("content", "")
                        last_tool_data = _parse_tool_result_to_rows(last_tool_text)
                        break

                return {
                    "results": last_tool_data,
                    "row_count": len(last_tool_data),
                    "explanation": msg.content or last_tool_text[:200] or "Query completed.",
                    "path": "mcp",
                    "raw_tool_result": last_tool_text[:500],
                }

            # Execute tool calls
            messages.append({
                "role": "assistant",
                "content": msg.content,
                "tool_calls": [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {"name": tc.function.name, "arguments": tc.function.arguments},
                    }
                    for tc in msg.tool_calls
                ],
            })

            for tool_call in msg.tool_calls:
                tool_name = tool_call.function.name
                try:
                    args = json.loads(tool_call.function.arguments)
                except json.JSONDecodeError:
                    args = {}

                logger.info("MCP tool call: %s(%s)", tool_name, str(args)[:100])

                try:
                    tool_result = await self._call_tool_once(tool_name, args)
                    result_text = (
                        json.dumps(tool_result)
                        if not isinstance(tool_result, str)
                        else tool_result
                    )
                except Exception as e:
                    result_text = f"Tool error: {e}"
                    logger.warning("MCP tool %s failed: %s", tool_name, e)

                messages.append({
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "content": result_text,
                })

        logger.warning("MCP agentic loop hit max iterations for: %s", nl_query[:60])
        return None


# ── Helpers ───────────────────────────────────────────────────────────────────

def _parse_tool_result_to_rows(tool_text: str) -> list[dict]:
    """
    Parse the text returned by an MCP tool call into a list of row dicts.

    The Supabase MCP server wraps results in an untrusted-data block:
      <untrusted-data-...>[{"count":200}]</untrusted-data-...>
    or returns plain JSON arrays.
    """
    if not tool_text:
        return []

    # Extract content from untrusted-data tags
    tag_match = re.search(
        r'<untrusted-data-[^>]+>(.*?)</untrusted-data-[^>]+>',
        tool_text, re.DOTALL
    )
    if tag_match:
        tool_text = tag_match.group(1).strip()

    try:
        parsed = json.loads(tool_text)
        if isinstance(parsed, list):
            return parsed
        if isinstance(parsed, dict):
            for key in ("result", "rows", "data", "records"):
                if key in parsed and isinstance(parsed[key], list):
                    return parsed[key]
            return [parsed]
    except (json.JSONDecodeError, ValueError):
        pass

    return []


def _mcp_tools_to_openai(mcp_tools: list[dict], accessible_tables: list[str]) -> list[dict]:
    """
    Convert MCP tool definitions to OpenAI function-calling format.
    Only exposes read-only tools.
    """
    READ_ONLY_TOOLS = {"query", "list_tables", "get_table", "execute_sql", "search"}
    result = []

    for tool in mcp_tools:
        name = tool.get("name", "")
        if any(w in name.lower() for w in ["insert", "update", "delete", "drop", "create", "alter",
                                             "apply_migration", "deploy", "merge", "reset", "rebase"]):
            continue
        if name not in READ_ONLY_TOOLS and not any(
            r in name.lower() for r in ["get", "list", "query", "search", "fetch", "read", "select"]
        ):
            continue

        result.append({
            "type": "function",
            "function": {
                "name": name,
                "description": tool.get("description", f"Call {name}"),
                "parameters": tool.get("inputSchema", {"type": "object", "properties": {}}),
            },
        })

    return result


# ── Singleton ─────────────────────────────────────────────────────────────────

_mcp_client: Optional[SupabaseMCPClient] = None


def get_mcp_client() -> SupabaseMCPClient:
    global _mcp_client
    if _mcp_client is None:
        _mcp_client = SupabaseMCPClient()
    return _mcp_client
