"""
Full schema migration — applies all required tables and missing columns.
Run: python scripts/apply_schema.py
"""
import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))

from dotenv import load_dotenv
load_dotenv(pathlib.Path(__file__).parent.parent.parent / ".env")

import os, psycopg2

DB_URL = os.getenv("SUPABASE_DB_URL", "")
if not DB_URL:
    print("ERROR: SUPABASE_DB_URL not set in .env"); sys.exit(1)

conn = psycopg2.connect(DB_URL, connect_timeout=15)
conn.autocommit = True
cur = conn.cursor()

STATEMENTS = [
    # ── system_config missing columns
    "ALTER TABLE public.system_config ADD COLUMN IF NOT EXISTS hospital_address TEXT DEFAULT ''",
    "ALTER TABLE public.system_config ADD COLUMN IF NOT EXISTS hospital_phone TEXT DEFAULT ''",
    "ALTER TABLE public.system_config ADD COLUMN IF NOT EXISTS board_password_changed BOOLEAN DEFAULT FALSE",

    # ── users missing columns (must_change_password is the critical one)
    "ALTER TABLE public.users ADD COLUMN IF NOT EXISTS must_change_password BOOLEAN NOT NULL DEFAULT FALSE",
    "ALTER TABLE public.users ADD COLUMN IF NOT EXISTS role_type TEXT NOT NULL DEFAULT 'standard'",
    "ALTER TABLE public.users ADD COLUMN IF NOT EXISTS custom_role_id TEXT",
    "ALTER TABLE public.users ADD COLUMN IF NOT EXISTS is_suspended BOOLEAN NOT NULL DEFAULT FALSE",
    "ALTER TABLE public.users ADD COLUMN IF NOT EXISTS suspended_reason TEXT",

    # ── department_tables missing columns
    "ALTER TABLE public.department_tables ADD COLUMN IF NOT EXISTS csv_source TEXT",
    "ALTER TABLE public.department_tables ADD COLUMN IF NOT EXISTS description TEXT DEFAULT ''",
    "ALTER TABLE public.department_tables ADD COLUMN IF NOT EXISTS row_count INTEGER DEFAULT 0",
    "ALTER TABLE public.department_tables ADD COLUMN IF NOT EXISTS columns JSONB DEFAULT '[]'",

    # ── departments missing column
    "ALTER TABLE public.departments ADD COLUMN IF NOT EXISTS department_type TEXT DEFAULT 'general'",

    # ── audit_logs (recreate-safe)
    """CREATE TABLE IF NOT EXISTS public.audit_logs (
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
    )""",
    "ALTER TABLE public.audit_logs DISABLE ROW LEVEL SECURITY",
    "GRANT ALL ON TABLE public.audit_logs TO anon, authenticated, service_role",

    # ── access_audit_logs
    """CREATE TABLE IF NOT EXISTS public.access_audit_logs (
        id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id         TEXT NOT NULL,
        user_role       TEXT NOT NULL,
        user_department TEXT NOT NULL,
        action          TEXT NOT NULL,
        resource_type   TEXT NOT NULL,
        resource_id     TEXT,
        target_department TEXT NOT NULL,
        access_level    TEXT NOT NULL,
        granted         BOOLEAN NOT NULL,
        denial_reason   TEXT,
        ip_address      TEXT,
        user_agent      TEXT,
        timestamp       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        metadata        JSONB
    )""",
    "ALTER TABLE public.access_audit_logs DISABLE ROW LEVEL SECURITY",
    "GRANT ALL ON TABLE public.access_audit_logs TO anon, authenticated, service_role",

    # ── patients
    """CREATE TABLE IF NOT EXISTS public.patients (
        id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        patient_id          TEXT UNIQUE NOT NULL,
        full_name           TEXT NOT NULL,
        date_of_birth       DATE,
        gender              TEXT,
        contact_phone       TEXT,
        contact_email       TEXT,
        address             TEXT,
        blood_type          TEXT,
        allergies           TEXT[],
        emergency_contact   TEXT,
        insurance_id        TEXT,
        restricted          BOOLEAN NOT NULL DEFAULT FALSE,
        restricted_reason   TEXT,
        created_at          TIMESTAMPTZ DEFAULT NOW(),
        updated_at          TIMESTAMPTZ DEFAULT NOW()
    )""",
    "ALTER TABLE public.patients DISABLE ROW LEVEL SECURITY",
    "GRANT ALL ON TABLE public.patients TO anon, authenticated, service_role",

    # ── encounters
    """CREATE TABLE IF NOT EXISTS public.encounters (
        id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        encounter_id        TEXT UNIQUE NOT NULL,
        patient_id          TEXT NOT NULL,
        provider_id         TEXT,
        provider_name       TEXT,
        facility_department TEXT,
        encounter_type      TEXT,
        encounter_date      TIMESTAMPTZ DEFAULT NOW(),
        chief_complaint     TEXT,
        diagnosis           TEXT,
        notes               TEXT,
        status              TEXT DEFAULT 'active',
        discharge_date      TIMESTAMPTZ,
        discharge_summary   TEXT,
        created_at          TIMESTAMPTZ DEFAULT NOW(),
        updated_at          TIMESTAMPTZ DEFAULT NOW()
    )""",
    "ALTER TABLE public.encounters DISABLE ROW LEVEL SECURITY",
    "GRANT ALL ON TABLE public.encounters TO anon, authenticated, service_role",

    # ── admissions
    """CREATE TABLE IF NOT EXISTS public.admissions (
        id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        admission_id        TEXT UNIQUE NOT NULL,
        patient_id          TEXT NOT NULL,
        department          TEXT,
        bed_id              TEXT,
        attending_physician TEXT,
        chief_complaint     TEXT,
        diagnosis           TEXT,
        acuity_score        INTEGER,
        admission_status    TEXT DEFAULT 'active',
        admission_datetime  TIMESTAMPTZ DEFAULT NOW(),
        discharge_datetime  TIMESTAMPTZ,
        created_at          TIMESTAMPTZ DEFAULT NOW(),
        updated_at          TIMESTAMPTZ DEFAULT NOW()
    )""",
    "ALTER TABLE public.admissions DISABLE ROW LEVEL SECURITY",
    "GRANT ALL ON TABLE public.admissions TO anon, authenticated, service_role",

    # ── prescriptions
    """CREATE TABLE IF NOT EXISTS public.prescriptions (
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
    )""",
    "ALTER TABLE public.prescriptions DISABLE ROW LEVEL SECURITY",
    "GRANT ALL ON TABLE public.prescriptions TO anon, authenticated, service_role",

    # ── labresults
    """CREATE TABLE IF NOT EXISTS public.labresults (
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
    )""",
    "ALTER TABLE public.labresults DISABLE ROW LEVEL SECURITY",
    "GRANT ALL ON TABLE public.labresults TO anon, authenticated, service_role",

    # ── radiology
    """CREATE TABLE IF NOT EXISTS public.radiology (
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
    )""",
    "ALTER TABLE public.radiology DISABLE ROW LEVEL SECURITY",
    "GRANT ALL ON TABLE public.radiology TO anon, authenticated, service_role",

    # ── billing
    """CREATE TABLE IF NOT EXISTS public.billing (
        id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        invoice_id          TEXT UNIQUE NOT NULL,
        patient_id          TEXT NOT NULL,
        total_amount        NUMERIC(12,2) DEFAULT 0,
        status              TEXT DEFAULT 'pending',
        due_date            DATE,
        insurance_provider  TEXT,
        created_at          TIMESTAMPTZ DEFAULT NOW(),
        updated_at          TIMESTAMPTZ DEFAULT NOW()
    )""",
    "ALTER TABLE public.billing DISABLE ROW LEVEL SECURITY",
    "GRANT ALL ON TABLE public.billing TO anon, authenticated, service_role",

    # ── encounter_billing
    """CREATE TABLE IF NOT EXISTS public.encounter_billing (
        id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        encounter_id        TEXT NOT NULL,
        patient_id          TEXT NOT NULL,
        code_type           TEXT,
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
    )""",
    "ALTER TABLE public.encounter_billing DISABLE ROW LEVEL SECURITY",
    "GRANT ALL ON TABLE public.encounter_billing TO anon, authenticated, service_role",

    # ── claims
    """CREATE TABLE IF NOT EXISTS public.claims (
        id                       UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        claim_id                 TEXT UNIQUE NOT NULL,
        patient_id               TEXT NOT NULL,
        encounter_id             TEXT,
        insurance_policy_id      TEXT,
        total_charge             NUMERIC(12,2) DEFAULT 0,
        total_paid               NUMERIC(12,2) DEFAULT 0,
        total_adjusted           NUMERIC(12,2) DEFAULT 0,
        balance                  NUMERIC(12,2) DEFAULT 0,
        insurance_responsibility NUMERIC(12,2) DEFAULT 0,
        patient_responsibility   NUMERIC(12,2) DEFAULT 0,
        status                   TEXT DEFAULT 'draft',
        submitted_at             TIMESTAMPTZ,
        adjudicated_at           TIMESTAMPTZ,
        created_by               TEXT DEFAULT 'system',
        created_at               TIMESTAMPTZ DEFAULT NOW(),
        updated_at               TIMESTAMPTZ DEFAULT NOW()
    )""",
    "ALTER TABLE public.claims DISABLE ROW LEVEL SECURITY",
    "GRANT ALL ON TABLE public.claims TO anon, authenticated, service_role",

    # ── claim_line_items
    """CREATE TABLE IF NOT EXISTS public.claim_line_items (
        id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        claim_id     TEXT NOT NULL,
        cpt_code     TEXT,
        description  TEXT,
        quantity     INTEGER DEFAULT 1,
        unit_charge  NUMERIC(12,2),
        total_charge NUMERIC(12,2),
        status       TEXT DEFAULT 'pending',
        created_at   TIMESTAMPTZ DEFAULT NOW()
    )""",
    "ALTER TABLE public.claim_line_items DISABLE ROW LEVEL SECURITY",
    "GRANT ALL ON TABLE public.claim_line_items TO anon, authenticated, service_role",

    # ── claim_transactions
    """CREATE TABLE IF NOT EXISTS public.claim_transactions (
        id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        claim_id         TEXT NOT NULL,
        transaction_type TEXT DEFAULT 'payment',
        amount           NUMERIC(12,2) NOT NULL,
        reason_code      TEXT,
        remark_code      TEXT,
        payer_type       TEXT DEFAULT 'insurance',
        posted_at        TIMESTAMPTZ DEFAULT NOW(),
        posted_by        TEXT DEFAULT 'system',
        notes            TEXT
    )""",
    "ALTER TABLE public.claim_transactions DISABLE ROW LEVEL SECURITY",
    "GRANT ALL ON TABLE public.claim_transactions TO anon, authenticated, service_role",

    # ── claim_status_history
    """CREATE TABLE IF NOT EXISTS public.claim_status_history (
        id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        claim_id    TEXT NOT NULL,
        old_status  TEXT,
        new_status  TEXT NOT NULL,
        changed_by  TEXT DEFAULT 'system',
        changed_at  TIMESTAMPTZ DEFAULT NOW(),
        notes       TEXT
    )""",
    "ALTER TABLE public.claim_status_history DISABLE ROW LEVEL SECURITY",
    "GRANT ALL ON TABLE public.claim_status_history TO anon, authenticated, service_role",

    # ── claim_denials
    """CREATE TABLE IF NOT EXISTS public.claim_denials (
        id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        denial_id         TEXT UNIQUE NOT NULL,
        claim_id          TEXT NOT NULL,
        denial_code       TEXT,
        denial_reason     TEXT,
        corrective_action TEXT,
        action_taken      TEXT,
        resolved_at       TIMESTAMPTZ,
        resolved_by       TEXT,
        created_at        TIMESTAMPTZ DEFAULT NOW()
    )""",
    "ALTER TABLE public.claim_denials DISABLE ROW LEVEL SECURITY",
    "GRANT ALL ON TABLE public.claim_denials TO anon, authenticated, service_role",

    # ── denial_records
    """CREATE TABLE IF NOT EXISTS public.denial_records (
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
    )""",
    "ALTER TABLE public.denial_records DISABLE ROW LEVEL SECURITY",
    "GRANT ALL ON TABLE public.denial_records TO anon, authenticated, service_role",

    # ── payments
    """CREATE TABLE IF NOT EXISTS public.payments (
        id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        payment_id       TEXT UNIQUE NOT NULL,
        claim_id         TEXT NOT NULL,
        patient_id       TEXT,
        amount           NUMERIC(12,2) NOT NULL,
        payer_type       TEXT DEFAULT 'patient',
        transaction_type TEXT DEFAULT 'payment',
        payment_method   TEXT,
        reference_number TEXT,
        notes            TEXT,
        posted_at        TIMESTAMPTZ DEFAULT NOW(),
        created_at       TIMESTAMPTZ DEFAULT NOW()
    )""",
    "ALTER TABLE public.payments DISABLE ROW LEVEL SECURITY",
    "GRANT ALL ON TABLE public.payments TO anon, authenticated, service_role",

    # ── insurance_policies
    """CREATE TABLE IF NOT EXISTS public.insurance_policies (
        id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        policy_id       TEXT UNIQUE NOT NULL,
        patient_id      TEXT NOT NULL,
        insurer_name    TEXT NOT NULL,
        policy_number   TEXT,
        group_number    TEXT,
        subscriber_name TEXT,
        effective_date  DATE,
        expiry_date     DATE,
        type            TEXT DEFAULT 'primary',
        copay           NUMERIC(8,2) DEFAULT 0,
        deductible      NUMERIC(10,2) DEFAULT 0,
        coinsurance_pct NUMERIC(5,2) DEFAULT 20,
        is_active       BOOLEAN DEFAULT TRUE,
        status          TEXT DEFAULT 'active',
        created_at      TIMESTAMPTZ DEFAULT NOW(),
        updated_at      TIMESTAMPTZ DEFAULT NOW()
    )""",
    "ALTER TABLE public.insurance_policies DISABLE ROW LEVEL SECURITY",
    "GRANT ALL ON TABLE public.insurance_policies TO anon, authenticated, service_role",

    # ── prior_authorizations
    """CREATE TABLE IF NOT EXISTS public.prior_authorizations (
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
        denial_reason   TEXT,
        requested_at    TIMESTAMPTZ DEFAULT NOW(),
        decided_at      TIMESTAMPTZ,
        notes           TEXT,
        created_at      TIMESTAMPTZ DEFAULT NOW()
    )""",
    "ALTER TABLE public.prior_authorizations DISABLE ROW LEVEL SECURITY",
    "GRANT ALL ON TABLE public.prior_authorizations TO anon, authenticated, service_role",

    # ── cpt_pa_requirements
    """CREATE TABLE IF NOT EXISTS public.cpt_pa_requirements (
        id              SERIAL PRIMARY KEY,
        cpt_code        TEXT UNIQUE NOT NULL,
        description     TEXT NOT NULL,
        requires_pa     BOOLEAN NOT NULL DEFAULT TRUE,
        category        TEXT,
        suggested_action TEXT,
        created_at      TIMESTAMPTZ DEFAULT NOW()
    )""",
    "ALTER TABLE public.cpt_pa_requirements DISABLE ROW LEVEL SECURITY",
    "GRANT ALL ON TABLE public.cpt_pa_requirements TO anon, authenticated, service_role",

    # ── denial_reason_codes
    """CREATE TABLE IF NOT EXISTS public.denial_reason_codes (
        id              SERIAL PRIMARY KEY,
        code            TEXT UNIQUE NOT NULL,
        description     TEXT NOT NULL,
        category        TEXT,
        suggested_action TEXT,
        created_at      TIMESTAMPTZ DEFAULT NOW()
    )""",
    "ALTER TABLE public.denial_reason_codes DISABLE ROW LEVEL SECURITY",
    "GRANT ALL ON TABLE public.denial_reason_codes TO anon, authenticated, service_role",

    # ── icubeds
    """CREATE TABLE IF NOT EXISTS public.icubeds (
        _import_id          SERIAL PRIMARY KEY,
        bed_id              TEXT,
        bed_number          TEXT,
        ward                TEXT,
        department          TEXT DEFAULT 'icu',
        bed_type            TEXT DEFAULT 'icu',
        icubeds_status      TEXT DEFAULT 'available',
        patient_id          TEXT,
        admission_datetime  TEXT,
        discharge_datetime  TEXT,
        ventilator_required BOOLEAN DEFAULT FALSE,
        ventilator_equipped BOOLEAN DEFAULT FALSE,
        monitor_equipped    BOOLEAN DEFAULT TRUE,
        acuity_score        INTEGER DEFAULT 1,
        attending_nurse     TEXT,
        attending_doctor    TEXT,
        notes               TEXT,
        last_updated        TIMESTAMPTZ DEFAULT NOW(),
        created_at          TIMESTAMPTZ DEFAULT NOW()
    )""",
    "ALTER TABLE public.icubeds DISABLE ROW LEVEL SECURITY",
    "GRANT ALL ON TABLE public.icubeds TO anon, authenticated, service_role",

    # ── erbeds
    """CREATE TABLE IF NOT EXISTS public.erbeds (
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
    )""",
    "ALTER TABLE public.erbeds DISABLE ROW LEVEL SECURITY",
    "GRANT ALL ON TABLE public.erbeds TO anon, authenticated, service_role",

    # ── pharmacy
    """CREATE TABLE IF NOT EXISTS public.pharmacy (
        id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        item_id          TEXT UNIQUE NOT NULL,
        medication_name  TEXT NOT NULL,
        generic_name     TEXT,
        strength         TEXT,
        form             TEXT,
        quantity_on_hand INTEGER DEFAULT 0,
        reorder_level    INTEGER DEFAULT 10,
        supplier         TEXT,
        lot_number       TEXT,
        expiry_date      DATE,
        status           TEXT DEFAULT 'in_stock',
        last_updated     TIMESTAMPTZ DEFAULT NOW(),
        created_at       TIMESTAMPTZ DEFAULT NOW()
    )""",
    "ALTER TABLE public.pharmacy DISABLE ROW LEVEL SECURITY",
    "GRANT ALL ON TABLE public.pharmacy TO anon, authenticated, service_role",

    # ── documents
    """CREATE TABLE IF NOT EXISTS public.documents (
        id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        document_id   TEXT NOT NULL,
        document_type TEXT NOT NULL,
        patient_id    TEXT,
        encounter_id  TEXT,
        department    TEXT,
        created_by    TEXT,
        pdf_url       TEXT,
        pdf_data      TEXT,
        metadata      JSONB DEFAULT '{}',
        created_at    TIMESTAMPTZ DEFAULT NOW()
    )""",
    "ALTER TABLE public.documents DISABLE ROW LEVEL SECURITY",
    "GRANT ALL ON TABLE public.documents TO anon, authenticated, service_role",

    # ── custom_roles
    """CREATE TABLE IF NOT EXISTS public.custom_roles (
        id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        name        TEXT NOT NULL,
        base_role   TEXT NOT NULL,
        department  TEXT NOT NULL,
        permissions JSONB DEFAULT '{}',
        created_by  TEXT NOT NULL,
        created_at  TIMESTAMPTZ DEFAULT NOW(),
        updated_at  TIMESTAMPTZ DEFAULT NOW()
    )""",
    "ALTER TABLE public.custom_roles DISABLE ROW LEVEL SECURITY",
    "GRANT ALL ON TABLE public.custom_roles TO anon, authenticated, service_role",

    # ── emergency_access_overrides
    """CREATE TABLE IF NOT EXISTS public.emergency_access_overrides (
        id                    UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        granted_to_user_id    TEXT NOT NULL,
        granted_by_user_id    TEXT NOT NULL,
        department            TEXT NOT NULL,
        justification         TEXT NOT NULL,
        granted_at            TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        expires_at            TIMESTAMPTZ NOT NULL,
        revoked_at            TIMESTAMPTZ,
        revoked_by_user_id    TEXT,
        requires_review       BOOLEAN NOT NULL DEFAULT TRUE,
        reviewed_at           TIMESTAMPTZ,
        reviewed_by_user_id   TEXT,
        review_notes          TEXT
    )""",
    "ALTER TABLE public.emergency_access_overrides DISABLE ROW LEVEL SECURITY",
    "GRANT ALL ON TABLE public.emergency_access_overrides TO anon, authenticated, service_role",

    # ── shifts
    """CREATE TABLE IF NOT EXISTS public.shifts (
        id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id     UUID NOT NULL,
        department  TEXT NOT NULL,
        starts_at   TIMESTAMPTZ NOT NULL,
        ends_at     TIMESTAMPTZ NOT NULL,
        is_active   BOOLEAN NOT NULL DEFAULT TRUE
    )""",
    "ALTER TABLE public.shifts DISABLE ROW LEVEL SECURITY",
    "GRANT ALL ON TABLE public.shifts TO anon, authenticated, service_role",

    # ── RPC functions
    """CREATE OR REPLACE FUNCTION public.execute_ddl(sql text)
    RETURNS void LANGUAGE plpgsql SECURITY DEFINER AS $fn$
    BEGIN EXECUTE sql; END; $fn$""",
    "GRANT EXECUTE ON FUNCTION public.execute_ddl(text) TO anon, authenticated, service_role",

    """CREATE OR REPLACE FUNCTION public.exec_ddl(ddl text)
    RETURNS void LANGUAGE plpgsql SECURITY DEFINER AS $fn$
    BEGIN EXECUTE ddl; END; $fn$""",
    "GRANT EXECUTE ON FUNCTION public.exec_ddl(text) TO anon, authenticated, service_role",

    # Grant all sequences
    """DO $$ DECLARE s TEXT; BEGIN
        FOR s IN SELECT sequence_name FROM information_schema.sequences WHERE sequence_schema = 'public'
        LOOP EXECUTE 'GRANT USAGE, SELECT ON SEQUENCE public.' || quote_ident(s) || ' TO anon, authenticated, service_role'; END LOOP;
    END $$""",

    # Reload PostgREST schema cache
    "SELECT pg_notify('pgrst', 'reload schema')",
]

ok = 0
errors = 0
for sql in STATEMENTS:
    short = sql.strip().replace('\n', ' ')[:70]
    try:
        cur.execute(sql)
        print(f"  OK  {short}")
        ok += 1
    except Exception as e:
        print(f"  ERR {short}")
        print(f"      -> {str(e)[:120]}")
        errors += 1

conn.close()
print(f"\nDone: {ok} OK, {errors} errors")
