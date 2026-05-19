"""Fix missing exec_sql / exec_sql_select RPC functions + department_tables column_types."""
import pathlib, sys, os
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))
from dotenv import load_dotenv
load_dotenv(pathlib.Path(__file__).parent.parent.parent / ".env")
import psycopg2

DB_URL = os.getenv("SUPABASE_DB_URL", "")
if not DB_URL:
    print("ERROR: SUPABASE_DB_URL not set"); sys.exit(1)

conn = psycopg2.connect(DB_URL, connect_timeout=15)
conn.autocommit = True
cur = conn.cursor()

STATEMENTS = [
    # exec_sql — used by csv_importer for DDL/DML
    """CREATE OR REPLACE FUNCTION public.exec_sql(query text)
    RETURNS text LANGUAGE plpgsql SECURITY DEFINER AS $fn$
    BEGIN
      EXECUTE query;
      RETURN 'OK';
    EXCEPTION WHEN OTHERS THEN
      RETURN SQLERRM;
    END; $fn$""",
    "GRANT EXECUTE ON FUNCTION public.exec_sql(text) TO anon, authenticated, service_role",

    # exec_sql_select — used by csv_importer for SELECT queries
    """CREATE OR REPLACE FUNCTION public.exec_sql_select(query text)
    RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER AS $fn$
    DECLARE result jsonb;
    BEGIN
      EXECUTE 'SELECT jsonb_agg(row_to_json(t)) FROM (' || query || ') t' INTO result;
      RETURN COALESCE(result, '[]'::jsonb);
    EXCEPTION WHEN OTHERS THEN
      RETURN '[]'::jsonb;
    END; $fn$""",
    "GRANT EXECUTE ON FUNCTION public.exec_sql_select(text) TO anon, authenticated, service_role",

    # Add column_types column to department_tables (used by _register_dept_table)
    "ALTER TABLE public.department_tables ADD COLUMN IF NOT EXISTS column_types JSONB DEFAULT '{}'",

    # Reload PostgREST schema cache
    "SELECT pg_notify('pgrst', 'reload schema')",
]

for sql in STATEMENTS:
    label = sql.strip()[:70].replace('\n', ' ')
    try:
        cur.execute(sql)
        print(f"  OK  {label}")
    except Exception as e:
        print(f"  ERR {label}\n      -> {str(e)[:100]}")

conn.close()
print("Done.")
