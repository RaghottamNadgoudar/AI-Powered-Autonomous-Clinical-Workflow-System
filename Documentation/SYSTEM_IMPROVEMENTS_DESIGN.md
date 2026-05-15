# System Improvements Design

## Overview

Four major improvements to the Clinical Workflow System:
1. Email-based password delivery (security)
2. Realistic dataset generation (data quality)
3. Dedicated SQL Query Agent (RBAC accuracy)
4. Patient Enrollment System (core hospital functionality)

---

## Improvement 1: Email-Based Password Delivery

### Problem
HR Agent currently shows `Welcome@1234` in plaintext during staff creation. This is a critical security vulnerability — passwords must never be displayed in chat.

### Real-World Reference
Hospitals use identity management systems (Epic, Cerner) that:
- Generate cryptographically random passwords on account creation
- Deliver credentials via secure email only
- Force password change on first login
- Never display passwords in any UI or log

### Design

#### 1.1 Email Service (`backend/app/services/email_service.py`)
- Use Gmail SMTP via `smtplib` + `ssl` (or SendGrid for production)
- Environment variables: `GMAIL_ADDRESS`, `GMAIL_APP_PASSWORD`
- Send HTML email with: employee name, email, temporary password, login URL
- Log email sent (not the password) to audit trail

#### 1.2 HR Agent Changes
- Add `STAGE_COLLECT_EMAIL` stage after name collection
- Validate Gmail format (`@gmail.com` or hospital domain)
- Generate random 12-char password: uppercase + lowercase + digits + symbols
- Never store plaintext password — hash immediately after generation
- Send email before confirming creation
- Confirmation message shows: "Credentials sent to john@gmail.com" (NOT the password)

#### 1.3 Password Generation
```python
import secrets, string
def generate_password(length=12):
    alphabet = string.ascii_letters + string.digits + "!@#$%"
    return ''.join(secrets.choice(alphabet) for _ in range(length))
```

#### 1.4 Email Template
```html
Subject: Your Hospital System Account Credentials

Hi {full_name},

Your account has been created on the Clinical Workflow System.

Email: {email}
Temporary Password: {password}
Login URL: https://hospital.system.com/login

IMPORTANT: You must change your password on first login.
This email contains sensitive information. Do not forward.
```

#### 1.5 Config Changes
Add to `.env`:
```
GMAIL_ADDRESS=hospital.system@gmail.com
GMAIL_APP_PASSWORD=xxxx-xxxx-xxxx-xxxx
FRONTEND_URL=http://localhost:3000
```

---

## Improvement 2: Realistic Dataset Generation

### Problem
Current CSVs have 5-10 rows each. Supabase free tier allows 500MB storage and 50,000 rows. We need realistic data to test the system properly.

### Real-World Hospital Data Volumes
- **Patients**: 500-2000 active patients in a mid-size hospital
- **ICU Beds**: 20-40 beds with occupancy history
- **Pharmacy**: 500-1000 drug SKUs, 2000+ prescription records
- **Lab Results**: 5000+ test results per month
- **Billing**: 1000+ billing records per month
- **ER**: 200-500 visits per month
- **Radiology**: 300-500 scans per month

### Design

#### 2.1 Data Generator Script (`backend/scripts/generate_realistic_data.py`)
Uses Python `faker` library + domain-specific logic:

**patients.csv** (500 rows):
- patient_id, full_name, dob, gender, blood_type, emergency_contact
- mrn (Medical Record Number), admission_date, discharge_date
- primary_diagnosis (ICD-10 codes), attending_physician
- insurance_provider, insurance_id, room_number, bed_number
- allergies, current_medications, admission_type (emergency/elective/transfer)

**icubeds.csv** (200 rows — occupancy history):
- bed_id, bed_number, ward, status (occupied/available/maintenance)
- patient_id (FK), admission_datetime, discharge_datetime
- ventilator_required, acuity_score (1-5), attending_nurse, attending_doctor

**pharmacy.csv** (1000 rows — drug inventory + prescriptions):
- drug_id, drug_name, generic_name, category (antibiotic/analgesic/etc.)
- quantity_in_stock, unit, reorder_level, expiry_date
- controlled_substance (bool), requires_prescription (bool)
- price_per_unit, supplier, last_restocked

**labresults.csv** (2000 rows):
- result_id, patient_id, test_name, test_category (hematology/chemistry/etc.)
- ordered_by (doctor), ordered_at, resulted_at
- result_value, unit, reference_range_low, reference_range_high
- is_critical (bool), status (pending/resulted/reviewed)

**er.csv** (500 rows):
- visit_id, patient_id, arrival_datetime, triage_level (1-5 ESI)
- chief_complaint, disposition (admitted/discharged/transferred)
- attending_physician, nurse_assigned, wait_time_minutes
- discharge_datetime, diagnosis

**billing.csv** (1000 rows):
- bill_id, patient_id, visit_date, department
- service_description, cpt_code, amount, insurance_covered
- patient_responsibility, payment_status, insurance_provider

**radio.csv** (500 rows — radiology):
- scan_id, patient_id, scan_type (X-Ray/CT/MRI/Ultrasound)
- ordered_by, ordered_at, performed_at, radiologist
- body_part, findings, impression, is_critical (bool)
- dicom_reference

#### 2.2 ICD-10 Codes Used (realistic diagnoses)
- J18.9 (Pneumonia), I21.9 (MI), J44.1 (COPD), N18.3 (CKD)
- E11.9 (Type 2 Diabetes), I10 (Hypertension), K92.1 (GI Bleed)
- S72.001A (Hip Fracture), A41.9 (Sepsis), G93.1 (Anoxic brain injury)

#### 2.3 Target Row Counts (within Supabase free tier)
| Table | Rows | Est. Size |
|-------|------|-----------|
| patients | 500 | ~200KB |
| icubeds | 200 | ~100KB |
| pharmacy | 1000 | ~400KB |
| labresults | 2000 | ~600KB |
| er | 500 | ~200KB |
| billing | 1000 | ~300KB |
| radio | 500 | ~200KB |
| **Total** | **5700** | **~2MB** |

Well within the 500MB free tier limit.

---

## Improvement 3: Dedicated SQL Query Agent

### Problem
Current DB agent is a "factory" for creating new agents — it does NOT execute SQL queries. When users ask "Is paracetamol available?", the orchestrator routes to pharmacy agent which uses hardcoded logic, not actual DB queries. This causes wrong/stale answers.

### Real-World Reference
Hospital information systems (HIS) use dedicated query layers:
- Epic uses a reporting workbench with parameterized queries
- Cerner uses a clinical data repository with SQL-based reporting
- All queries are parameterized (no SQL injection), role-filtered, and audited

### Design

#### 3.1 New Agent: `backend/app/agents/query_agent.py`

**Purpose**: Acts as the single interface between the orchestrator and Supabase for all data retrieval queries. Uses DeepSeek-R1 to translate natural language → safe parameterized SQL.

**System Prompt for SQL Generation**:
```
You are a hospital database query specialist. Convert natural language questions 
into safe PostgreSQL SELECT queries for a hospital management system.

Available tables and schemas:
- patients(patient_id, full_name, dob, gender, blood_type, mrn, admission_date, 
           primary_diagnosis, room_number, bed_number, department, status)
- icubeds(bed_id, bed_number, ward, status, patient_id, ventilator_required, acuity_score)
- pharmacy(drug_id, drug_name, generic_name, category, quantity_in_stock, 
           controlled_substance, requires_prescription, expiry_date)
- labresults(result_id, patient_id, test_name, result_value, unit, 
             reference_range_low, reference_range_high, is_critical, status)
- er(visit_id, patient_id, arrival_datetime, triage_level, chief_complaint, 
     disposition, wait_time_minutes)
- billing(bill_id, patient_id, service_description, amount, payment_status)
- radio(scan_id, patient_id, scan_type, body_part, findings, is_critical)

RULES:
1. Only generate SELECT queries — never INSERT, UPDATE, DELETE, DROP
2. Always add LIMIT 100 unless user asks for counts/aggregates
3. Use parameterized values with $1, $2 placeholders
4. Return JSON: {"sql": "...", "params": [...], "explanation": "..."}
5. For drug availability: check quantity_in_stock > 0 AND expiry_date > NOW()
6. For bed availability: check status = 'available'
```

**Query Execution Flow**:
1. Receive natural language query + user context (role, department)
2. Apply RBAC filter to determine which tables/columns user can access
3. Send to DeepSeek-R1 with schema context → get SQL + params
4. Validate SQL (SELECT only, no dangerous keywords)
5. Execute via Supabase RPC or direct table query
6. Format results as human-readable response
7. Log query to audit trail

#### 3.2 RBAC Query Filters
```python
ROLE_TABLE_ACCESS = {
    "board":    ["patients", "icubeds", "pharmacy", "labresults", "er", "billing", "radio"],
    "cmo":      ["patients", "icubeds", "pharmacy", "labresults", "er", "radio"],
    "dept_head":["patients", "icubeds", "pharmacy", "labresults", "er", "radio"],
    "doctor":   ["patients", "icubeds", "pharmacy", "labresults", "er", "radio"],
    "nurse":    ["patients", "icubeds", "pharmacy", "labresults"],
    "admin":    ["icubeds", "er", "billing"],
}
```

#### 3.3 Orchestrator Integration
Add "query" as a routing target in the orchestrator system prompt:
- "Is paracetamol available?" → query agent (pharmacy table)
- "How many critical patients?" → query agent (patients table)
- "Show lab results for patient X" → query agent (labresults table)
- "What's the ER wait time?" → query agent (er table)

#### 3.4 Query Validation (Security)
```python
FORBIDDEN_KEYWORDS = ["INSERT", "UPDATE", "DELETE", "DROP", "TRUNCATE", 
                       "ALTER", "CREATE", "GRANT", "REVOKE", "--", ";--"]
def validate_query(sql: str) -> bool:
    upper = sql.upper()
    return (upper.strip().startswith("SELECT") and 
            not any(kw in upper for kw in FORBIDDEN_KEYWORDS))
```

---

## Improvement 4: Patient Enrollment System

### Problem
Patient enrollment is the core workflow of any hospital. Currently there is no dedicated patient management system. The existing `patients.csv` only has 6 fields — far too minimal for real hospital operations.

### Real-World Hospital Patient Management
Based on how Epic, Cerner, and real hospital systems work:

**Patient Registration** (Front Desk / Admissions):
- Demographics: name, DOB, gender, address, phone, email
- Identity: government ID, insurance ID, MRN (auto-generated)
- Emergency contacts: name, relationship, phone
- Insurance: provider, policy number, group number, pre-authorization

**Clinical Admission**:
- Admission type: Emergency / Elective / Transfer / Observation
- Admitting diagnosis (ICD-10)
- Admitting physician
- Department assignment
- Bed allocation
- Triage level (for ER)

**Bed Management**:
- Bed assignment on admission
- Bed transfer (ICU → General Ward, etc.)
- Discharge planning
- Bed cleaning/maintenance status

**Patient Status Lifecycle**:
```
Registered → Admitted → [ICU/ER/Surgery/Ward] → Transferred → Discharged
                                ↓
                         Emergency Override
```

### Design

#### 4.1 Database Schema

**patients table** (comprehensive):
```sql
CREATE TABLE patients (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    mrn VARCHAR(20) UNIQUE NOT NULL,  -- Medical Record Number (auto-generated)
    
    -- Demographics
    full_name VARCHAR(200) NOT NULL,
    date_of_birth DATE NOT NULL,
    gender VARCHAR(10) CHECK (gender IN ('male', 'female', 'other')),
    blood_type VARCHAR(5),
    nationality VARCHAR(50),
    
    -- Contact
    phone VARCHAR(20),
    email VARCHAR(100),
    address TEXT,
    city VARCHAR(100),
    
    -- Emergency Contact
    emergency_contact_name VARCHAR(200),
    emergency_contact_phone VARCHAR(20),
    emergency_contact_relationship VARCHAR(50),
    
    -- Insurance
    insurance_provider VARCHAR(100),
    insurance_id VARCHAR(50),
    insurance_group VARCHAR(50),
    
    -- Clinical
    admission_type VARCHAR(20) CHECK (admission_type IN ('emergency','elective','transfer','observation')),
    admission_date TIMESTAMP,
    discharge_date TIMESTAMP,
    primary_diagnosis VARCHAR(20),  -- ICD-10 code
    diagnosis_description TEXT,
    
    -- Location
    department VARCHAR(50),
    room_number VARCHAR(20),
    bed_id UUID REFERENCES beds(id),
    
    -- Care Team
    attending_physician_id UUID REFERENCES users(id),
    primary_nurse_id UUID REFERENCES users(id),
    
    -- Status
    status VARCHAR(20) DEFAULT 'registered' 
        CHECK (status IN ('registered','admitted','icu','discharged','transferred','deceased')),
    
    -- Metadata
    registered_by UUID REFERENCES users(id),
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW(),
    
    -- Medical History
    allergies TEXT[],
    current_medications TEXT[],
    past_medical_history TEXT,
    
    -- Vitals on admission
    height_cm NUMERIC,
    weight_kg NUMERIC,
    blood_pressure VARCHAR(20),
    heart_rate INTEGER,
    temperature NUMERIC,
    oxygen_saturation NUMERIC
);
```

**beds table**:
```sql
CREATE TABLE beds (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    bed_number VARCHAR(20) NOT NULL,
    room_number VARCHAR(20),
    ward VARCHAR(50),
    department VARCHAR(50) NOT NULL,
    bed_type VARCHAR(20) CHECK (bed_type IN ('general','icu','er','surgery','isolation')),
    status VARCHAR(20) DEFAULT 'available' 
        CHECK (status IN ('available','occupied','cleaning','maintenance','reserved')),
    current_patient_id UUID REFERENCES patients(id),
    ventilator_equipped BOOLEAN DEFAULT FALSE,
    monitor_equipped BOOLEAN DEFAULT FALSE,
    last_cleaned_at TIMESTAMP,
    created_at TIMESTAMP DEFAULT NOW()
);
```

**patient_transfers table**:
```sql
CREATE TABLE patient_transfers (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    patient_id UUID NOT NULL REFERENCES patients(id),
    from_department VARCHAR(50),
    to_department VARCHAR(50),
    from_bed_id UUID REFERENCES beds(id),
    to_bed_id UUID REFERENCES beds(id),
    transfer_reason TEXT,
    transferred_by UUID REFERENCES users(id),
    transferred_at TIMESTAMP DEFAULT NOW(),
    notes TEXT
);
```

#### 4.2 Patient Enrollment Agent (`backend/app/agents/patient_agent.py`)

**Access Control**:
- Doctor: enroll, view, update, discharge own patients; allocate beds
- Nurse: view assigned patients, update vitals, mark medications
- CMO: full access — view all, transfer, discharge any patient
- Board: read-only view of aggregate stats
- Admin: view bed occupancy, no patient record access

**Capabilities**:
1. **Enroll patient** — multi-turn conversation collecting all fields
2. **Admit patient** — assign bed, set department, assign care team
3. **Transfer patient** — move between departments/beds
4. **Discharge patient** — set discharge date, free bed
5. **View patient** — role-filtered patient record
6. **Bed allocation** — find available bed in target department
7. **ICU escalation** — emergency transfer to ICU with override

**Conversation Flow (Enrollment)**:
```
Doctor: "Enroll new patient"
Agent: "Patient's full name?"
Doctor: "Ahmed Al-Rashid"
Agent: "Date of birth? (YYYY-MM-DD)"
Doctor: "1985-03-15"
Agent: "Gender? (male/female/other)"
Doctor: "male"
Agent: "Blood type?"
Doctor: "O+"
Agent: "Emergency contact name and phone?"
Doctor: "Sara Al-Rashid, +966-555-1234"
Agent: "Insurance provider and ID? (or 'none')"
Doctor: "BUPA, INS-789456"
Agent: "Admission type? (emergency/elective/transfer/observation)"
Doctor: "emergency"
Agent: "Primary diagnosis or chief complaint?"
Doctor: "Acute chest pain, rule out MI"
Agent: "Allocating bed in ER... Bed ER-04 available.
        
        Summary:
        Name: Ahmed Al-Rashid | MRN: MRN-2026-00847
        DOB: 1985-03-15 | Gender: Male | Blood: O+
        Emergency Contact: Sara Al-Rashid (+966-555-1234)
        Insurance: BUPA (INS-789456)
        Admission: Emergency | Diagnosis: Acute chest pain
        Assigned Bed: ER-04
        
        Confirm? (yes/no)"
Doctor: "yes"
Agent: "✅ Patient enrolled. MRN: MRN-2026-00847. Bed ER-04 assigned."
```

#### 4.3 Config Agent Integration
During setup (Phase 2 — data_import), Config Agent will:
1. Ask: "Do you have existing patient data to import?"
2. If yes: "Please upload your patient CSV. We'll map your fields to our schema."
3. Parse uploaded CSV headers → map to patient schema fields
4. Ask for confirmation of field mapping
5. Import data with MRN generation for any missing MRNs
6. Create beds table based on department configuration

**Patient CSV Upload Prompt**:
```
Config Agent: "Now let's set up patient records. Do you have existing patient data?
               If yes, upload a CSV with your patient records.
               If no, we'll start with an empty patient database.
               
               Required fields we'll need: name, date of birth, gender
               Optional: blood type, contact info, insurance, diagnosis"
```

#### 4.4 MRN Generation
```python
def generate_mrn() -> str:
    year = datetime.now().year
    sequence = get_next_sequence()  # from DB sequence
    return f"MRN-{year}-{sequence:05d}"
    # Example: MRN-2026-00847
```

#### 4.5 Orchestrator Routing
Add patient routing to orchestrator system prompt:
- "Enroll new patient" → patient agent
- "Admit patient" → patient agent
- "Transfer patient to ICU" → patient agent
- "Discharge patient" → patient agent
- "Find available bed" → patient agent
- "Show patient records" → query agent (with patient table access)

---

## Implementation Order

### Phase 1: Email Service + HR Agent Fix (Day 1-2)
1. Create `email_service.py` with Gmail SMTP
2. Add `GMAIL_ADDRESS`, `GMAIL_APP_PASSWORD` to `.env`
3. Update HR Agent: add email collection stage, remove password display
4. Test: create staff member, verify email received, verify no password in chat

### Phase 2: Realistic Data Generation (Day 2-3)
1. Create `backend/scripts/generate_realistic_data.py`
2. Generate all 7 CSVs with realistic data
3. Upload to Supabase via existing CSV importer
4. Verify data quality and row counts

### Phase 3: SQL Query Agent (Day 3-5)
1. Create `backend/app/agents/query_agent.py`
2. Write SQL generation system prompt with full schema
3. Add RBAC table access filters
4. Add SQL validation (SELECT-only enforcement)
5. Register with dispatcher
6. Update orchestrator routing rules
7. Test: "Is paracetamol available?", "How many ICU beds free?"

### Phase 4: Patient Enrollment System (Day 5-8)
1. Create `patients` and `beds` tables in Supabase
2. Create `patient_transfers` table
3. Create `backend/app/agents/patient_agent.py`
4. Add patient enrollment conversation flow
5. Add bed allocation logic
6. Add transfer/discharge logic
7. Update Config Agent to ask for patient data upload
8. Update orchestrator routing
9. Test full enrollment → admission → transfer → discharge flow

### Phase 5: Testing + Commit (Day 8-10)
1. Write tests for each component
2. Run full test suite (target: 199/200 pass)
3. Commit after each phase passes tests

---

## Environment Variables Required

```env
# Email Service
GMAIL_ADDRESS=hospital.system@gmail.com
GMAIL_APP_PASSWORD=xxxx-xxxx-xxxx-xxxx
FRONTEND_URL=http://localhost:3000

# Existing (unchanged)
SUPABASE_URL=...
SUPABASE_KEY=...
HIGH_REASONING_API_KEY=...
LOW_REASONING_API_KEY=...
```

---

## Files to Create/Modify

### New Files
- `backend/app/services/email_service.py`
- `backend/app/agents/query_agent.py`
- `backend/app/agents/patient_agent.py`
- `backend/scripts/generate_realistic_data.py`
- `backend/tests/test_email_service.py`
- `backend/tests/test_query_agent.py`
- `backend/tests/test_patient_agent.py`

### Modified Files
- `backend/app/agents/hr_agent.py` — add email stage, remove password display
- `backend/app/agents/config_agent.py` — add patient data upload step
- `backend/app/core/orchestrator/orchestrator.py` — add query/patient routing
- `backend/.env` — add email credentials
- `data/*.csv` — replace with realistic data

### Database Changes (Supabase)
- New table: `patients` (comprehensive schema)
- New table: `beds`
- New table: `patient_transfers`
- Modify: `patients` table (add missing columns to existing)
