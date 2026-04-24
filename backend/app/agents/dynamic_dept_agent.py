"""
DynamicDeptAgent — auto-generated agent for hospital-defined departments.

Created at runtime when the Board registers a department during the
initial configuration phase. Unlike hardcoded agents (ICU, Pharmacy...),
this agent discovers its capabilities dynamically from the department_tables
registry in Supabase.

Capabilities:
  - Query any table registered under its department
  - Summarize table contents for the orchestrator
  - Report record counts and basic KPIs from its tables
  - Accept new table registrations when more CSVs are uploaded

Design note: Builtin departments (ICU, Pharmacy, etc.) can ALSO be wrapped
in a DynamicDeptAgent if the hospital doesn't upload data for them, giving
consistent behavior across all departments.
"""

import logging
from app.agents.base_agent import BaseAgent

logger = logging.getLogger(__name__)


class DynamicDeptAgent(BaseAgent):
    """
    Auto-generated departmental agent.

    Knows which Supabase tables belong to it via the department_tables
    registry. Reloads its table list from DB whenever new CSVs are uploaded.
    """

    def __init__(self, dept_slug: str, dept_display_name: str, tables: list[str]):
        super().__init__(department=dept_slug, name=f"{dept_display_name} Agent")
        self._display_name = dept_display_name
        self._tables: list[str] = list(tables)

    # ── Table Management ───────────────────────────────────────────────────────

    def reload_tables(self) -> None:
        """Reload table list from department_tables registry in Supabase."""
        try:
            from app.services.supabase_client import get_supabase
            sb = get_supabase()
            res = (
                sb.table("department_tables")
                .select("table_name")
                .eq("department_slug", self.department)
                .execute()
            )
            self._tables = [r["table_name"] for r in (res.data or [])]
            logger.info(f"{self.name}: reloaded {len(self._tables)} table(s)")
        except Exception as e:
            logger.warning(f"{self.name}: reload_tables failed: {e}")

    # ── Handle ─────────────────────────────────────────────────────────────────

    def handle(self, task: dict) -> dict:
        action = task.get("action", "").lower().strip()
        context = task.get("context", {})

        # Make sure we have latest tables
        if not self._tables:
            self.reload_tables()

        if not self._tables:
            return self._success(
                {"department": self.department, "tables": []},
                f"{self._display_name} Agent is operational but has no data tables yet. "
                f"Upload CSV data in the setup wizard to enable data queries.",
            )

        if any(kw in action for kw in ["status", "overview", "summary"]):
            return self._summary()

        elif any(kw in action for kw in ["list tables", "what tables", "available data"]):
            return self._list_tables()

        elif any(kw in action for kw in ["query", "fetch", "get", "show", "select"]):
            table = context.get("table") or self._guess_table(action)
            return self._query_table(table, context)

        elif any(kw in action for kw in ["count", "how many", "total"]):
            table = context.get("table") or self._guess_table(action)
            return self._count_table(table)

        else:
            return self._success(
                {
                    "department": self.department,
                    "tables": self._tables,
                    "hint": "Actions: status, list tables, query <table>, count <table>",
                },
                f"{self._display_name} Agent ready. Available data: {', '.join(self._tables)}",
            )

    # ── Actions ────────────────────────────────────────────────────────────────

    def _summary(self) -> dict:
        """Return a high-level summary of all tables in this department."""
        try:
            from app.services.supabase_client import get_supabase
            sb = get_supabase()
            summary = []
            for tbl in self._tables:
                try:
                    res = sb.table(tbl).select("*", count="exact").limit(1).execute()
                    count = res.count if res.count is not None else len(res.data or [])
                    summary.append({"table": tbl, "record_count": count})
                except Exception as e:
                    summary.append({"table": tbl, "error": str(e)})

            return self._success(
                {"department": self.department, "tables": summary},
                f"{self._display_name} Department summary: {len(self._tables)} table(s) with data.",
            )
        except Exception as e:
            return self._error(f"Summary failed: {e}")

    def _list_tables(self) -> dict:
        """List registered tables for this department."""
        try:
            from app.services.supabase_client import get_supabase
            sb = get_supabase()
            res = (
                sb.table("department_tables")
                .select("table_name, csv_source, row_count, created_at")
                .eq("department_slug", self.department)
                .execute()
            )
            return self._success(
                {"tables": res.data or [], "count": len(res.data or [])},
                f"{self._display_name} has {len(res.data or [])} registered data table(s).",
            )
        except Exception as e:
            return self._error(f"Failed to list tables: {e}")

    def _query_table(self, table_name: str | None, context: dict) -> dict:
        """Query rows from a specific department table."""
        if not table_name:
            return self._success(
                {"available_tables": self._tables},
                f"Please specify a table. Available: {', '.join(self._tables)}",
            )
        if table_name not in self._tables:
            return self._error(
                f"Table '{table_name}' is not registered for {self._display_name}. "
                f"Available: {', '.join(self._tables)}"
            )
        try:
            from app.services.supabase_client import get_supabase
            sb = get_supabase()
            limit = int(context.get("limit", 50))
            filters = context.get("filters", {})
            query = sb.table(table_name).select("*").limit(limit)
            for col, val in filters.items():
                query = query.eq(col, val)
            res = query.execute()
            return self._success(
                {"table": table_name, "rows": res.data, "count": len(res.data)},
                f"Query on {table_name}: {len(res.data)} row(s) returned.",
            )
        except Exception as e:
            return self._error(f"Query on '{table_name}' failed: {e}")

    def _count_table(self, table_name: str | None) -> dict:
        """Return record count for a specific table."""
        if not table_name and self._tables:
            table_name = self._tables[0]
        if not table_name:
            return self._error("No table specified and no tables registered.")
        try:
            from app.services.supabase_client import get_supabase
            sb = get_supabase()
            res = sb.table(table_name).select("*", count="exact").limit(1).execute()
            count = res.count if res.count is not None else len(res.data or [])
            return self._success(
                {"table": table_name, "record_count": count},
                f"{table_name} has {count} record(s).",
            )
        except Exception as e:
            return self._error(f"Count failed for '{table_name}': {e}")

    # ── Helpers ────────────────────────────────────────────────────────────────

    def _guess_table(self, action: str) -> str | None:
        """Try to find a table name mentioned in the action string."""
        action_lower = action.lower()
        for tbl in self._tables:
            if tbl in action_lower or tbl.replace("_", " ") in action_lower:
                return tbl
        return None


def load_dynamic_dept_agents() -> list[str]:
    """
    Load all registered departments from Supabase at startup and spawn
    DynamicDeptAgent instances for any that don't have a builtin agent.
    Returns list of department slugs that were loaded.
    """
    loaded = []
    try:
        from app.services.supabase_client import get_supabase
        from app.core.orchestrator.dispatcher import get_agent, register_agent
        from app.services.csv_importer import _refresh_dept_agent_tables  # noqa

        sb = get_supabase()
        depts = sb.table("departments").select("slug, display_name, agent_type").eq("is_active", True).execute()

        for row in (depts.data or []):
            slug = row["slug"]
            display = row["display_name"]

            # Skip if a builtin agent is already registered
            if get_agent(slug):
                continue

            # Fetch tables for this dept
            tbl_res = (
                sb.table("department_tables")
                .select("table_name")
                .eq("department_slug", slug)
                .execute()
            )
            tables = [r["table_name"] for r in (tbl_res.data or [])]

            agent = DynamicDeptAgent(dept_slug=slug, dept_display_name=display, tables=tables)
            register_agent(slug, agent)
            loaded.append(slug)
            logger.info(f"DynamicDeptAgent loaded at startup: {slug} ({len(tables)} tables)")

    except Exception as e:
        logger.warning(f"Could not load dynamic dept agents from DB: {e}")

    return loaded
