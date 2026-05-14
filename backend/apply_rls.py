"""Apply RLS policies via Supabase Management API."""
import httpx
from app.config import settings

project_id = settings.supabase_project_id.strip('"')
# The access token (sbp_*) IS the management API token
mgmt_token = settings.supabase_access_token.strip('"')

sql_statements = [
    "ALTER TABLE public.patients ENABLE ROW LEVEL SECURITY",
    "DROP POLICY IF EXISTS anon_full_access_patients ON public.patients",
    "CREATE POLICY anon_full_access_patients ON public.patients FOR ALL TO anon, authenticated USING (true) WITH CHECK (true)",
    "ALTER TABLE public.admissions ENABLE ROW LEVEL SECURITY",
    "DROP POLICY IF EXISTS anon_full_access_admissions ON public.admissions",
    "CREATE POLICY anon_full_access_admissions ON public.admissions FOR ALL TO anon, authenticated USING (true) WITH CHECK (true)",
    "ALTER TABLE public.er_beds ENABLE ROW LEVEL SECURITY",
    "DROP POLICY IF EXISTS anon_full_access_er_beds ON public.er_beds",
    "CREATE POLICY anon_full_access_er_beds ON public.er_beds FOR ALL TO anon, authenticated USING (true) WITH CHECK (true)",
    "DROP POLICY IF EXISTS anon_full_access_icubeds ON public.icubeds",
    "CREATE POLICY anon_full_access_icubeds ON public.icubeds FOR ALL TO anon, authenticated USING (true) WITH CHECK (true)",
]

full_sql = ";\n".join(sql_statements) + ";"

resp = httpx.post(
    f"https://api.supabase.com/v1/projects/{project_id}/database/query",
    headers={
        "Authorization": f"Bearer {mgmt_token}",
        "Content-Type": "application/json",
    },
    json={"query": full_sql},
    timeout=30,
)
print("Status:", resp.status_code)
print("Body:", resp.text[:800])
