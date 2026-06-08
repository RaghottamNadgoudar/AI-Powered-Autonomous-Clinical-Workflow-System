-- ═══════════════════════════════════════════════════════════════════════════
-- reset_db.sql
-- Agentic Clinical Workflow System — Full Database Reset
--
-- PURPOSE:
--   Wipes the entire public schema and re-creates ONLY the three tables
--   required for the initial setup wizard to run:
--
--     1. system_config   — wizard phase tracking + hospital configuration
--     2. users           — board admin account (created during bootstrap)
--     3. departments     — department registry (populated during wizard)
--
--   All operational tables (patients, admissions, encounters, billing,
--   prescriptions, audit logs, persona constraints, CSV import tables, etc.)
--   are created on-demand by the backend after the wizard completes.
--
-- HOW TO USE:
--   Run this in Supabase → SQL Editor.
--   ⚠️  This is IRREVERSIBLE. All data will be permanently deleted.
--
-- AFTER RUNNING:
--   1. Restart the backend (uvicorn) — it will call /api/config/bootstrap
--      automatically, which seeds system_config and creates the board user.
--   2. Log in with board@hospital.com / Board@1234 and run the wizard.
-- ═══════════════════════════════════════════════════════════════════════════


-- ─────────────────────────────────────────────────────────────────────────────
-- STEP 1 : Nuke everything in public schema
--
-- We drop all tables with CASCADE so FK dependencies are never a problem.
-- Using a DO block so this is one atomic transaction and handles
-- any number of tables without listing them individually.
-- ─────────────────────────────────────────────────────────────────────────────

DO $$
DECLARE
    tbl TEXT;
BEGIN
    -- Drop all non-system tables in public schema
    FOR tbl IN
        SELECT tablename
        FROM   pg_tables
        WHERE  schemaname = 'public'
    LOOP
        EXECUTE format('DROP TABLE IF EXISTS public.%I CASCADE', tbl);
    END LOOP;
END;
$$;


-- ─────────────────────────────────────────────────────────────────────────────
-- STEP 2 : Create system_config
--
-- Stores the wizard phase and hospital-level configuration.
-- The backend reads `phase` on every startup to decide what to show.
--
-- Phase lifecycle:
--   bootstrap  → wizard not started (seed row below)
--   dept_setup → board logged in, choosing departments
--   data_import→ departments saved, uploading CSV data
--   complete   → wizard finished, system fully operational
-- ─────────────────────────────────────────────────────────────────────────────

CREATE TABLE system_config (
    id                    UUID        DEFAULT gen_random_uuid() PRIMARY KEY,

    -- Wizard phase control
    phase                 TEXT        NOT NULL DEFAULT 'bootstrap'
                                      CHECK (phase IN ('bootstrap','dept_setup','data_import','complete')),
    is_configured         BOOLEAN     NOT NULL DEFAULT FALSE,

    -- Hospital identity (filled by wizard)
    hospital_name         TEXT        NOT NULL DEFAULT '',
    hospital_domain       TEXT        NOT NULL DEFAULT '',   -- e.g. aiimsbengaluru.com
    hospital_address      TEXT                 DEFAULT '',
    hospital_phone        TEXT                 DEFAULT '',

    -- Board account tracking
    board_email           TEXT                 DEFAULT '',
    board_password_changed BOOLEAN    NOT NULL DEFAULT FALSE,

    -- Timestamps
    created_at            TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at            TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Seed the single config row that the backend expects to exist
INSERT INTO system_config (phase, is_configured, hospital_name, hospital_domain)
VALUES ('bootstrap', FALSE, '', '');

GRANT ALL ON system_config TO anon, authenticated, service_role;


-- ─────────────────────────────────────────────────────────────────────────────
-- STEP 3 : Create users
--
-- Stores all staff accounts.  The board admin is created here during
-- bootstrap; all other staff are added via the HR agent after setup.
--
-- Columns used by config_agent.bootstrap() and jwt_handler.create_user_in_db()
-- ─────────────────────────────────────────────────────────────────────────────

CREATE TABLE users (
    id                  UUID        DEFAULT gen_random_uuid() PRIMARY KEY,

    -- Authentication
    email               TEXT        NOT NULL UNIQUE,   -- hospital login email
    hashed_password     TEXT        NOT NULL,

    -- Identity
    full_name           TEXT        NOT NULL DEFAULT '',
    employee_id         TEXT        NOT NULL DEFAULT '',

    -- RBAC
    role                TEXT        NOT NULL DEFAULT 'doctor'
                                    CHECK (role IN (
                                        'board','cmo','dept_head','doctor','nurse',
                                        'admin','receptionist',
                                        'billing_staff','billing_admin','billing_readonly'
                                    )),
    department          TEXT        NOT NULL DEFAULT 'general',
    role_type           TEXT        NOT NULL DEFAULT 'standard'
                                    CHECK (role_type IN ('standard','custom')),
    custom_role_id      UUID,       -- FK added later when custom_roles table exists

    -- Status flags
    is_active           BOOLEAN     NOT NULL DEFAULT TRUE,
    must_change_password BOOLEAN    NOT NULL DEFAULT FALSE,

    -- Audit
    created_by          TEXT        NOT NULL DEFAULT 'system',
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_users_email      ON users (email);
CREATE INDEX idx_users_role       ON users (role);
CREATE INDEX idx_users_department ON users (department);

GRANT ALL ON users TO anon, authenticated, service_role;


-- ─────────────────────────────────────────────────────────────────────────────
-- STEP 4 : Create departments
--
-- The authoritative department registry.
-- Populated during the wizard dept_setup phase via config_agent.
-- All RBAC access-control logic reads department_type from this table.
--
-- department_type values (matches DepartmentType enum in rbac.py):
--   clinical  — patient-care departments  (icu, er, surgery, gynecology, …)
--   admin     — operational               (hr, admin)
--   billing   — revenue cycle             (billing, finance)
--   system    — internal routing only     (general, config) — never shown to users
-- ─────────────────────────────────────────────────────────────────────────────

CREATE TABLE departments (
    id              UUID        DEFAULT gen_random_uuid() PRIMARY KEY,
    slug            TEXT        NOT NULL UNIQUE,          -- e.g. "icu", "er", "gynecology"
    display_name    TEXT        NOT NULL,                 -- e.g. "ICU", "Emergency Room"
    description     TEXT                 DEFAULT '',
    agent_type      TEXT        NOT NULL DEFAULT 'dynamic'
                                CHECK (agent_type IN ('builtin','dynamic')),
    department_type TEXT        NOT NULL DEFAULT 'clinical'
                                CHECK (department_type IN ('clinical','admin','billing','system')),
    is_active       BOOLEAN     NOT NULL DEFAULT TRUE,
    created_by      TEXT        NOT NULL DEFAULT 'system',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_departments_slug        ON departments (slug);
CREATE INDEX idx_departments_active      ON departments (is_active);
CREATE INDEX idx_departments_type        ON departments (department_type);

GRANT ALL ON departments TO anon, authenticated, service_role;

-- Seed the mandatory system/virtual routing departments.
-- These are never shown to end-users — they exist only for the orchestrator.
INSERT INTO departments (slug, display_name, agent_type, department_type, created_by) VALUES
    ('general',      'General (Cross-Department)', 'builtin', 'system', 'system'),
    ('config',       'System Configuration',       'builtin', 'system', 'system');


-- ─────────────────────────────────────────────────────────────────────────────
-- STEP 5 : Create Operational and Governance Tables
--
-- These tables are required immediately by various backend services 
-- (audit logger, HR wizard, RBAC decision engine) during initialization.
-- ─────────────────────────────────────────────────────────────────────────────

-- 5.1: Department Tables (Maps departments to their physical SQL tables)
CREATE TABLE department_tables (
    id SERIAL PRIMARY KEY,
    department_slug TEXT NOT NULL,
    table_name TEXT NOT NULL,
    csv_source TEXT,
    row_count INTEGER DEFAULT 0,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE(department_slug, table_name)
);
GRANT ALL ON department_tables TO anon, authenticated, service_role;

-- 5.2: Persona Constraints (Used by HR wizard to assign specific constraints)
CREATE TABLE persona_constraints (
    id SERIAL PRIMARY KEY,
    user_id TEXT NOT NULL UNIQUE,
    allowed_departments TEXT[] DEFAULT '{}',
    restricted_departments TEXT[] DEFAULT '{}',
    allowed_actions TEXT[] DEFAULT '{}',
    restricted_actions TEXT[] DEFAULT '{}',
    custom_instructions TEXT DEFAULT '',
    created_by TEXT DEFAULT 'system',
    created_at TIMESTAMPTZ DEFAULT NOW()
);
GRANT ALL ON persona_constraints TO anon, authenticated, service_role;

-- 5.3: Audit Logs (System-wide immutable ledger)
CREATE TABLE audit_logs (
    id BIGSERIAL PRIMARY KEY,
    timestamp TIMESTAMPTZ DEFAULT NOW(),
    event_type TEXT NOT NULL,
    actor_id TEXT DEFAULT 'system',
    actor_role TEXT,
    action TEXT NOT NULL,
    resource_type TEXT,
    resource_id TEXT,
    department TEXT,
    details JSONB DEFAULT '{}'::jsonb,
    model_used TEXT,
    model_tier TEXT,
    latency_ms NUMERIC,
    ip_address TEXT,
    session_id TEXT,
    previous_hash TEXT,
    entry_hash TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW()
);
GRANT ALL ON audit_logs TO anon, authenticated, service_role;

-- 5.4: Access Audit Logs (RBAC authorization decisions)
CREATE TABLE access_audit_logs (
    id UUID DEFAULT gen_random_uuid() PRIMARY KEY,
    user_id TEXT NOT NULL,
    user_role TEXT NOT NULL,
    user_department TEXT NOT NULL,
    action TEXT NOT NULL,
    resource_type TEXT NOT NULL,
    resource_id TEXT,
    target_department TEXT NOT NULL,
    access_level TEXT NOT NULL,
    granted BOOLEAN NOT NULL,
    denial_reason TEXT,
    ip_address TEXT,
    user_agent TEXT,
    timestamp TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    metadata JSONB
);
GRANT ALL ON access_audit_logs TO anon, authenticated, service_role;

-- 5.5: Emergency Access Overrides (Break-glass access records)
CREATE TABLE emergency_access_overrides (
    id UUID DEFAULT gen_random_uuid() PRIMARY KEY,
    granted_to_user_id TEXT NOT NULL,
    granted_by_user_id TEXT NOT NULL,
    department TEXT NOT NULL,
    justification TEXT NOT NULL,
    granted_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at TIMESTAMPTZ NOT NULL,
    revoked_at TIMESTAMPTZ,
    revoked_by_user_id TEXT,
    requires_review BOOLEAN NOT NULL DEFAULT TRUE,
    reviewed_at TIMESTAMPTZ,
    reviewed_by_user_id TEXT,
    review_notes TEXT
);
GRANT ALL ON emergency_access_overrides TO anon, authenticated, service_role;

-- 5.6: Custom Roles (Dynamic role definitions)
CREATE TABLE custom_roles (
    id UUID DEFAULT gen_random_uuid() PRIMARY KEY,
    name TEXT NOT NULL,
    base_role TEXT NOT NULL,
    department TEXT NOT NULL,
    permissions JSONB DEFAULT '{}'::jsonb,
    created_by TEXT NOT NULL,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);
GRANT ALL ON custom_roles TO anon, authenticated, service_role;

-- 5.7: Dynamic Agents (Configuration for dynamically created agents)
CREATE TABLE dynamic_agents (
    id UUID DEFAULT gen_random_uuid() PRIMARY KEY,
    department TEXT NOT NULL,
    config JSONB DEFAULT '{}'::jsonb,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ DEFAULT NOW()
);
GRANT ALL ON dynamic_agents TO anon, authenticated, service_role;

-- 5.8: Documents (PDF records mapping)
CREATE TABLE documents (
    id UUID DEFAULT gen_random_uuid() PRIMARY KEY,
    document_id TEXT NOT NULL,
    document_type TEXT NOT NULL,
    patient_id TEXT,
    encounter_id TEXT,
    department TEXT,
    created_by TEXT,
    pdf_url TEXT,
    pdf_data TEXT,
    metadata JSONB DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ DEFAULT NOW()
);
GRANT ALL ON documents TO anon, authenticated, service_role;

-- ─────────────────────────────────────────────────────────────────────────────
-- 5.9: Prescription Templates
-- Used by backend/app/api/routes/prescriptions.py for PDF template management.
-- Stores uploaded template metadata + LLM-detected field coordinates.
-- ─────────────────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS public.prescription_templates (
    id                  TEXT        PRIMARY KEY,
    name                TEXT        NOT NULL,
    hospital_name       TEXT        NOT NULL DEFAULT '',
    description         TEXT        NOT NULL DEFAULT '',
    file_name           TEXT        NOT NULL DEFAULT '',
    file_url            TEXT        NOT NULL DEFAULT '',
    file_size           TEXT        NOT NULL DEFAULT '',
    pages               INTEGER     NOT NULL DEFAULT 1,
    includes            JSONB       NOT NULL DEFAULT '[]',
    is_active           BOOLEAN     NOT NULL DEFAULT FALSE,
    field_coords        JSONB,
    coords_detected_at  TIMESTAMPTZ,
    coords_model        TEXT,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
GRANT ALL ON public.prescription_templates TO anon, authenticated, service_role;

-- ─────────────────────────────────────────────────────────────────────────────
-- STEP 6 : Required PostgreSQL RPC Functions
--
-- These functions are called by backend agents via Supabase .rpc().
-- They must exist in the database for the system to function correctly.
-- ─────────────────────────────────────────────────────────────────────────────

-- 6.1: execute_select_query
-- Used by QueryAgent to execute dynamically-generated SELECT statements safely.
-- Only SELECT is allowed; all DML/DDL is rejected at the function level.
DROP FUNCTION IF EXISTS public.execute_select_query(text);

CREATE FUNCTION public.execute_select_query(query_text TEXT)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
AS $$
DECLARE
    normalized TEXT;
    result     JSONB;
BEGIN
    normalized := regexp_replace(trim(query_text), '\s+', ' ', 'g');

    IF upper(left(normalized, 6)) <> 'SELECT' THEN
        RAISE EXCEPTION 'Only SELECT statements are allowed. Got: %', left(normalized, 50);
    END IF;

    IF normalized ~* '\m(INSERT|UPDATE|DELETE|DROP|TRUNCATE|ALTER|CREATE|GRANT|REVOKE|EXECUTE|EXEC|CALL|MERGE|REPLACE)\M' THEN
        RAISE EXCEPTION 'Forbidden SQL keyword detected in query.';
    END IF;

    EXECUTE format('SELECT jsonb_agg(row_to_json(t)) FROM (%s) t', normalized)
    INTO result;

    RETURN COALESCE(result, '[]'::jsonb);
END;
$$;

GRANT EXECUTE ON FUNCTION public.execute_select_query(TEXT) TO anon, authenticated, service_role;

-- ─────────────────────────────────────────────────────────────────────────────
-- 5.10: Notifications
--
-- In-app + email notification inbox.  Every staff member has rows here.
-- Supabase Realtime broadcasts INSERT events so the frontend receives
-- notifications instantly without polling.
--
-- Dedup:  (recipient_id, source_event_id) must be unique (when source_event_id
--          is not NULL) — prevents double-inserts for the same clinical event.
-- ─────────────────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS public.notifications (
    id               UUID        DEFAULT gen_random_uuid() PRIMARY KEY,

    -- Addressing
    recipient_id     UUID        NOT NULL,          -- FK → users.id
    sender_id        UUID,                           -- NULL = system-generated

    -- Content
    severity         TEXT        NOT NULL DEFAULT 'medium'
                                 CHECK (severity IN ('low','medium','high','critical')),
    category         TEXT        NOT NULL DEFAULT 'system'
                                 CHECK (category IN ('admission','billing','emergency',
                                                     'custom_message','system','pharmacy')),
    title            TEXT        NOT NULL,
    description      TEXT        NOT NULL DEFAULT '',

    -- Context (optional)
    department       TEXT,
    patient_id       TEXT,

    -- Dedup key  (e.g. "ADM:<admission_id>:<doctor_id>")
    source_event_id  TEXT,

    -- State
    acknowledged     BOOLEAN     NOT NULL DEFAULT FALSE,
    email_sent       BOOLEAN     NOT NULL DEFAULT FALSE,

    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Dedup unique constraint: one row per (recipient, source_event) pair
ALTER TABLE public.notifications
    DROP CONSTRAINT IF EXISTS uq_notifications_dedup;
ALTER TABLE public.notifications
    ADD CONSTRAINT uq_notifications_dedup
    UNIQUE (recipient_id, source_event_id);

-- Indexes
CREATE INDEX IF NOT EXISTS idx_notifications_recipient
    ON public.notifications (recipient_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_notifications_unread
    ON public.notifications (recipient_id, acknowledged)
    WHERE acknowledged = FALSE;

-- Permissions (fully open — backend uses custom JWT, not Supabase Auth)
GRANT SELECT, INSERT, UPDATE, DELETE
    ON public.notifications TO anon, authenticated, service_role;

-- RLS: keep disabled (or use open policy) so custom JWT tokens can read/write
ALTER TABLE public.notifications DISABLE ROW LEVEL SECURITY;

-- Supabase Realtime: broadcast INSERT events to subscribed frontend clients
ALTER PUBLICATION supabase_realtime ADD TABLE public.notifications;


-- ─────────────────────────────────────────────────────────────────────────────
-- DONE — Minimal wizard-ready schema
-- ─────────────────────────────────────────────────────────────────────────────
