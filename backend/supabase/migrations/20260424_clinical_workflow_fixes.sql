-- ============================================================
-- Clinical Workflow System — Schema Fixes
-- Applied: 2026-04-24
--
-- Root cause: Earlier restore migration used simplified schemas
-- that were missing columns required by the Python code.
-- These migrations bring every table in line with the code.
-- ============================================================


-- ── 1. audit_logs ────────────────────────────────────────────
-- Recreated to include all columns used by audit_logger.py:
--   department, event_type, entry_hash, model_used, model_tier,
--   latency_ms, previous_hash, resource_type, resource_id.
-- Without these, the AuditMiddleware crashed on EVERY request.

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


-- ── 2. users — add missing HR agent columns ──────────────────
-- HR agent writes role_type ('standard'|'custom') and
-- custom_role_id when creating staff members.

ALTER TABLE public.users ADD COLUMN IF NOT EXISTS role_type TEXT NOT NULL DEFAULT 'standard';
ALTER TABLE public.users ADD COLUMN IF NOT EXISTS custom_role_id TEXT;


-- ── 3. persona_constraints ───────────────────────────────────
-- Recreated to match set_persona_constraints() in jwt_handler.py.
-- Previous schema used wrong columns (role, allowed_agents).
-- Correct columns: user_id, allowed_departments, restricted_departments,
--   allowed_actions, restricted_actions, custom_instructions.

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


-- ── 4. Grant sequence access for all core tables ─────────────
DO $$
DECLARE seq_name TEXT;
BEGIN
    FOR seq_name IN
        SELECT sequence_name FROM information_schema.sequences WHERE sequence_schema = 'public'
    LOOP
        EXECUTE 'GRANT USAGE, SELECT ON SEQUENCE public.' || quote_ident(seq_name) || ' TO anon, authenticated, service_role;';
    END LOOP;
END $$;


-- ── 5. Disable RLS on all core tables ────────────────────────
ALTER TABLE public.system_config       DISABLE ROW LEVEL SECURITY;
ALTER TABLE public.departments         DISABLE ROW LEVEL SECURITY;
ALTER TABLE public.department_tables   DISABLE ROW LEVEL SECURITY;
ALTER TABLE public.dynamic_agents      DISABLE ROW LEVEL SECURITY;
ALTER TABLE public.users               DISABLE ROW LEVEL SECURITY;

-- Notify PostgREST to reload schema cache for all changes above
SELECT pg_notify('pgrst', 'reload schema');
