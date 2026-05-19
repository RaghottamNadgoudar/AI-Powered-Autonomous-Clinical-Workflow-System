"""
CSV Importer — streams CSV data into Supabase as new tables.

Design:
  - Uses httpx to call Supabase's Management SQL API directly (bypasses PostgREST
    schema cache completely — no more PGRST202/PGRST204 errors).
  - Column namespacing: `id` in icu_beds.csv becomes `icu_beds_id`.
  - Streaming inserts in configurable chunks (default 200 rows).
  - Type inference from column name patterns + sample values.
  - Append mode by default; pass force_recreate=True to drop and rebuild.
  - Registers each imported table in department_tables for agent discovery.
"""

import csv
import io
import re
import logging
from typing import Generator

from app.services.supabase_client import get_supabase, get_supabase_admin

logger = logging.getLogger(__name__)

CHUNK_SIZE = 50  # rows per batch — keep SQL bodies small



# ── Supabase RPC SQL Helper ───────────────────────────────────────────────────

def _run_sql(sql: str, params=None) -> list:
    """
    Execute arbitrary SQL via Supabase RPC exec_sql/exec_sql_select.
    Uses service_role key — bypasses PostgREST schema cache for DDL.
    """
    sb = get_supabase_admin()

    # For SELECT queries, use exec_sql_select to get rows back
    sql_stripped = sql.strip().upper()
    is_select = sql_stripped.startswith("SELECT")

    if is_select:
        try:
            resp = sb.rpc("exec_sql_select", {"query": sql}).execute()
            data = resp.data
            if isinstance(data, dict) and "error" in data:
                raise RuntimeError(data["error"])
            return data if isinstance(data, list) else []
        except Exception as e:
            logger.warning(f"exec_sql_select RPC failed: {e}")
            return []
    else:
        try:
            resp = sb.rpc("exec_sql", {"query": sql}).execute()
            result = resp.data
            if isinstance(result, str) and result != "OK":
                # Non-OK means SQL error was caught inside the function
                raise RuntimeError(result)
            return []
        except Exception as e:
            logger.warning(f"exec_sql RPC failed: {e} | SQL: {sql[:120]}")
            raise


# ── Type Inference ─────────────────────────────────────────────────────────────

def _infer_pg_type(col_name: str, sample_values: list[str]) -> str:
    col = col_name.lower()

    if col in ("id",) or col.endswith("_id"):
        return "TEXT"
    if any(col.endswith(sfx) for sfx in ("_count", "_num", "_qty", "_amount", "_quantity")):
        return "INTEGER"
    if any(col.startswith(pfx) for pfx in ("number_", "num_", "count_", "total_")):
        return "INTEGER"
    if any(col.endswith(sfx) for sfx in ("_at", "_date", "_time", "_timestamp")):
        return "TIMESTAMPTZ"
    if col.startswith("is_") or col.startswith("has_") or col.startswith("can_"):
        return "BOOLEAN"

    non_empty = [v for v in sample_values if v and v.strip()][:10]
    if not non_empty:
        return "TEXT"

    bool_vals = {"true", "false", "yes", "no", "1", "0", "t", "f"}
    if all(v.lower() in bool_vals for v in non_empty):
        return "BOOLEAN"

    try:
        for v in non_empty:
            int(v.strip())
        return "INTEGER"
    except ValueError:
        pass

    try:
        for v in non_empty:
            float(v.strip())
        return "NUMERIC"
    except ValueError:
        pass

    return "TEXT"


def _namespace_columns(headers: list[str], table_name: str) -> dict[str, str]:
    AMBIGUOUS = {
        "id", "status", "name", "type", "value", "description",
        "notes", "date", "created_at", "updated_at",
    }
    mapping = {}
    for h in headers:
        clean = re.sub(r"[^\w]", "_", h.strip().lower())
        mapping[h] = f"{table_name}_{clean}" if clean in AMBIGUOUS else clean
    return mapping


# ── DDL Builder ────────────────────────────────────────────────────────────────

def _build_create_table_sql(
    table_name: str,
    col_mapping: dict[str, str],
    col_types: dict[str, str],
) -> str:
    col_defs = []
    for orig, col in col_mapping.items():
        # Skip if the mapped column name would conflict with the system PK column
        if col in ("_import_id",):
            continue
        pg_type = col_types.get(orig, "TEXT")
        col_defs.append(f'    "{col}" {pg_type}')
    cols_sql = ",\n".join(col_defs)
    return (
        f'CREATE TABLE IF NOT EXISTS public."{table_name}" (\n'
        f'    "_import_id" SERIAL PRIMARY KEY,\n'
        f'{cols_sql}\n'
        f');'
    )


# ── Row Chunker ────────────────────────────────────────────────────────────────

def _row_chunks(
    rows: list[dict], chunk_size: int = CHUNK_SIZE
) -> Generator[list[dict], None, None]:
    for i in range(0, len(rows), chunk_size):
        yield rows[i: i + chunk_size]


# ── Value Helpers ─────────────────────────────────────────────────────────────

def _coerce_value(raw: str, pg_type: str):
    if raw is None or raw.strip() == "":
        return None
    raw = raw.strip()
    try:
        if pg_type == "INTEGER":
            return int(raw)
        if pg_type == "NUMERIC":
            return float(raw)
        if pg_type == "BOOLEAN":
            return raw.lower() in ("true", "yes", "1", "t")
        if pg_type == "TIMESTAMPTZ":
            return raw
    except (ValueError, TypeError):
        pass
    return raw


def _sql_literal(value) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, (int, float)):
        return str(value)
    escaped = str(value).replace("'", "''")
    return f"'{escaped}'"


# ── Main Import Function ───────────────────────────────────────────────────────

def import_csv(
    dept_slug: str,
    csv_filename: str,
    csv_bytes: bytes,
    force_recreate: bool = False,
) -> dict:
    """
    Parse a CSV file and stream its contents into a Supabase table via direct SQL.
    Completely bypasses PostgREST schema cache.
    Returns a summary dict with table_name, row_count, columns, errors.
    """
    stem = re.sub(r"[^\w]", "_", csv_filename.rsplit(".", 1)[0].lower())[:40]
    table_name = stem if stem.startswith(dept_slug) else f"{dept_slug}_{stem}"
    table_name = table_name[:60]

    logger.info(f"CSV import started: dept={dept_slug} file={csv_filename} -> table={table_name}")

    try:
        text = csv_bytes.decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(text))
        all_rows = list(reader)
        headers = list(reader.fieldnames or [])

        if not headers:
            return {"error": "CSV has no headers", "table_name": table_name, "success": False}
        if not all_rows:
            return {"error": "CSV has no data rows", "table_name": table_name, "success": False}

        col_mapping = _namespace_columns(headers, table_name)
        sample_rows = all_rows[:20]
        col_types = {
            h: _infer_pg_type(col_mapping[h], [r.get(h, "") for r in sample_rows])
            for h in headers
        }

        # 1. Create table via direct SQL (bypasses PostgREST)
        if force_recreate:
            try:
                _run_sql(f'DROP TABLE IF EXISTS public."{table_name}";')
            except Exception as e:
                logger.warning(f"Drop table failed (ok): {e}")

        create_sql = _build_create_table_sql(table_name, col_mapping, col_types)
        try:
            _run_sql(create_sql)
            _run_sql(f'ALTER TABLE public."{table_name}" DISABLE ROW LEVEL SECURITY;')
            _run_sql(
                f'GRANT ALL ON TABLE public."{table_name}" '
                f'TO anon, authenticated, service_role;'
            )
            logger.info(f"Table provisioned: {table_name}")
        except Exception as e:
            logger.warning(f"Table create issue (may already exist): {e}")

        # 2. Insert rows in chunks via direct SQL INSERT
        total_inserted = 0
        errors: list[str] = []
        db_columns = list(col_mapping.values())

        for chunk in _row_chunks(all_rows):
            value_rows = []
            for row in chunk:
                vals = [
                    _sql_literal(_coerce_value(row.get(orig, ""), col_types.get(orig, "TEXT")))
                    for orig in col_mapping
                ]
                value_rows.append(f"({', '.join(vals)})")

            cols_sql = ", ".join(f'"{c}"' for c in db_columns)
            values_sql = ",\n".join(value_rows)
            insert_sql = (
                f'INSERT INTO public."{table_name}" ({cols_sql})\n'
                f'VALUES\n{values_sql};'
            )

            try:
                _run_sql(insert_sql)
                total_inserted += len(chunk)
            except Exception as chunk_err:
                errors.append(f"Chunk at row {total_inserted}: {chunk_err}")
                logger.error(f"Insert chunk error: {chunk_err}")

        # 3. Register in department_tables
        _register_dept_table(
            dept_slug, table_name, csv_filename, total_inserted,
            columns=list(col_mapping.values()),
            column_types={col_mapping[h]: col_types[h] for h in headers},
        )

        # 4. Notify PostgREST to reload schema so the new table becomes queryable
        try:
            get_supabase_admin().rpc("exec_sql", {
                "query": "SELECT pg_notify('pgrst', 'reload schema')"
            }).execute()
        except Exception:
            pass

        # 5. Refresh dept agent table list
        _refresh_dept_agent_tables(dept_slug)

        # 6. Bust the QueryAgent's table + dept caches so new table is immediately
        #    discoverable on the next clinical query — no TTL wait required.
        try:
            from app.agents.query_agent import bust_query_agent_cache
            bust_query_agent_cache()
        except Exception as cache_err:
            logger.debug("Could not bust QueryAgent cache: %s", cache_err)

        logger.info(f"CSV import complete: {table_name} ({total_inserted} rows, {len(errors)} errors)")
        return {
            "table_name": table_name,
            "dept_slug": dept_slug,
            "csv_filename": csv_filename,
            "columns": list(col_mapping.values()),
            "column_types": {col_mapping[h]: col_types[h] for h in headers},
            "row_count": total_inserted,
            "errors": errors,
            "success": len(errors) == 0,
        }

    except Exception as e:
        logger.error(f"CSV import failed: {e}", exc_info=True)
        return {"error": str(e), "table_name": table_name, "success": False}


# ── Helpers ────────────────────────────────────────────────────────────────────

def _register_dept_table(
    dept_slug: str,
    table_name: str,
    csv_source: str,
    row_count: int,
    columns: list | None = None,
    column_types: dict | None = None,
) -> None:
    """Insert or update the department_tables registry entry."""
    import json
    try:
        sb = get_supabase()
        existing = (
            sb.table("department_tables")
            .select("id")
            .eq("department_slug", dept_slug)
            .eq("table_name", table_name)
            .execute()
        )
        payload = {
            "row_count": row_count,
            "csv_source": csv_source,
            "columns": json.dumps(columns or []),
            "column_types": json.dumps(column_types or {}),
        }
        if existing.data:
            sb.table("department_tables").update(payload).eq(
                "department_slug", dept_slug
            ).eq("table_name", table_name).execute()
        else:
            sb.table("department_tables").insert({
                "department_slug": dept_slug,
                "table_name": table_name,
                **payload,
            }).execute()
        logger.info(f"Registered {table_name} for dept {dept_slug}")
    except Exception as e:
        logger.error(f"Failed to register dept table: {e}")




def _refresh_dept_agent_tables(dept_slug: str) -> None:
    """Tell the registered dept agent to reload its table list from DB."""
    try:
        from app.core.orchestrator.dispatcher import get_agent
        from app.agents.dynamic_dept_agent import DynamicDeptAgent
        agent = get_agent(dept_slug)
        if agent and isinstance(agent, DynamicDeptAgent):
            agent.reload_tables()
    except Exception as e:
        logger.debug(f"Could not refresh agent tables for {dept_slug}: {e}")
