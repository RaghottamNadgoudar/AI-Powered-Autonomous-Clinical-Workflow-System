-- ============================================================================
-- Migration: Add department_type column to departments table
--
-- This column is the authoritative source for classifying a department.
-- All RBAC access decisions use this column — no slug-name guessing.
--
-- Run this in Supabase SQL Editor (or via supabase migrate).
-- ============================================================================

-- Step 1: Add the column
ALTER TABLE departments
    ADD COLUMN IF NOT EXISTS department_type TEXT NOT NULL DEFAULT 'clinical'
    CHECK (department_type IN ('clinical', 'admin', 'billing', 'system'));

-- Step 2: Backfill known system/admin/billing slugs
UPDATE departments SET department_type = 'system'  WHERE slug IN ('general', 'config');
UPDATE departments SET department_type = 'billing' WHERE slug IN ('billing', 'finance', 'revenue', 'revenue_cycle');
UPDATE departments SET department_type = 'admin'   WHERE slug IN ('hr', 'admin', 'administration', 'compliance', 'legal');

-- Step 3: Everything else stays as the DEFAULT ('clinical').
-- This includes: icu, er, surgery, pharmacy, radiology, lab,
-- AND any future custom departments like gynaecology, cardiology,
-- oncology, neonatal, orthopaedics, dermatology, neurology, etc.
-- They will automatically be type='clinical' and accessible to Doctors/Nurses.

-- Step 4: When creating custom departments during hospital setup,
-- always pass department_type explicitly:
--
--   INSERT INTO departments (slug, display_name, agent_type, department_type, is_active)
--   VALUES ('gynaecology', 'Gynaecology', 'dynamic', 'clinical', true);
--
--   INSERT INTO departments (slug, display_name, agent_type, department_type, is_active)
--   VALUES ('payroll', 'Payroll', 'dynamic', 'admin', true);

-- Step 5: Add index for fast type-based lookups
CREATE INDEX IF NOT EXISTS idx_departments_type
    ON departments (department_type, is_active);

-- Verify the migration
SELECT slug, display_name, department_type
FROM departments
ORDER BY department_type, slug;
