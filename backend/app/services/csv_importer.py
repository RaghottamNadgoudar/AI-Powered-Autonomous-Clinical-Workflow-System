"""
CSV Importer — streams CSV data into Supabase as new tables.

Design decisions:
  - Column namespacing: `id` in icu_beds.csv becomes `icu_beds_id` to avoid
    collisions across multiple CSVs for the same department.
  - Streaming inserts: rows are inserted in configurable chunks (default 500)
    so large files (10,000+ rows) don't time out or exhaust memory.
  - Type inference: headers are inspected to pick appropriate Postgres types.
  - Append mode: if the table already exists, new rows are appended (no
    schema change). Pass force_recreate=True to drop and rebuild.
  - Access tracking: every imported table is registered in department_tables
    so the department agent knows what it can query.
"""

import csv
import io
import re
import logging
from typing import Generator

from app.services.supabase_client import get_supabase

logger = logging.getLogger(__name__)

CHUNK_SIZE = 500  # Rows per batch insert


# ── Type Inference ─────────────────────────────────────────────────────────────

def _infer_pg_type(col_name: str, sample_values: list[str]) -> str:
    """
    Infer Postgres column type from name pattern + sample values.
    Rule priority: name pattern → value pattern → fallback TEXT.
    """
    col = col_name.lower()

    # Name-based rules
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

    # Value-based rules (inspect up to 10 samples)
    non_empty = [v for v in sample_values if v and v.strip()][:10]
    if not non_empty:
        return "TEXT"

    # Check boolean
    bool_vals = {"true", "false", "yes", "no", "1", "0", "t", "f"}
    if all(v.lower() in bool_vals for v in non_empty):
        return "BOOLEAN"

    # Check integer
    try:
        for v in non_empty:
            int(v.strip())
        return "INTEGER"
    except ValueError:
        pass

    # Check float
    try:
        for v in non_empty:
            float(v.strip())
        return "NUMERIC"
    except ValueError:
        pass

    return "TEXT"


def _namespace_columns(
    headers: list[str],
    table_name: str,
) -> dict[str, str]:
    """
    Namespace potentially ambiguous column names with the table prefix.
    `id` → `{table_name}_id`, `name` → left unchanged (non-ambiguous).
    Ambiguous cols: id, status, name, type, value, description, notes, date.
    """
    AMBIGUOUS = {"id", "status", "name", "type", "value", "description", "notes", "date", "created_at", "updated_at"}
    mapping = {}
    for h in headers:
        clean = re.sub(r"[^\w]", "_", h.strip().lower())
        if clean in AMBIGUOUS:
            mapping[h] = f"{table_name}_{clean}"
        else:
            mapping[h] = clean
    return mapping


# ── DDL Builder ────────────────────────────────────────────────────────────────

def _build_create_table_sql(
    table_name: str,
    col_mapping: dict[str, str],        # original_header → db_col_name
    col_types: dict[str, str],           # original_header → pg_type
) -> str:
    """Generate a CREATE TABLE IF NOT EXISTS statement."""
    col_defs = []
    for orig, col in col_mapping.items():
        pg_type = col_types.get(orig, "TEXT")
        col_defs.append(f'    "{col}" {pg_type}')
    cols_sql = ",\n".join(col_defs)
    return (
        f'CREATE TABLE IF NOT EXISTS "{table_name}" (\n'
        f'    "_import_id" SERIAL PRIMARY KEY,\n'
        f'{cols_sql}\n'
        f');'
    )


# ── Row Chunker ────────────────────────────────────────────────────────────────

def _row_chunks(
    rows: list[dict],
    chunk_size: int = CHUNK_SIZE,
) -> Generator[list[dict], None, None]:
    """Yield successive chunk_size slices of rows."""
    for i in range(0, len(rows), chunk_size):
        yield rows[i: i + chunk_size]


# ── Main Import Function ───────────────────────────────────────────────────────

def import_csv(
    dept_slug: str,
    csv_filename: str,
    csv_bytes: bytes,
    force_recreate: bool = False,
) -> dict:
    """
    Parse a CSV file and stream its contents into a Supabase table.

    Table naming:  {dept_slug}_{stem}  e.g.  icu_beds  (from ICU + icu_beds.csv)
    If dept_slug is already a prefix of csv_filename, we don't double-prefix.

    Returns a summary dict with table_name, row_count, columns, errors.
    """
    # --- Derive table name ---
    stem = re.sub(r"[^\w]", "_", csv_filename.rsplit(".", 1)[0].lower())[:40]
    # Avoid double-prefix: if stem already starts with dept slug, keep as-is
    if not stem.startswith(dept_slug):
        table_name = f"{dept_slug}_{stem}"[:60]
    else:
        table_name = stem[:60]

    logger.info(f"CSV import started: dept={dept_slug} file={csv_filename} table={table_name}")

    try:
        # --- Parse CSV ---
        text = csv_bytes.decode("utf-8-sig")  # handles BOM
        reader = csv.DictReader(io.StringIO(text))
        all_rows = list(reader)
        headers = reader.fieldnames or []

        if not headers:
            return {"error": "CSV has no headers", "table_name": table_name}
        if not all_rows:
            return {"error": "CSV has no data rows", "table_name": table_name}

        # --- Namespace columns ---
        col_mapping = _namespace_columns(headers, table_name)

        # --- Infer types from first 20 rows ---
        sample_rows = all_rows[:20]
        col_types = {
            h: _infer_pg_type(col_mapping[h], [r.get(h, "") for r in sample_rows])
            for h in headers
        }

        sb = get_supabase()

        # --- Create table if not exists (or recreate) ---
        create_sql = _build_create_table_sql(table_name, col_mapping, col_types)
        if force_recreate:
            sb.rpc("exec_sql", {"sql": f'DROP TABLE IF EXISTS "{table_name}";'}).execute()

        # Use Supabase's SQL execution via the rpc helper we'll wire separately.
        # For now, we'll use the migration approach via service role.
        _create_table_via_migration(table_name, create_sql)

        # --- Stream insert rows in chunks ---
        total_inserted = 0
        errors = []

        for chunk in _row_chunks(all_rows):
            db_rows = []
            for row in chunk:
                db_row = {}
                for orig_h, db_col in col_mapping.items():
                    raw_val = row.get(orig_h, "")
                    db_row[db_col] = _coerce_value(raw_val, col_types.get(orig_h, "TEXT"))
                db_rows.append(db_row)

            try:
                sb.table(table_name).insert(db_rows).execute()
                total_inserted += len(db_rows)
            except Exception as chunk_err:
                # PostgREST schema cache may not have reloaded yet (PGRST204).
                # Retry with increasing waits + schema reload notifications.
                import time as _time
                inserted = False
                for retry in range(1, 4):
                    logger.warning(
                        f"Insert retry {retry}/3 for {table_name}: {chunk_err}"
                    )
                    try:
                        sb.rpc("exec_ddl", {
                            "ddl": "SELECT pg_notify('pgrst', 'reload schema');"
                        }).execute()
                    except Exception:
                        pass
                    _time.sleep(retry * 1.5)  # 1.5s, 3s, 4.5s
                    try:
                        sb.table(table_name).insert(db_rows).execute()
                        total_inserted += len(db_rows)
                        inserted = True
                        break
                    except Exception as retry_err:
                        chunk_err = retry_err
                if not inserted:
                    errors.append(f"Chunk at row {total_inserted}: {chunk_err}")
                    logger.error(f"Insert chunk failed after retries: {chunk_err}")

        # --- Register in department_tables ---
        _register_dept_table(dept_slug, table_name, csv_filename, total_inserted)

        # --- Reload dept agent's table list ---
        _refresh_dept_agent_tables(dept_slug)

        logger.info(f"CSV import complete: {table_name} ({total_inserted} rows)")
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
        logger.error(f"CSV import failed: {e}")
        return {"error": str(e), "table_name": table_name, "success": False}


# ── Helpers ────────────────────────────────────────────────────────────────────

def _coerce_value(raw: str, pg_type: str):
    """Convert a raw CSV string to an appropriate Python type for Supabase insert."""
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
            return raw  # Let Postgres parse the timestamp string
    except (ValueError, TypeError):
        pass
    return raw  # TEXT fallback


def _create_table_via_migration(table_name: str, create_sql: str) -> None:
    """
    Execute DDL (CREATE TABLE) via Supabase SQL API, then grant permissions
    and force a PostgREST schema-cache reload.

    Root cause of PGRST204: PostgREST caches the DB schema at startup.
    Tables created dynamically via exec_ddl are invisible to it until the
    cache is reloaded. Without NOTIFY, every INSERT via sb.table().insert()
    fails with PGRST204 ("relation not in schema cache").
    """
    import time
    try:
        sb = get_supabase()

        # 1. Create the table
        sb.rpc("exec_ddl", {"ddl": create_sql}).execute()
        logger.info(f"Table created via exec_ddl: {table_name}")

        # 2. Disable RLS so the anon/service key can INSERT rows
        sb.rpc("exec_ddl", {
            "ddl": f'ALTER TABLE "{table_name}" DISABLE ROW LEVEL SECURITY;'
        }).execute()

        # 3. Explicitly grant all privileges to the roles used by the app
        sb.rpc("exec_ddl", {
            "ddl": (
                f'GRANT ALL ON TABLE "{table_name}" '
                f'TO anon, authenticated, service_role;'
            )
        }).execute()

        # 4. Notify PostgREST to reload its schema cache.
        #    Without this, sb.table(table_name).insert() returns PGRST204.
        sb.rpc("exec_ddl", {
            "ddl": "SELECT pg_notify('pgrst', 'reload schema');"
        }).execute()

        # 5. Wait for the async reload to propagate before the INSERT
        time.sleep(1.5)
        logger.info(f"Schema reloaded and permissions granted for: {table_name}")

    except Exception as exc:
        logger.warning(
            f"exec_ddl issue for {table_name} — "
            f"table must be pre-created or already exists: {exc}"
        )



def _register_dept_table(
    dept_slug: str,
    table_name: str,
    csv_source: str,
    row_count: int,
) -> None:
    """Insert or update the department_tables registry entry."""
    try:
        sb = get_supabase()
        existing = (
            sb.table("department_tables")
            .select("id")
            .eq("department_slug", dept_slug)
            .eq("table_name", table_name)
            .execute()
        )
        if existing.data:
            sb.table("department_tables").update({
                "row_count": row_count,
                "csv_source": csv_source,
            }).eq("department_slug", dept_slug).eq("table_name", table_name).execute()
        else:
            sb.table("department_tables").insert({
                "department_slug": dept_slug,
                "table_name": table_name,
                "csv_source": csv_source,
                "row_count": row_count,
            }).execute()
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
