"""
Supabase MCP Client — HTTP transport via Supabase Edge Function.

ARCHITECTURE:
  Python backend → httpx POST (JSON-RPC 2.0) → Supabase Edge Function (mcp)
                                                      ↓ service_role key
                                                   Postgres

BENEFITS over subprocess approach:
  - No subprocess → no ProactorEventLoop/SelectorEventLoop conflict on Windows
  - No Node.js/npx dependency at runtime
  - Stateless HTTP — survives backend restarts, no warmup needed
  - Deployed on Supabase — same region as the database

AUTH:
  - Edge Function deployed with --no-verify-jwt
  - Shared MCP_SECRET passed as Authorization: Bearer <secret>
  - service_role key lives only inside the Edge Function env (never in Python)
"""

import json
import logging
import re
from typing import Any, Optional

logger = logging.getLogger(__name__)

# Per-request timeout in seconds — fail fast so Tier 2 (RPC) can run within budget
MCP_QUERY_TIMEOUT = 8


class SupabaseMCPClient:
    """
    HTTP-based MCP client — calls the Supabase Edge Function instead of
    spawning an npx subprocess. No event loop registration needed.
    """

    def __init__(self):
        self._url: str = ""
        self._secret: str = ""
        self._available: bool = False
        self._tools_cache: Optional[list[dict]] = None

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    async def _ensure_configured(self) -> bool:
        """Load config and verify the Edge Function is reachable."""
        if self._available:
            return True
        return await self._connect()

    async def _ensure_started(self) -> bool:
        """Backward-compatible alias for older diagnostic tests."""
        return await self._ensure_configured()

    async def _connect(self) -> bool:
        """Ping the Edge Function. Returns True if reachable."""
        from app.config import settings
        import httpx

        url = settings.mcp_edge_function_url.strip().rstrip("/")
        secret = settings.mcp_secret.strip()

        if not url:
            logger.warning("[MCP] MCP_EDGE_FUNCTION_URL not set — MCP unavailable")
            return False

        self._url = url
        self._secret = secret

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(
                    self._url,
                    json={
                        "jsonrpc": "2.0",
                        "id": 0,
                        "method": "initialize",
                        "params": {
                            "protocolVersion": "2024-11-05",
                            "capabilities": {},
                            "clientInfo": {"name": "clinical-workflow", "version": "1.0"},
                        },
                    },
                    headers=self._headers(),
                )
                if resp.status_code == 200:
                    data = resp.json()
                    server_info = data.get("result", {}).get("serverInfo", {})
                    logger.info(
                        "[MCP] HTTP client connected to Edge Function: %s v%s",
                        server_info.get("name", "unknown"),
                        server_info.get("version", "?"),
                    )
                    self._available = True
                    return True
                else:
                    logger.warning(
                        "[MCP] Edge Function ping failed: HTTP %d — %s",
                        resp.status_code, resp.text[:200],
                    )
                    return False
        except Exception as e:
            logger.warning("[MCP] Edge Function unreachable: %s: %s", type(e).__name__, e)
            return False

    def _headers(self) -> dict:
        h = {"Content-Type": "application/json"}
        if self._secret:
            h["Authorization"] = f"Bearer {self._secret}"
        return h

    async def stop(self):
        """No-op for HTTP client — no subprocess to stop."""
        self._available = False
        self._tools_cache = None
        logger.info("[MCP] HTTP client stopped")

    # ── JSON-RPC over HTTP ────────────────────────────────────────────────────

    async def _post(self, method: str, params: dict, timeout: float = MCP_QUERY_TIMEOUT) -> dict:
        """Send one JSON-RPC request to the Edge Function."""
        import httpx

        if not self._url:
            raise RuntimeError("MCP Edge Function URL not configured")

        payload = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": method,
            "params": params,
        }
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(self._url, json=payload, headers=self._headers())

        if resp.status_code == 204:
            return {}  # notifications/initialized

        if resp.status_code != 200:
            raise RuntimeError(
                f"MCP Edge Function returned HTTP {resp.status_code}: {resp.text[:200]}"
            )

        data = resp.json()
        if "error" in data:
            raise RuntimeError(f"MCP RPC error: {data['error']}")
        return data.get("result", {})

    # ── Public API ────────────────────────────────────────────────────────────

    async def list_tools(self) -> list[dict]:
        """Return the list of tools the MCP Edge Function exposes."""
        if self._tools_cache is not None:
            return self._tools_cache
        if not await self._ensure_configured():
            return []
        try:
            result = await self._post("tools/list", {})
            tools = result.get("tools", [])
            self._tools_cache = tools
            logger.info("[MCP] Tools available: %s", [t.get("name") for t in tools])
            return tools
        except Exception as e:
            logger.warning("[MCP] list_tools failed: %s", e)
            return []

    async def call_tool(self, tool_name: str, arguments: dict) -> Any:
        """Call a specific MCP tool and return its result."""
        if not await self._ensure_configured():
            raise RuntimeError("MCP Edge Function unavailable")

        # Strip project_id — Edge Function doesn't need it
        arguments = {k: v for k, v in arguments.items() if k != "project_id"}

        try:
            result = await self._post("tools/call", {
                "name": tool_name,
                "arguments": arguments,
            })
        except Exception as e:
            # Mark as unavailable so next call re-checks
            self._available = False
            raise RuntimeError(f"MCP tool call failed: {e}") from e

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
        MCP query: LLM uses Edge Function tools to answer the query.
        Returns None on failure → QueryAgent falls back to SQL pipeline.
        """
        if not await self._ensure_configured():
            return None

        tools = await self.list_tools()
        if not tools:
            logger.warning("[MCP] No tools available from Edge Function")
            return None

        try:
            import asyncio
            return await asyncio.wait_for(
                self._run_agentic_loop(
                    nl_query, accessible_tables, schema_context,
                    user_role, tools, use_high_reasoning=False,
                ),
                timeout=MCP_QUERY_TIMEOUT,
            )
        except asyncio.TimeoutError:
            logger.warning("[MCP] Agentic loop timed out after %ds", MCP_QUERY_TIMEOUT)
            return None
        except Exception as e:
            logger.warning("[MCP] Agentic loop failed: %s: %s", type(e).__name__, e)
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
        """Core LLM agentic loop: LLM picks tools → calls Edge Function → synthesises answer."""
        from app.config import settings
        import httpx
        import openai

        # Groq (llama-3.3-70b-versatile) is preferred — native tool-calling, ~1-3s
        if settings.use_groq_for_sql and settings.groq_api_key:
            api_key  = settings.groq_api_key
            model    = settings.groq_sql_model   # llama-3.3-70b-versatile
            base_url = settings.groq_base_url
        elif use_high_reasoning:
            api_key  = settings.active_high_reasoning_api_key
            model    = settings.active_high_reasoning_model
            base_url = settings.active_high_reasoning_base_url
        else:
            api_key  = settings.active_low_reasoning_api_key
            model    = settings.active_low_reasoning_model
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
            "1. ALWAYS call execute_sql to answer the question — never answer from memory.\n"
            "2. Use execute_sql with SELECT queries ONLY — never INSERT/UPDATE/DELETE/DROP.\n"
            "3. CRITICAL: Only pass 'query' to execute_sql — no other parameters.\n"
            "   Correct: execute_sql({\"query\": \"SELECT ...\"})\n"
            "4. For 'how many' / 'count' / 'total' queries: use COUNT(*) with no LIMIT.\n"
            "5. For listing queries: add LIMIT 50.\n"
            "6. ID LOOKUPS vs FREE-TEXT SEARCH — this is critical:\n"
            "   • Structured IDs (patient_id, drug_id, policy_id, visit_id, claim_id,\n"
            "     any column ending in _id or _number): EXACT match = 'value' only.\n"
            "     NEVER use ILIKE for IDs — ILIKE '%P-1004%' matches P-10040, P-10041, etc.!\n"
            "   • Free-text fields (name, description, notes, diagnosis, status, drug_name):\n"
            "     use ILIKE '%value%' for case-insensitive search.\n"
            "7. BOOLEAN COLUMNS (type = boolean): NEVER use ILIKE or LIKE on boolean columns.\n"
            "   Use: column = true  OR  column = false\n"
            "   WRONG: is_available ILIKE '%true%'  ← runtime error!\n"
            "   For pharmacy availability: WHERE drug_name ILIKE '%X%' AND quantity_in_stock > 0\n"
            "8. NUMERIC COLUMNS: NEVER use ILIKE/LIKE. Use =, >, <, >=, <=.\n"
            "9. Use ONLY the exact column and table names from the schema above — never guess.\n"
            "10. After getting results, respond in clear, well-formatted **markdown**:\n"
            "   - Use **bold** for field labels: e.g. **Insurance Provider:** Aetna\n"
            "   - For multiple records, use a markdown table.\n"
            "   - Start with a 1-sentence summary of what was found.\n"
            "   - Never output raw JSON or SQL in your final answer.\n"
            "11. If the query mentions a patient ID (e.g., P-0446), always confirm it in your response.\n\n"
            "Always be concise and professional."
        )

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user",   "content": nl_query},
        ]

        max_iterations = 3
        last_tool_data: list[dict] = []
        last_tool_text: str = ""

        for iteration in range(max_iterations):
            # Force tool use on first iteration — prevents LLM from answering
            # from training knowledge without querying the database.
            # On subsequent iterations (synthesis), allow auto so the LLM can
            # produce a final natural-language answer.
            effective_tool_choice = "required" if (iteration == 0 and openai_tools) else "auto"

            response = await client.chat.completions.create(
                model=model,
                messages=messages,
                tools=openai_tools if openai_tools else None,
                tool_choice=effective_tool_choice if openai_tools else None,
                max_tokens=1024,
                temperature=0.1,
            )

            msg = response.choices[0].message

            if not msg.tool_calls:
                final_text = (msg.content or "").strip()
                explanation = final_text or last_tool_text[:300] or "Query completed."
                return {
                    "results":         last_tool_data,
                    "row_count":       len(last_tool_data),
                    "explanation":     explanation,
                    "path":            "mcp",
                    "model_used":      model,
                    "raw_tool_result": last_tool_text[:500],
                }

            # Append assistant tool-call message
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

                # Safety: strip project_id in case LLM still generates it
                args.pop("project_id", None)

                logger.info("[MCP] Tool call [iter %d]: %s(%s)",
                            iteration + 1, tool_name, str(args)[:120])

                try:
                    tool_result = await self.call_tool(tool_name, args)
                    result_text = (
                        json.dumps(tool_result)
                        if not isinstance(tool_result, str)
                        else tool_result
                    )
                    last_tool_text = result_text
                    last_tool_data = _parse_tool_result_to_rows(result_text)
                except Exception as e:
                    result_text = f"Tool error: {e}"
                    logger.warning("[MCP] Tool %s failed: %s", tool_name, e)

                messages.append({
                    "role":         "tool",
                    "tool_call_id": tool_call.id,
                    "content":      result_text,
                })

        logger.warning("[MCP] Agentic loop hit max iterations for: %s", nl_query[:60])
        if last_tool_data or last_tool_text:
            return {
                "results":     last_tool_data,
                "row_count":   len(last_tool_data),
                "explanation": last_tool_text[:400] or "Query completed.",
                "path":        "mcp",
                "model_used":  model,
            }
        return None


# ── Helpers ───────────────────────────────────────────────────────────────────

def _parse_tool_result_to_rows(tool_text: str) -> list[dict]:
    """Parse MCP tool result text into a list of row dicts."""
    if not tool_text:
        return []

    # Strip untrusted-data wrapper tags if present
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
    """Convert MCP tool definitions to OpenAI function-calling format. Read-only only."""
    READ_ONLY_TOOLS = {"query", "list_tables", "get_table", "execute_sql", "search"}
    result = []

    for tool in mcp_tools:
        name = tool.get("name", "")
        if any(w in name.lower() for w in [
            "insert", "update", "delete", "drop", "create", "alter",
            "apply_migration", "deploy", "merge", "reset", "rebase",
        ]):
            continue
        if name not in READ_ONLY_TOOLS and not any(
            r in name.lower() for r in ["get", "list", "query", "search", "fetch", "read", "select"]
        ):
            continue

        input_schema = _strip_project_id_from_schema(
            tool.get("inputSchema", {"type": "object", "properties": {}})
        )
        result.append({
            "type": "function",
            "function": {
                "name":        name,
                "description": tool.get("description", f"Call {name}"),
                "parameters":  input_schema,
            },
        })
    return result


def _strip_project_id_from_schema(schema: dict) -> dict:
    """Remove project_id from JSON schema so LLM never generates it."""
    schema = dict(schema)
    props = schema.get("properties", {})
    if "project_id" in props:
        schema["properties"] = {k: v for k, v in props.items() if k != "project_id"}
    required = schema.get("required", [])
    if "project_id" in required:
        schema["required"] = [r for r in required if r != "project_id"]
    return schema


# ── Singleton ─────────────────────────────────────────────────────────────────

_mcp_client: Optional[SupabaseMCPClient] = None


def get_mcp_client() -> SupabaseMCPClient:
    global _mcp_client
    if _mcp_client is None:
        _mcp_client = SupabaseMCPClient()
    return _mcp_client


# Legacy stubs kept for compatibility with main.py lifespan
def set_main_loop(loop) -> None:
    """No-op: HTTP client doesn't need event loop registration."""
    pass


def get_main_loop():
    """No-op: HTTP client doesn't use event loop directly."""
    return None


async def startup_mcp_client() -> None:
    """Call from FastAPI lifespan — verifies Edge Function connectivity."""
    client = get_mcp_client()
    ok = await client._connect()
    if ok:
        logger.info("[MCP] HTTP client ready — Edge Function connected")
    else:
        logger.warning("[MCP] Edge Function unreachable at startup — SQL fallback will be used")


async def shutdown_mcp_client() -> None:
    """Call from FastAPI lifespan on shutdown."""
    global _mcp_client
    if _mcp_client is not None:
        await _mcp_client.stop()
        _mcp_client = None
