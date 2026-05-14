-- ============================================================================
-- RBAC Upgrade Migration
-- Run this in your Supabase SQL Editor to create the new tables required
-- by the upgraded RBAC system (access_engine, audit_logger, break_glass).
-- ============================================================================

-- 1. Multi-role support: user_roles junction table
-- Allows a single user to hold multiple roles (e.g., Nurse + Billing Staff)
CREATE TABLE IF NOT EXISTS user_roles (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id     UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role        TEXT NOT NULL,              -- HospitalRole enum value
    granted_by  UUID REFERENCES users(id),
    granted_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at  TIMESTAMPTZ,               -- NULL = permanent
    is_active   BOOLEAN NOT NULL DEFAULT TRUE,
    UNIQUE(user_id, role)
);

CREATE INDEX IF NOT EXISTS idx_user_roles_user ON user_roles(user_id, is_active);

-- 2. Patient-provider assignments (ownership enforcement)
-- Ensures doctors/nurses can only access patients assigned to them
CREATE TABLE IF NOT EXISTS patient_provider_assignments (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    patient_id      UUID NOT NULL REFERENCES patients(id),
    provider_id     UUID NOT NULL REFERENCES users(id),
    shift_id        UUID,                  -- references shifts(id) when that table exists
    assigned_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    assigned_by     UUID NOT NULL REFERENCES users(id),
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    unassigned_at   TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_ppa_provider ON patient_provider_assignments(provider_id, is_active);
CREATE INDEX IF NOT EXISTS idx_ppa_patient  ON patient_provider_assignments(patient_id, is_active);

-- 3. Break-glass emergency access events
-- Records every emergency override with time-limited tokens
CREATE TABLE IF NOT EXISTS break_glass_events (
    id              UUID PRIMARY KEY,             -- This IS the token
    user_id         UUID NOT NULL REFERENCES users(id),
    patient_id      UUID NOT NULL REFERENCES patients(id),
    reason          TEXT NOT NULL,
    granted_at      TIMESTAMPTZ NOT NULL,
    expires_at      TIMESTAMPTZ NOT NULL,
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    revoked_at      TIMESTAMPTZ,
    revoked_by      UUID REFERENCES users(id)
);

CREATE INDEX IF NOT EXISTS idx_bge_user_patient ON break_glass_events(user_id, patient_id, is_active);

-- 4. Restricted patient access allow-list
-- For VIP, abuse victims, celebrities — explicit allow-list overrides role
ALTER TABLE patients ADD COLUMN IF NOT EXISTS restricted BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE patients ADD COLUMN IF NOT EXISTS restricted_reason TEXT;

CREATE TABLE IF NOT EXISTS patient_restricted_access (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    patient_id  UUID NOT NULL REFERENCES patients(id),
    user_id     UUID NOT NULL REFERENCES users(id),
    granted_by  UUID NOT NULL REFERENCES users(id),
    granted_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at  TIMESTAMPTZ,
    is_active   BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE INDEX IF NOT EXISTS idx_pra_patient ON patient_restricted_access(patient_id, user_id, is_active);

-- 5. HIPAA Audit Log (APPEND-ONLY — no UPDATE or DELETE ever)
CREATE TABLE IF NOT EXISTS access_audit_log (
    id                  UUID PRIMARY KEY,
    user_id             UUID NOT NULL,                    -- No FK — log survives user deletion
    roles               TEXT[] NOT NULL,
    department          TEXT NOT NULL,
    action              TEXT NOT NULL,
    resource_type       TEXT NOT NULL,
    patient_id          UUID,                             -- No FK — log survives patient deletion
    target_department   TEXT,
    decision            TEXT NOT NULL,                    -- ALLOW | DENY | BREAK_GLASS | ESCALATE
    reason              TEXT NOT NULL,
    break_glass_token   UUID,
    ip_address          TEXT NOT NULL DEFAULT '',
    request_id          TEXT NOT NULL DEFAULT '',
    timestamp           TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- HIPAA compliance: absolutely no updates or deletes, ever
ALTER TABLE access_audit_log ENABLE ROW LEVEL SECURITY;

-- Allow insert for authenticated users (service role)
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_policies WHERE tablename = 'access_audit_log' AND policyname = 'audit_insert_only'
    ) THEN
        CREATE POLICY audit_insert_only ON access_audit_log
            FOR INSERT TO authenticated WITH CHECK (true);
    END IF;
END $$;

-- Performance indexes for audit queries
CREATE INDEX IF NOT EXISTS idx_aal_user      ON access_audit_log(user_id, timestamp);
CREATE INDEX IF NOT EXISTS idx_aal_patient   ON access_audit_log(patient_id, timestamp);
CREATE INDEX IF NOT EXISTS idx_aal_decision  ON access_audit_log(decision, timestamp);
CREATE INDEX IF NOT EXISTS idx_aal_timestamp ON access_audit_log(timestamp);

-- 6. Temporal access: shifts table + user account fields
ALTER TABLE users ADD COLUMN IF NOT EXISTS valid_until TIMESTAMPTZ;
ALTER TABLE users ADD COLUMN IF NOT EXISTS is_suspended BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE users ADD COLUMN IF NOT EXISTS suspended_reason TEXT;

CREATE TABLE IF NOT EXISTS shifts (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id     UUID NOT NULL REFERENCES users(id),
    department  TEXT NOT NULL,
    starts_at   TIMESTAMPTZ NOT NULL,
    ends_at     TIMESTAMPTZ NOT NULL,
    is_active   BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE INDEX IF NOT EXISTS idx_shifts_user_active ON shifts(user_id, is_active, ends_at);

-- 7. Backfill user_roles from existing users.role column
-- This ensures existing single-role users are migrated to the junction table
INSERT INTO user_roles (user_id, role, granted_at, is_active)
SELECT id, role, COALESCE(created_at, NOW()), TRUE
FROM users
WHERE id NOT IN (SELECT user_id FROM user_roles)
ON CONFLICT (user_id, role) DO NOTHING;
