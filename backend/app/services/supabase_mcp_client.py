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

# Per-query timeout in seconds. Kept short so MCP fails fast and SQL fallback
# runs well within the 120s frontend timeout.
MCP_QUERY_TIMEOUT = 15

# ── Main event loop registry ──────────────────────────────────────────────────
# Uvicorn's ProactorEventLoop is captured at startup and stored here.
# All MCP subprocess work is scheduled on THIS loop to avoid the Windows IOCP
# conflict that occurs when a ThreadPoolExecutor thread creates a second
# ProactorEventLoop while uvicorn's loop is already running.
_main_loop: Optional["asyncio.AbstractEventLoop"] = None


def set_main_loop(loop: "asyncio.AbstractEventLoop") -> None:
    """Called once during app startup to register uvicorn's event loop."""
    global _main_loop
    _main_loop = loop
    logger.info("[MCP] Main event loop registered: %s", type(loop).__name__)


def get_main_loop() -> Optional["asyncio.AbstractEventLoop"]:
    """Return the registered main loop, or None if not yet set."""
    return _main_loop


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

            # MCP initialize handshake — with timeout so we don't hang on startup
            try:
                await asyncio.wait_for(
                    self._send_request_raw("initialize", {
                        "protocolVersion": "2024-11-05",
                        "capabilities": {},
                        "clientInfo": {"name": "clinical-workflow", "version": "1.0"},
                    }),
                    timeout=10,
                )
                self._initialized = True
                return True
            except asyncio.TimeoutError:
                # Read stderr for diagnostics
                try:
                    stderr_data = await asyncio.wait_for(
                        self._proc.stderr.read(2048), timeout=2
                    )
                    logger.warning("MCP handshake timed out. stderr: %s", stderr_data.decode(errors="replace")[:500])
                except Exception:
                    logger.warning("MCP handshake timed out (no stderr)")
                if self._proc.returncode is None:
                    self._proc.kill()
                return False
            except RuntimeError as e:
                # Handshake failed — read stderr for root cause
                try:
                    stderr_data = await asyncio.wait_for(
                        self._proc.stderr.read(2048), timeout=2
                    )
                    err_text = stderr_data.decode(errors="replace").strip()
                    logger.warning("MCP handshake failed: %s | stderr: %s", e, err_text[:300])
                except Exception:
                    logger.warning("MCP handshake failed: %s", e)
                return False

        except FileNotFoundError:
            logger.warning("npx not found — MCP unavailable. Install Node.js.")
            return False
        except Exception as e:
            logger.warning("Failed to start MCP server: %s", e or type(e).__name__)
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
        MCP query with 3-attempt strategy before SQL fallback:
          Attempt 1 — Gemini Flash  (fast, cheap)
          Attempt 2 — Gemini Flash  (after MCP server restart)
          Attempt 3 — DeepSeek-R1  (high-reasoning escalation)
          → returns None → QueryAgent falls back to SQL pipeline
        """
        if not await self._ensure_started():
            return None

        tools = await self.list_tools()
        if not tools:
            return None

        # ── Single attempt: Gemini Flash (fast, cheap) ────────────────────
        # We do ONE attempt only. If it times out (15s) we fall back to SQL immediately.
        # Previously 3 attempts × 60s each = up to 180s which exceeded the 120s frontend timeout.
        result = await self._try_mcp_attempt(
            nl_query, accessible_tables, schema_context, user_role,
            tools, use_high_reasoning=False, attempt_num=1,
        )
        if result is not None:
            return result

        logger.warning("MCP single attempt failed — falling back to SQL pipeline")
        return None

    async def _try_mcp_attempt(
        self,
        nl_query: str,
        accessible_tables: list[str],
        schema_context: str,
        user_role: str,
        tools: list[dict],
        use_high_reasoning: bool,
        attempt_num: int,
    ) -> Optional[dict]:
        """Run one agentic loop attempt. Returns result dict or None on failure."""
        model_label = "DeepSeek-R1" if use_high_reasoning else "Gemini Flash"
        logger.info("MCP attempt %d using %s", attempt_num, model_label)
        try:
            return await asyncio.wait_for(
                self._run_agentic_loop(
                    nl_query, accessible_tables, schema_context,
                    user_role, tools, use_high_reasoning=use_high_reasoning,
                ),
                timeout=MCP_QUERY_TIMEOUT,
            )
        except asyncio.TimeoutError:
            logger.warning("MCP attempt %d (%s) timed out", attempt_num, model_label)
            return None
        except Exception as e:
            logger.warning("MCP attempt %d (%s) failed: %s", attempt_num, model_label, e)
            return None

    async def _run_agentic_loop(
        self,
        nl_query: str,
        accessible_tables: list[str],
        schema_context: str,
        user_role: str,
        tools: list[dict],
        use_high_reasoning: bool = False,
    ) -> Optional[dict]:
        """
        Core agentic loop: LLM picks MCP tools until it has a final answer.

        use_high_reasoning=False → Gemini Flash (fast, cheap, default)
        use_high_reasoning=True  → DeepSeek-R1 (escalation, better reasoning)
        """
        from app.config import settings
        import httpx
        import openai

        if use_high_reasoning:
            api_key = settings.active_high_reasoning_api_key
            model   = settings.active_high_reasoning_model
            base_url = settings.active_high_reasoning_base_url
        else:
            api_key = settings.active_low_reasoning_api_key
            model   = settings.active_low_reasoning_model
            base_url = settings.active_low_reasoning_base_url

        http_client = httpx.AsyncClient(timeout=12.0)
        client = openai.AsyncOpenAI(
            api_key=api_key,
            base_url=base_url,
            http_client=http_client,
        )

        openai_tools = _mcp_tools_to_openai(tools, accessible_tables)

        system_prompt = (
            "You are a hospital AI assistant helping clinical staff access patient and "
            "operational data. Use the provided database tools to look up information "
            "and answer the user's question accurately.\n\n"
            f"Accessible tables: {', '.join(accessible_tables)}\n\n"
            f"Database schema:\n{schema_context}\n\n"
            "RULES:\n"
            "1. Use execute_sql with SELECT queries ONLY — never INSERT/UPDATE/DELETE/DROP.\n"
            "2. For 'how many' / 'count' / 'total' / 'number of' queries:\n"
            "   - Use COUNT(*) or COUNT(column_name) to get exact counts\n"
            "   - Do NOT use LIMIT - we need the full count\n"
            "   - Example: 'How many beds are vacant?' → SELECT COUNT(*) as total FROM icubeds WHERE status ILIKE '%available%'\n"
            "3. For listing/showing data queries:\n"
            "   - Add LIMIT 50 to prevent overwhelming results\n"
            "   - Example: 'Show me vacant beds' → SELECT * FROM icubeds WHERE status ILIKE '%available%' LIMIT 50\n"
            "4. Use exact column and table names from the schema above.\n"
            "5. After getting database results, respond in clear, friendly PROSE — "
            "NOT raw JSON or SQL.\n"
            "6. CRITICAL: If the query asks about a specific patient ID (e.g., P-0446), "
            "ALWAYS include that exact patient ID in your response to confirm you're "
            "talking about the correct patient.\n\n"
            "STATUS FIELD MATCHING (CRITICAL):\n"
            "- ALWAYS use ILIKE (case-insensitive) for status field comparisons\n"
            "- Handle common synonyms:\n"
            "  * 'vacant', 'free', 'empty' → status ILIKE '%available%'\n"
            "  * 'occupied', 'in use', 'taken' → status ILIKE '%occupied%'\n"
            "  * 'maintenance', 'repair', 'cleaning' → status ILIKE '%maintenance%' OR status ILIKE '%cleaning%'\n"
            "- Examples:\n"
            "  * 'How many beds are vacant?' → SELECT COUNT(*) as total FROM icubeds WHERE status ILIKE '%available%'\n"
            "  * 'Show available beds' → SELECT * FROM icubeds WHERE status ILIKE '%available%' LIMIT 50\n"
            "  * 'Beds under maintenance' → SELECT * FROM icubeds WHERE (status ILIKE '%maintenance%' OR status ILIKE '%cleaning%') LIMIT 50\n\n"
            "SPECIAL RULE FOR 'ATTENDING PHYSICIAN' QUERIES:\n"
            "- When asked 'who is the attending physician for patient X', retrieve ALL visits\n"
            "- Add ORDER BY with datetime column DESC to show most recent first\n"
            "- Example SQL: SELECT * FROM er WHERE patient_id = 'P-0381' ORDER BY admitted_at DESC LIMIT 50\n"
            "- If patient has MULTIPLE visits with DIFFERENT physicians, respond conversationally:\n"
            "  'Patient P-0381 has 2 ER visits on record.\n"
            "  📋 Most recent attending physician: Dr. Patel\n"
            "  📚 Previous visits: Dr. Davis\n"
            "  Would you like to see details of all visits?'\n"
            "- If patient has only ONE visit, respond normally:\n"
            "  'The attending physician for patient P-0381 is Dr. Patel.'\n\n"
            "RESPONSE FORMAT EXAMPLE:\n"
            "'The attending physician for patient P-0446 in the ER is Dr. Johnson. "
            "Patient P-0446 arrived on 2025-08-24 with a chief complaint of Dizziness, "
            "diagnosed with Sepsis unspecified and was subsequently discharged.'\n\n"
            "Always include all relevant fields from the result. Be concise and professional."
        )

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user",   "content": nl_query},
        ]

        max_iterations = 3
        last_tool_data: list[dict] = []
        last_tool_text: str = ""

        for iteration in range(max_iterations):
            response = await client.chat.completions.create(
                model=model,
                messages=messages,
                tools=openai_tools if openai_tools else None,
                tool_choice="auto" if openai_tools else None,
                max_tokens=1024,
                temperature=0.1,
            )

            msg = response.choices[0].message

            if not msg.tool_calls:
                # LLM has synthesised a final answer — use it directly
                final_text = (msg.content or "").strip()

                # If the LLM gave a human-friendly answer, surface it
                # as the explanation; otherwise fall back to raw tool result
                explanation = final_text or last_tool_text[:300] or "Query completed."

                return {
                    "results":          last_tool_data,
                    "row_count":        len(last_tool_data),
                    "explanation":      explanation,
                    "path":             "mcp",
                    "model_used":       model,
                    "raw_tool_result":  last_tool_text[:500],
                }

            # ── Execute tool calls ────────────────────────────────────────
            messages.append({
                "role": "assistant",
                "content": msg.content,
                "tool_calls": [
                    {
                        "id":   tc.id,
                        "type": "function",
                        "function": {
                            "name":      tc.function.name,
                            "arguments": tc.function.arguments,
                        },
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

                logger.info("MCP tool call [iter %d]: %s(%s)",
                            iteration + 1, tool_name, str(args)[:120])

                try:
                    tool_result = await self._call_tool_once(tool_name, args)
                    result_text = (
                        json.dumps(tool_result)
                        if not isinstance(tool_result, str)
                        else tool_result
                    )
                    # Cache the latest successful tool result
                    last_tool_text = result_text
                    last_tool_data = _parse_tool_result_to_rows(result_text)
                except Exception as e:
                    result_text = f"Tool error: {e}"
                    logger.warning("MCP tool %s failed: %s", tool_name, e)

                messages.append({
                    "role":         "tool",
                    "tool_call_id": tool_call.id,
                    "content":      result_text,
                })

        logger.warning("MCP agentic loop hit max iterations for: %s", nl_query[:60])
        # Return whatever we gathered even at max iterations
        if last_tool_data or last_tool_text:
            return {
                "results":     last_tool_data,
                "row_count":   len(last_tool_data),
                "explanation": last_tool_text[:400] or "Query completed (max iterations reached).",
                "path":        "mcp",
                "model_used":  model,
            }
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
