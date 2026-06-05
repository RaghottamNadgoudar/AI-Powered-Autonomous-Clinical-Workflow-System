-- ============================================================================
-- FULL SCHEMA RESTORE — Clinical Workflow System
-- Run this in Supabase SQL Editor to recreate all required tables.
-- All statements are idempotent (CREATE TABLE IF NOT EXISTS / ADD COLUMN IF NOT EXISTS).
-- ============================================================================


-- ── 1. CORE INFRASTRUCTURE TABLES ────────────────────────────────────────────

-- system_config: single-row hospital configuration & setup phase tracker
CREATE TABLE IF NOT EXISTS public.system_config (
    id                      SERIAL PRIMARY KEY,
    is_configured           BOOLEAN NOT NULL DEFAULT FALSE,
    phase                   TEXT NOT NULL DEFAULT 'bootstrap',
    hospital_name           TEXT DEFAULT 'My Hospital',
    hospital_domain         TEXT DEFAULT '',
    board_email             TEXT,
    board_password_changed  BOOLEAN DEFAULT FALSE,
    updated_at              TIMESTAMPTZ DEFAULT NOW(),
    created_at              TIMESTAMPTZ DEFAULT NOW()
);
ALTER TABLE public.system_config DISABLE ROW LEVEL SECURITY;
GRANT ALL ON TABLE public.system_config TO anon, authenticated, service_role;
GRANT USAGE, SELECT ON SEQUENCE public.system_config_id_seq TO anon, authenticated, service_role;

-- Seed initial row if missing
INSERT INTO public.system_config (is_configured, phase, hospital_name)
SELECT FALSE, 'bootstrap', 'My Hospital'
WHERE NOT EXISTS (SELECT 1 FROM public.system_config);


-- users: all hospital staff accounts (Board, Doctors, Nurses, etc.)
CREATE TABLE IF NOT EXISTS public.users (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email           TEXT UNIQUE NOT NULL,
    full_name       TEXT NOT NULL,
    role            TEXT NOT NULL DEFAULT 'nurse',
    department      TEXT NOT NULL DEFAULT 'general',
    hashed_password TEXT,
    employee_id     TEXT UNIQUE,
    contact_email   TEXT,
    created_by      TEXT DEFAULT 'system',
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMPTZ DEFAULT NOW(),
    updated_at      TIMESTAMPTZ DEFAULT NOW()
);
-- Optional extra columns added by migrations
ALTER TABLE public.users ADD COLUMN IF NOT EXISTS role_type TEXT NOT NULL DEFAULT 'standard';
ALTER TABLE public.users ADD COLUMN IF NOT EXISTS custom_role_id TEXT;
ALTER TABLE public.users ADD COLUMN IF NOT EXISTS valid_until TIMESTAMPTZ;
ALTER TABLE public.users ADD COLUMN IF NOT EXISTS is_suspended BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE public.users ADD COLUMN IF NOT EXISTS suspended_reason TEXT;
ALTER TABLE public.users DISABLE ROW LEVEL SECURITY;
GRANT ALL ON TABLE public.users TO anon, authenticated, service_role;


-- departments: every hospital department (all dynamic)
CREATE TABLE IF NOT EXISTS public.departments (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    slug            TEXT UNIQUE NOT NULL,
    display_name    TEXT NOT NULL,
    description     TEXT DEFAULT '',
    agent_type      TEXT NOT NULL DEFAULT 'dynamic',
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    created_by      TEXT DEFAULT 'system',
    created_at      TIMESTAMPTZ DEFAULT NOW(),
    updated_at      TIMESTAMPTZ DEFAULT NOW()
);
-- Optional column added by add_department_type_column migration
ALTER TABLE public.departments ADD COLUMN IF NOT EXISTS department_type TEXT DEFAULT 'general';
ALTER TABLE public.departments DISABLE ROW LEVEL SECURITY;
GRANT ALL ON TABLE public.departments TO anon, authenticated, service_role;


-- department_tables: registry of CSV-imported tables per department
CREATE TABLE IF NOT EXISTS public.department_tables (
    id              SERIAL PRIMARY KEY,
    department_slug TEXT NOT NULL,
    table_name      TEXT NOT NULL,
    csv_source      TEXT,
    description     TEXT DEFAULT '',
    row_count       INTEGER DEFAULT 0,
    created_at      TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE (department_slug, table_name)
);
ALTER TABLE public.department_tables DISABLE ROW LEVEL SECURITY;
GRANT ALL ON TABLE public.department_tables TO anon, authenticated, service_role;
GRANT USAGE, SELECT ON SEQUENCE public.department_tables_id_seq TO anon, authenticated, service_role;


-- dynamic_agents: Admin-created external DB agents
CREATE TABLE IF NOT EXISTS public.dynamic_agents (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    department  TEXT UNIQUE NOT NULL,
    config      JSONB DEFAULT '{}',
    is_active   BOOLEAN NOT NULL DEFAULT TRUE,
    created_at  TIMESTAMPTZ DEFAULT NOW()
);
ALTER TABLE public.dynamic_agents DISABLE ROW LEVEL SECURITY;
GRANT ALL ON TABLE public.dynamic_agents TO anon, authenticated, service_role;


-- persona_constraints: per-user RBAC department restrictions
CREATE TABLE IF NOT EXISTS public.persona_constraints (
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


-- ── 2. AUDIT TABLES ───────────────────────────────────────────────────────────

-- audit_logs: request/action audit trail (append-only)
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


-- ── 3. CLINICAL TABLES ────────────────────────────────────────────────────────

-- patients: patient demographics
-- NOTE: admission_agent.py reads/writes "dob" (text) directly — keep both dob + date_of_birth.
CREATE TABLE IF NOT EXISTS public.patients (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    patient_id          TEXT UNIQUE NOT NULL,
    full_name           TEXT NOT NULL,
    date_of_birth       DATE,
    dob                 TEXT,           -- used directly by admission_agent.py
    gender              TEXT,
    blood_type          TEXT,
    contact_phone       TEXT,
    contact_email       TEXT,
    address             TEXT,
    emergency_contact   TEXT,
    insurance_provider  TEXT,
    insurance_id        TEXT,
    allergies           TEXT[],
    medical_notes       TEXT,
    status              TEXT DEFAULT 'active',
    restricted          BOOLEAN NOT NULL DEFAULT FALSE,
    restricted_reason   TEXT,
    created_at          TIMESTAMPTZ DEFAULT NOW(),
    updated_at          TIMESTAMPTZ DEFAULT NOW()
);
ALTER TABLE public.patients DISABLE ROW LEVEL SECURITY;
GRANT ALL ON TABLE public.patients TO anon, authenticated, service_role;


-- encounters: clinical visit lifecycle
CREATE TABLE IF NOT EXISTS public.encounters (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    encounter_id        TEXT UNIQUE NOT NULL,
    patient_id          TEXT NOT NULL,
    admission_id        TEXT,           -- links back to admissions.admission_id
    provider_id         TEXT,
    provider_name       TEXT,
    facility_department TEXT,
    encounter_type      TEXT,
    encounter_date      TIMESTAMPTZ DEFAULT NOW(),
    chief_complaint     TEXT,
    diagnosis           TEXT,
    diagnosis_codes     TEXT[] DEFAULT '{}',  -- ICD-10 codes array used by encounter_service.py
    notes               TEXT,
    status              TEXT DEFAULT 'open',
    created_by          TEXT DEFAULT 'system',
    closed_at           TIMESTAMPTZ,
    discharge_date      TIMESTAMPTZ,
    discharge_summary   TEXT,
    created_at          TIMESTAMPTZ DEFAULT NOW(),
    updated_at          TIMESTAMPTZ DEFAULT NOW()
);
ALTER TABLE public.encounters DISABLE ROW LEVEL SECURITY;
GRANT ALL ON TABLE public.encounters TO anon, authenticated, service_role;


-- admissions: inpatient admission records
CREATE TABLE IF NOT EXISTS public.admissions (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    admission_id        TEXT UNIQUE NOT NULL,
    patient_id          TEXT NOT NULL,
    department          TEXT,
    bed_id              TEXT,
    attending_physician TEXT,
    admitted_by         TEXT,           -- user_id of staff who admitted (from admission_agent.py)
    chief_complaint     TEXT,
    diagnosis           TEXT,
    acuity_score        INTEGER,
    admission_status    TEXT DEFAULT 'active',
    admission_datetime  TIMESTAMPTZ DEFAULT NOW(),
    discharge_datetime  TIMESTAMPTZ,
    created_at          TIMESTAMPTZ DEFAULT NOW(),
    updated_at          TIMESTAMPTZ DEFAULT NOW()
);
ALTER TABLE public.admissions DISABLE ROW LEVEL SECURITY;
GRANT ALL ON TABLE public.admissions TO anon, authenticated, service_role;


-- labresults: laboratory test results
CREATE TABLE IF NOT EXISTS public.labresults (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    lab_id          TEXT UNIQUE NOT NULL,
    patient_id      TEXT NOT NULL,
    ordered_by      TEXT,
    test_name       TEXT NOT NULL,
    result_value    TEXT,
    unit            TEXT,
    reference_range TEXT,
    status          TEXT DEFAULT 'pending',
    ordered_at      TIMESTAMPTZ DEFAULT NOW(),
    resulted_at     TIMESTAMPTZ,
    notes           TEXT,
    created_at      TIMESTAMPTZ DEFAULT NOW()
);
ALTER TABLE public.labresults DISABLE ROW LEVEL SECURITY;
GRANT ALL ON TABLE public.labresults TO anon, authenticated, service_role;


-- radiology: imaging study records
CREATE TABLE IF NOT EXISTS public.radiology (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    study_id        TEXT UNIQUE NOT NULL,
    patient_id      TEXT NOT NULL,
    ordered_by      TEXT,
    modality        TEXT,
    body_part       TEXT,
    indication      TEXT,
    findings        TEXT,
    impression      TEXT,
    status          TEXT DEFAULT 'pending',
    ordered_at      TIMESTAMPTZ DEFAULT NOW(),
    performed_at    TIMESTAMPTZ,
    reported_at     TIMESTAMPTZ,
    created_at      TIMESTAMPTZ DEFAULT NOW()
);
ALTER TABLE public.radiology DISABLE ROW LEVEL SECURITY;
GRANT ALL ON TABLE public.radiology TO anon, authenticated, service_role;


-- prescriptions: medication prescriptions
CREATE TABLE IF NOT EXISTS public.prescriptions (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    rx_id           TEXT UNIQUE NOT NULL,
    patient_id      TEXT NOT NULL,
    prescriber_id   TEXT,
    prescriber_name TEXT,
    medication_name TEXT NOT NULL,
    dosage          TEXT,
    frequency       TEXT,
    duration        TEXT,
    instructions    TEXT,
    status          TEXT DEFAULT 'active',
    prescribed_at   TIMESTAMPTZ DEFAULT NOW(),
    filled_at       TIMESTAMPTZ,
    created_at      TIMESTAMPTZ DEFAULT NOW()
);
ALTER TABLE public.prescriptions DISABLE ROW LEVEL SECURITY;
GRANT ALL ON TABLE public.prescriptions TO anon, authenticated, service_role;


-- ── 4. BILLING & FINANCIAL TABLES ─────────────────────────────────────────────

-- encounter_billing: line items charged per encounter (fee sheet)
CREATE TABLE IF NOT EXISTS public.encounter_billing (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    encounter_id        TEXT NOT NULL,
    patient_id          TEXT NOT NULL,
    code_type           TEXT,           -- CPT, HCPCS, ICD10, etc.
    code                TEXT,
    code_text           TEXT,
    modifier            TEXT,
    units               INTEGER DEFAULT 1,
    fee                 NUMERIC(12,2) DEFAULT 0,
    status              TEXT DEFAULT 'pending',
    insurance_policy_id TEXT,
    authorized          BOOLEAN DEFAULT FALSE,
    billed_at           TIMESTAMPTZ,
    created_by          TEXT DEFAULT 'system',
    created_at          TIMESTAMPTZ DEFAULT NOW()
);
ALTER TABLE public.encounter_billing DISABLE ROW LEVEL SECURITY;
GRANT ALL ON TABLE public.encounter_billing TO anon, authenticated, service_role;


-- billing: invoice records per patient
CREATE TABLE IF NOT EXISTS public.billing (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    invoice_id          TEXT UNIQUE NOT NULL,
    patient_id          TEXT NOT NULL,
    total_amount        NUMERIC(12,2) DEFAULT 0,
    status              TEXT DEFAULT 'pending',
    due_date            DATE,
    insurance_provider  TEXT,
    created_at          TIMESTAMPTZ DEFAULT NOW(),
    updated_at          TIMESTAMPTZ DEFAULT NOW()
);
ALTER TABLE public.billing DISABLE ROW LEVEL SECURITY;
GRANT ALL ON TABLE public.billing TO anon, authenticated, service_role;


-- claims: insurance claims submitted per encounter
CREATE TABLE IF NOT EXISTS public.claims (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    claim_id                TEXT UNIQUE NOT NULL,
    patient_id              TEXT NOT NULL,
    encounter_id            TEXT,
    insurance_policy_id     TEXT,
    total_charge            NUMERIC(12,2) DEFAULT 0,
    total_paid              NUMERIC(12,2) DEFAULT 0,
    total_adjusted          NUMERIC(12,2) DEFAULT 0,
    balance                 NUMERIC(12,2) DEFAULT 0,
    insurance_responsibility NUMERIC(12,2) DEFAULT 0,
    patient_responsibility  NUMERIC(12,2) DEFAULT 0,
    status                  TEXT DEFAULT 'draft',
    submitted_at            TIMESTAMPTZ,
    adjudicated_at          TIMESTAMPTZ,
    created_by              TEXT DEFAULT 'system',
    created_at              TIMESTAMPTZ DEFAULT NOW(),
    updated_at              TIMESTAMPTZ DEFAULT NOW()
);
ALTER TABLE public.claims DISABLE ROW LEVEL SECURITY;
GRANT ALL ON TABLE public.claims TO anon, authenticated, service_role;


-- claim_line_items: individual procedure codes on a claim
CREATE TABLE IF NOT EXISTS public.claim_line_items (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    claim_id    TEXT NOT NULL,
    cpt_code    TEXT,
    description TEXT,
    quantity    INTEGER DEFAULT 1,
    unit_charge NUMERIC(12,2),
    total_charge NUMERIC(12,2),
    status      TEXT DEFAULT 'pending',
    created_at  TIMESTAMPTZ DEFAULT NOW()
);
ALTER TABLE public.claim_line_items DISABLE ROW LEVEL SECURITY;
GRANT ALL ON TABLE public.claim_line_items TO anon, authenticated, service_role;


-- claim_transactions: payment/adjustment ledger (mirrors OpenEMR ar_activity)
CREATE TABLE IF NOT EXISTS public.claim_transactions (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    claim_id            TEXT NOT NULL,
    transaction_type    TEXT DEFAULT 'payment',
    amount              NUMERIC(12,2) NOT NULL,
    reason_code         TEXT,
    remark_code         TEXT,
    payer_type          TEXT DEFAULT 'insurance',
    posted_at           TIMESTAMPTZ DEFAULT NOW(),
    posted_by           TEXT DEFAULT 'system',
    notes               TEXT
);
ALTER TABLE public.claim_transactions DISABLE ROW LEVEL SECURITY;
GRANT ALL ON TABLE public.claim_transactions TO anon, authenticated, service_role;


-- claim_status_history: audit trail of claim status transitions
CREATE TABLE IF NOT EXISTS public.claim_status_history (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    claim_id    TEXT NOT NULL,
    old_status  TEXT,
    new_status  TEXT NOT NULL,
    changed_by  TEXT DEFAULT 'system',
    changed_at  TIMESTAMPTZ DEFAULT NOW(),
    notes       TEXT
);
ALTER TABLE public.claim_status_history DISABLE ROW LEVEL SECURITY;
GRANT ALL ON TABLE public.claim_status_history TO anon, authenticated, service_role;


-- payments: payment records
CREATE TABLE IF NOT EXISTS public.payments (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    payment_id      TEXT UNIQUE NOT NULL,
    claim_id        TEXT NOT NULL,
    patient_id      TEXT,
    amount          NUMERIC(12,2) NOT NULL,
    payer_type      TEXT DEFAULT 'patient',
    transaction_type TEXT DEFAULT 'payment',
    payment_method  TEXT,
    reference_number TEXT,
    notes           TEXT,
    posted_at       TIMESTAMPTZ DEFAULT NOW(),
    created_at      TIMESTAMPTZ DEFAULT NOW()
);
ALTER TABLE public.payments DISABLE ROW LEVEL SECURITY;
GRANT ALL ON TABLE public.payments TO anon, authenticated, service_role;


-- ── 5. INSURANCE & AUTHORIZATION TABLES ──────────────────────────────────────

-- insurance_policies: patient insurance coverage records
-- NOTE: insurance_service.py uses provider_name (not insurer_name) — trigger auto-fills insurer_name.
CREATE TABLE IF NOT EXISTS public.insurance_policies (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    policy_id               TEXT UNIQUE NOT NULL,
    patient_id              TEXT NOT NULL,
    insurer_name            TEXT DEFAULT '',      -- auto-filled from provider_name via trigger
    provider_name           TEXT,                 -- primary field used by insurance_service.py
    plan_name               TEXT DEFAULT '',
    policy_number           TEXT,
    group_number            TEXT,
    subscriber_name         TEXT,
    subscriber_relationship TEXT DEFAULT 'self',
    subscriber_dob          DATE,
    effective_date          DATE,
    expiry_date             DATE,
    end_date                DATE,                 -- used by insurance_service.py deactivate_policy()
    type                    TEXT DEFAULT 'primary',
    copay                   NUMERIC(8,2) DEFAULT 0,
    deductible              NUMERIC(10,2) DEFAULT 0,
    deductible_met          NUMERIC(10,2) DEFAULT 0,
    coinsurance_pct         NUMERIC(5,2) DEFAULT 20,
    oop_max                 NUMERIC(10,2) DEFAULT 0,
    oop_spent               NUMERIC(10,2) DEFAULT 0,
    coverage_type           TEXT DEFAULT 'PPO',
    in_network              BOOLEAN DEFAULT TRUE,
    is_active               BOOLEAN DEFAULT TRUE,
    status                  TEXT DEFAULT 'active',
    created_by              TEXT DEFAULT 'system',
    last_verified_at        TIMESTAMPTZ,
    created_at              TIMESTAMPTZ DEFAULT NOW(),
    updated_at              TIMESTAMPTZ DEFAULT NOW()
);
-- Trigger: auto-fill insurer_name from provider_name if not provided
CREATE OR REPLACE FUNCTION public.fn_insurance_fill_insurer_name()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.insurer_name IS NULL OR NEW.insurer_name = '' THEN
        NEW.insurer_name := COALESCE(NEW.provider_name, '');
    END IF;
    RETURN NEW;
END;
$$;
DROP TRIGGER IF EXISTS trg_insurance_fill_insurer_name ON public.insurance_policies;
CREATE TRIGGER trg_insurance_fill_insurer_name
    BEFORE INSERT OR UPDATE ON public.insurance_policies
    FOR EACH ROW EXECUTE FUNCTION public.fn_insurance_fill_insurer_name();
ALTER TABLE public.insurance_policies DISABLE ROW LEVEL SECURITY;
GRANT ALL ON TABLE public.insurance_policies TO anon, authenticated, service_role;


-- prior_authorizations: PA requests for CPT codes
CREATE TABLE IF NOT EXISTS public.prior_authorizations (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    auth_id         TEXT UNIQUE NOT NULL,
    patient_id      TEXT NOT NULL,
    encounter_id    TEXT,
    policy_id       TEXT,
    cpt_code        TEXT,
    icd10_code      TEXT,
    requested_by    TEXT,
    status          TEXT DEFAULT 'PENDING',
    auth_number     TEXT,
    auth_expiry     DATE,
    denial_reason   TEXT,
    requested_at    TIMESTAMPTZ DEFAULT NOW(),
    decided_at      TIMESTAMPTZ,
    expires_at      TIMESTAMPTZ,
    notes           TEXT,
    created_at      TIMESTAMPTZ DEFAULT NOW()
);
ALTER TABLE public.prior_authorizations DISABLE ROW LEVEL SECURITY;
GRANT ALL ON TABLE public.prior_authorizations TO anon, authenticated, service_role;


-- cpt_pa_requirements: reference table — which CPT codes need prior auth
CREATE TABLE IF NOT EXISTS public.cpt_pa_requirements (
    id              SERIAL PRIMARY KEY,
    cpt_code        TEXT UNIQUE NOT NULL,
    description     TEXT NOT NULL,
    requires_pa     BOOLEAN NOT NULL DEFAULT TRUE,
    category        TEXT,
    suggested_action TEXT,
    created_at      TIMESTAMPTZ DEFAULT NOW()
);
ALTER TABLE public.cpt_pa_requirements DISABLE ROW LEVEL SECURITY;
GRANT ALL ON TABLE public.cpt_pa_requirements TO anon, authenticated, service_role;
GRANT USAGE, SELECT ON SEQUENCE public.cpt_pa_requirements_id_seq TO anon, authenticated, service_role;


-- ── 6. DENIAL MANAGEMENT TABLES ──────────────────────────────────────────────

-- denial_reason_codes: ANSI X12 835 standard denial code reference
CREATE TABLE IF NOT EXISTS public.denial_reason_codes (
    id              SERIAL PRIMARY KEY,
    code            TEXT UNIQUE NOT NULL,
    description     TEXT NOT NULL,
    category        TEXT,           -- CO, PR, OA
    suggested_action TEXT,
    created_at      TIMESTAMPTZ DEFAULT NOW()
);
ALTER TABLE public.denial_reason_codes DISABLE ROW LEVEL SECURITY;
GRANT ALL ON TABLE public.denial_reason_codes TO anon, authenticated, service_role;
GRANT USAGE, SELECT ON SEQUENCE public.denial_reason_codes_id_seq TO anon, authenticated, service_role;


-- claim_denials: denial records per claim
CREATE TABLE IF NOT EXISTS public.claim_denials (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    denial_id           TEXT UNIQUE NOT NULL,
    claim_id            TEXT NOT NULL,
    denial_code         TEXT,
    denial_reason       TEXT,
    corrective_action   TEXT,
    action_taken        TEXT,
    resolved_at         TIMESTAMPTZ,
    resolved_by         TEXT,
    created_at          TIMESTAMPTZ DEFAULT NOW()
);
ALTER TABLE public.claim_denials DISABLE ROW LEVEL SECURITY;
GRANT ALL ON TABLE public.claim_denials TO anon, authenticated, service_role;


-- denial_records: legacy denial tracking (used by config_agent schema)
CREATE TABLE IF NOT EXISTS public.denial_records (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    denial_id       TEXT UNIQUE NOT NULL,
    claim_id        TEXT NOT NULL,
    patient_id      TEXT,
    denial_code     TEXT,
    denial_reason   TEXT,
    appeal_deadline TIMESTAMPTZ,
    appeal_status   TEXT,
    appealed_at     TIMESTAMPTZ,
    resolved_at     TIMESTAMPTZ,
    notes           TEXT,
    created_at      TIMESTAMPTZ DEFAULT NOW()
);
ALTER TABLE public.denial_records DISABLE ROW LEVEL SECURITY;
GRANT ALL ON TABLE public.denial_records TO anon, authenticated, service_role;


-- ── 7. DEPARTMENT-SPECIFIC TABLES ─────────────────────────────────────────────

-- icubeds: ICU bed management
CREATE TABLE IF NOT EXISTS public.icubeds (
    _import_id          SERIAL PRIMARY KEY,
    bed_id              TEXT,
    bed_number          TEXT,
    ward                TEXT,
    department          TEXT DEFAULT 'icu',
    bed_type            TEXT DEFAULT 'icu',
    icubeds_status      TEXT DEFAULT 'available'
                            CHECK (icubeds_status IN ('available', 'occupied', 'maintenance')),
    patient_id          TEXT,
    admission_datetime  TEXT,
    discharge_datetime  TEXT,
    ventilator_required BOOLEAN DEFAULT FALSE,
    ventilator_equipped BOOLEAN DEFAULT FALSE,
    monitor_equipped    BOOLEAN DEFAULT TRUE,
    acuity_score        INTEGER DEFAULT 1 CHECK (acuity_score BETWEEN 1 AND 10),
    attending_nurse     TEXT,
    attending_doctor    TEXT,
    notes               TEXT,
    last_updated        TIMESTAMPTZ DEFAULT NOW(),
    created_at          TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_icubeds_status    ON public.icubeds (icubeds_status);
CREATE INDEX IF NOT EXISTS idx_icubeds_ward      ON public.icubeds (ward);
CREATE INDEX IF NOT EXISTS idx_icubeds_acuity    ON public.icubeds (acuity_score DESC);
CREATE INDEX IF NOT EXISTS idx_icubeds_patient   ON public.icubeds (patient_id);
ALTER TABLE public.icubeds DISABLE ROW LEVEL SECURITY;
GRANT ALL ON TABLE public.icubeds TO anon, authenticated, service_role;
GRANT USAGE, SELECT ON SEQUENCE public.icubeds__import_id_seq TO anon, authenticated, service_role;


-- erbeds: Emergency Room bed management
CREATE TABLE IF NOT EXISTS public.erbeds (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    bed_id          TEXT UNIQUE NOT NULL,
    patient_id      TEXT,
    triage_level    INTEGER,
    chief_complaint TEXT,
    assigned_nurse  TEXT,
    assigned_doctor TEXT,
    erbeds_status   TEXT DEFAULT 'available',
    wait_time_mins  INTEGER,
    notes           TEXT,
    last_updated    TIMESTAMPTZ DEFAULT NOW(),
    created_at      TIMESTAMPTZ DEFAULT NOW()
);
ALTER TABLE public.erbeds DISABLE ROW LEVEL SECURITY;
GRANT ALL ON TABLE public.erbeds TO anon, authenticated, service_role;


-- pharmacy: medication inventory
CREATE TABLE IF NOT EXISTS public.pharmacy (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    item_id         TEXT UNIQUE NOT NULL,
    medication_name TEXT NOT NULL,
    generic_name    TEXT,
    strength        TEXT,
    form            TEXT,
    quantity_on_hand INTEGER DEFAULT 0,
    reorder_level   INTEGER DEFAULT 10,
    supplier        TEXT,
    lot_number      TEXT,
    expiry_date     DATE,
    status          TEXT DEFAULT 'in_stock',
    last_updated    TIMESTAMPTZ DEFAULT NOW(),
    created_at      TIMESTAMPTZ DEFAULT NOW()
);
ALTER TABLE public.pharmacy DISABLE ROW LEVEL SECURITY;
GRANT ALL ON TABLE public.pharmacy TO anon, authenticated, service_role;


-- ── 8. RBAC TABLES ───────────────────────────────────────────────────────────

-- shifts: temporal shift scheduling
CREATE TABLE IF NOT EXISTS public.shifts (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id     UUID NOT NULL,
    department  TEXT NOT NULL,
    starts_at   TIMESTAMPTZ NOT NULL,
    ends_at     TIMESTAMPTZ NOT NULL,
    is_active   BOOLEAN NOT NULL DEFAULT TRUE
);
CREATE INDEX IF NOT EXISTS idx_shifts_user_active ON public.shifts(user_id, is_active, ends_at);
ALTER TABLE public.shifts DISABLE ROW LEVEL SECURITY;
GRANT ALL ON TABLE public.shifts TO anon, authenticated, service_role;


-- ── 9. DB TRIGGERS & FUNCTIONS ──────────────────────────────────────────────────

-- Auto-sync patients.insurance_provider whenever insurance_policies is inserted/updated
CREATE OR REPLACE FUNCTION public.sync_patient_insurance_provider()
RETURNS TRIGGER AS $$
BEGIN
    IF (NEW.is_active = true OR NEW.status = 'active') THEN
        UPDATE public.patients
        SET insurance_provider = COALESCE(NEW.insurer_name, NEW.provider_name),
            insurance_id       = NEW.policy_number,
            updated_at         = NOW()
        WHERE patient_id = NEW.patient_id
          AND (insurance_provider IS NULL OR insurance_provider = '' OR insurance_provider IS DISTINCT FROM COALESCE(NEW.insurer_name, NEW.provider_name));
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_sync_patient_insurance ON public.insurance_policies;
CREATE TRIGGER trg_sync_patient_insurance
AFTER INSERT OR UPDATE ON public.insurance_policies
FOR EACH ROW EXECUTE FUNCTION public.sync_patient_insurance_provider();


-- ── 10. GRANT ALL SEQUENCES ───────────────────────────────────────────────────
DO $$
DECLARE seq_name TEXT;
BEGIN
    FOR seq_name IN
        SELECT sequence_name FROM information_schema.sequences WHERE sequence_schema = 'public'
    LOOP
        EXECUTE 'GRANT USAGE, SELECT ON SEQUENCE public.' || quote_ident(seq_name) || ' TO anon, authenticated, service_role;';
    END LOOP;
END $$;


-- ── 11. RELOAD POSTGREST SCHEMA CACHE ────────────────────────────────────────

SELECT pg_notify('pgrst', 'reload schema');
