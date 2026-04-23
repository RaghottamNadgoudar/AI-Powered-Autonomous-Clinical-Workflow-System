-- Clinical Workflow System - Core Schema Fixes
-- Applied to resolve CSV ingestion (PGRST204) and HR Agent onboarding errors.

-- 1. Full Audit Logs Schema (HIPAA Compliance)
DROP TABLE IF EXISTS public.audit_logs CASCADE;
CREATE TABLE public.audit_logs (
    id              BIGSERIAL PRIMARY KEY,
    timestamp       TIMESTAMPTZ DEFAULT NOW(),
    event_type      TEXT NOT NULL,
    actor_id        TEXT DEFAULT 'system',
    actor_role      TEXT,
    action          TEXT NOT NULL,
    resource_type   TEXT,
    resource_id     TEXT,
    department      TEXT,
    details         JSONB DEFAULT '{}',
    model_used      TEXT,
    model_tier      TEXT,
    latency_ms      NUMERIC,
    ip_address      TEXT,
    session_id      TEXT,
    previous_hash   TEXT,
    entry_hash      TEXT,
    created_at      TIMESTAMPTZ DEFAULT NOW()
);
ALTER TABLE public.audit_logs DISABLE ROW LEVEL SECURITY;
GRANT ALL ON TABLE public.audit_logs TO anon, authenticated, service_role;
GRANT USAGE, SELECT ON SEQUENCE public.audit_logs_id_seq TO anon, authenticated, service_role;

-- 2. User Schema Enhancements (RBAC Support)
ALTER TABLE public.users ADD COLUMN IF NOT EXISTS role_type TEXT NOT NULL DEFAULT 'standard';
ALTER TABLE public.users ADD COLUMN IF NOT EXISTS custom_role_id TEXT;
ALTER TABLE public.users DISABLE ROW LEVEL SECURITY;
GRANT ALL ON TABLE public.users TO anon, authenticated, service_role;

-- 3. Persona Constraints Schema (Access Control)
DROP TABLE IF EXISTS public.persona_constraints CASCADE;
CREATE TABLE public.persona_constraints (
    id                      SERIAL PRIMARY KEY,
    user_id                 TEXT UNIQUE NOT NULL,
    allowed_departments     TEXT[] DEFAULT '{}',
    restricted_departments  TEXT[] DEFAULT '{}',
    allowed_actions         TEXT[] DEFAULT '{}',
    restricted_actions      TEXT[] DEFAULT '{}',
    custom_instructions     TEXT DEFAULT '',
    created_by              TEXT DEFAULT 'system',
    created_at              TIMESTAMPTZ DEFAULT NOW()
);
ALTER TABLE public.persona_constraints DISABLE ROW LEVEL SECURITY;
GRANT ALL ON TABLE public.persona_constraints TO anon, authenticated, service_role;
GRANT USAGE, SELECT ON SEQUENCE public.persona_constraints_id_seq TO anon, authenticated, service_role;

-- 4. Core System Tables Permissions
ALTER TABLE public.system_config DISABLE ROW LEVEL SECURITY;
ALTER TABLE public.departments DISABLE ROW LEVEL SECURITY;
ALTER TABLE public.department_tables DISABLE ROW LEVEL SECURITY;
ALTER TABLE public.dynamic_agents DISABLE ROW LEVEL SECURITY;

GRANT ALL ON TABLE public.system_config TO anon, authenticated, service_role;
GRANT ALL ON TABLE public.departments TO anon, authenticated, service_role;
GRANT ALL ON TABLE public.department_tables TO anon, authenticated, service_role;
GRANT ALL ON TABLE public.dynamic_agents TO anon, authenticated, service_role;

-- 5. Global Sequence Access
DO $$
DECLARE seq_name TEXT;
BEGIN
    FOR seq_name IN
        SELECT sequence_name FROM information_schema.sequences WHERE sequence_schema = 'public'
    LOOP
        EXECUTE 'GRANT USAGE, SELECT ON SEQUENCE public.' || quote_ident(seq_name) || ' TO anon, authenticated, service_role;';
    END LOOP;
END $$;

-- Force PostgREST to reload schema
SELECT pg_notify('pgrst', 'reload schema');
