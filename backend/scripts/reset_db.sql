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
-- DONE — Minimal wizard-ready schema
--
-- Tables created:  system_config · users · departments
-- Seed data:       system_config row (phase=bootstrap) + 2 system departments
--
-- Next tables created automatically by the backend when needed:
--   department_tables  — after wizard data_import phase
--   persona_constraints — after first HR agent onboarding
--   access_audit_logs  — on first RBAC decision
--   emergency_access_overrides — on first break-glass event
--   custom_roles       — when Board creates a custom role
--   audit_logs         — general application audit trail
--   patients, admissions, encounters, prescriptions, billing — clinical ops
--   <dept>_rows tables — created dynamically when CSVs are uploaded
-- ─────────────────────────────────────────────────────────────────────────────
