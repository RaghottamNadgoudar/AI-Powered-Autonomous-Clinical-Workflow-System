# 🏥 ClinicalOS — Billing Agent Blueprint
### Complete Implementation Guide: Billing Persona, Insurance Approval & Testing Workflow

---

## PART 1 — GAP ANALYSIS: What's Missing in the Current Design

Your `.txt` spec has a solid foundation for the billing data model, but several critical operational layers are absent:

| Area | Current State | Gap |
|---|---|---|
| Insurance Policy Approval | Schema exists (`insurance_policies`) | **Zero agent logic** for pre-authorization or approval flow |
| Billing Persona / Login | Not defined | No role-scoped login, no billing-specific RBAC rules |
| Claim Adjudication | `claims` table exists | No status machine (SUBMITTED → APPROVED / DENIED → APPEALED) |
| EOB / RA Handling | Not mentioned | No Explanation of Benefits or Remittance Advice generation |
| Prior Authorization | Not mentioned | Missing entirely |
| Printable Forms | Not mentioned | No UB-04 / CMS-1500 generation |
| Denial Management | Not mentioned | No appeal or re-submission flow |
| Patient Responsibility | Not mentioned | No copay/deductible calculation post-adjudication |

---

## PART 2 — BILLING AGENT: Role & Responsibilities

### 2.1 Who Is the Billing Agent?

The Billing Agent is a **specialized AI persona** within ClinicalOS that handles the entire financial lifecycle of a patient encounter. It is scoped to the **Billing Department** in `departments`, and users who log in with the `billing_staff` or `billing_admin` role are routed exclusively to this agent.

---

### 2.2 Complete Responsibility Matrix

#### A. Charge Capture & Coding
- Accept CPT procedure codes from clinical encounters
- Validate CPT against ICD-10 diagnosis codes (medical necessity check)
- Catch unbundling errors (billing separately for procedures that must be billed together)
- Insert validated charges into `billing_line_items`

#### B. Insurance Eligibility Verification *(Pre-billing)*
- Query `insurance_policies` for the patient's active policy
- Verify: Policy active status, coverage type (HMO/PPO/EPO), copay, deductible remaining, coverage limits
- Flag procedures that require **Prior Authorization (PA)** before they are performed
- Store verification timestamp in `insurance_policies.last_verified_at`

#### C. Prior Authorization Management *(NEW — not yet implemented)*
- Initiate a PA request for flagged CPT codes
- Record `auth_number`, `auth_expiry_date`, `authorized_units` in a new `prior_authorizations` table
- Block claim submission if PA is required but not obtained
- Notify clinical staff if PA is pending or denied

#### D. Invoice Generation
- Aggregate all `billing_line_items` for an encounter into a single invoice in `billing`
- Apply contracted rate adjustments (insurance write-offs)
- Split charges: Insurance Responsibility vs. Patient Responsibility (copay + deductible)

#### E. Claim Submission & Lifecycle *(Core Responsibility)*
- Generate `CLM-xxxx` record in `claims`
- Auto-populate claim with: Patient demographics, ICD-10 codes, CPT codes, PA number, provider NPI, dates of service
- Submit claim (mark as `SUBMITTED`)
- Track claim through the full status machine:
  `DRAFT → SUBMITTED → IN_REVIEW → APPROVED | DENIED | PARTIAL_PAYMENT → APPEALED → CLOSED`

#### F. Payment Posting & Reconciliation
- Record insurance payments and patient payments in `claim_transactions`
- Generate EOB (Explanation of Benefits) / RA (Remittance Advice) summary
- Flag underpayments and overpayments
- Calculate remaining patient balance after insurance payment

#### G. Denial Management *(NEW — not yet implemented)*
- Capture denial reason codes (CO-45, PR-1, OA-23, etc.)
- Suggest corrective actions based on denial code
- Allow re-submission with corrected codes
- Escalate to `APPEALED` status with supporting documentation

#### H. Printable Form Generation
- Generate **UB-04** (hospital/institutional claim form) for inpatient encounters
- Generate **CMS-1500** for physician-billed outpatient services
- Generate patient-facing **Invoice / Statement of Account**
- Generate internal **Billing Summary Report**

---

## PART 3 — INSURANCE POLICY APPROVAL: Full Implementation Plan

### 3.1 Understanding Insurance Policies (Keyword Explainer)

This section is designed to help you **pitch the insurance module** to stakeholders.

| Keyword | Plain English Meaning | Relevance to ClinicalOS |
|---|---|---|
| **Premium** | Monthly fee the patient pays to keep insurance active | Stored in `insurance_policies`; helps verify active status |
| **Deductible** | Amount patient must pay out-of-pocket before insurance kicks in | Must be tracked per encounter; affects patient responsibility split |
| **Copay** | Fixed fee per visit (e.g., ₹500 or $20 per ER visit) | Pulled from `insurance_policies.copay` at charge entry |
| **Coinsurance** | % split after deductible met (e.g., insurance pays 80%, patient pays 20%) | Used in invoice generation to split charges |
| **Out-of-Pocket Maximum** | Maximum a patient will ever pay in a year | Caps patient responsibility; critical for billing accuracy |
| **In-Network / Out-of-Network** | Whether the hospital is contracted with the insurer | Determines contracted rates and coverage levels |
| **Prior Authorization (PA)** | Pre-approval from insurer before a procedure can be done | Must be obtained for surgeries, high-cost diagnostics, etc. |
| **EOB (Explanation of Benefits)** | Document from insurer detailing what they paid and why | Generated after claim adjudication |
| **RA (Remittance Advice)** | Provider-facing version of the EOB | Used for payment reconciliation |
| **Claim Adjudication** | Insurer's process of reviewing and deciding on a claim | The core approval/denial event in the claims lifecycle |
| **Denial Reason Code** | Standardized code explaining why a claim was rejected | e.g., CO-45 = contractual adjustment, PR-1 = deductible not met |
| **COB (Coordination of Benefits)** | Rule for when patient has two insurance policies | Secondary payer covers what primary didn't |
| **NPI (National Provider Identifier)** | Unique ID for the billing provider | Required on all claim forms |
| **CPT Code** | Procedure code (e.g., 99213 = office visit) | Must match diagnosis for claim to pass |
| **ICD-10 Code** | Diagnosis code (e.g., J18.9 = Pneumonia) | Links clinical encounter to billing justification |

---

### 3.2 New Database Tables to Add

```sql
-- Prior Authorization table
CREATE TABLE prior_authorizations (
    auth_id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    patient_id      UUID REFERENCES patients(patient_id),
    encounter_id    UUID REFERENCES encounters(encounter_id),
    policy_id       UUID REFERENCES insurance_policies(policy_id),
    cpt_code        VARCHAR(10) NOT NULL,
    icd10_code      VARCHAR(10) NOT NULL,
    requested_by    UUID REFERENCES users(user_id),
    requested_at    TIMESTAMPTZ DEFAULT now(),
    status          VARCHAR(20) DEFAULT 'PENDING',
    -- status: PENDING | APPROVED | DENIED | EXPIRED
    auth_number     VARCHAR(50),
    auth_expiry     DATE,
    authorized_units INT DEFAULT 1,
    denial_reason   TEXT,
    notes           TEXT
);

-- Claim status history (audit trail)
CREATE TABLE claim_status_history (
    history_id      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    claim_id        UUID REFERENCES claims(claim_id),
    old_status      VARCHAR(30),
    new_status      VARCHAR(30),
    changed_by      UUID REFERENCES users(user_id),
    changed_at      TIMESTAMPTZ DEFAULT now(),
    notes           TEXT
);

-- Denial management
CREATE TABLE claim_denials (
    denial_id       UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    claim_id        UUID REFERENCES claims(claim_id),
    denial_code     VARCHAR(20),   -- e.g., CO-45, PR-1
    denial_reason   TEXT,
    action_taken    VARCHAR(30),   -- RESUBMITTED | APPEALED | WRITTEN_OFF
    resolved_at     TIMESTAMPTZ,
    resolved_by     UUID REFERENCES users(user_id)
);
```

---

### 3.3 Prior Authorization Flow (Step-by-Step)

```
Step 1: CPT Code Flagging
  → Doctor adds CPT code (e.g., 27447 = Total Knee Replacement) to encounter
  → Billing Agent checks internal PA-required CPT list
  → If PA required → flags encounter, blocks final invoice generation

Step 2: PA Request Initiation
  → Billing Staff asks: "Initiate PA for [patient] [CPT code]"
  → Agent inserts into prior_authorizations with status = PENDING
  → Drafts a PA request summary (patient diagnosis, clinical justification, CPT + ICD-10)

Step 3: Insurer Response Recording
  → Billing Staff receives insurer response
  → Agent updates: status = APPROVED, auth_number, auth_expiry, authorized_units
  → OR: status = DENIED, denial_reason

Step 4: PA-Gated Invoice Generation
  → Invoice generation proceeds only if PA status = APPROVED (or CPT doesn't require PA)
  → auth_number is embedded in the claim record

Step 5: PA Expiry Watch
  → Agent flags PAs expiring within 7 days
  → Sends alert to billing staff to renew or schedule procedure before expiry
```

---

## PART 4 — BILLING PERSONA LOGIN: RBAC Design

### 4.1 Billing Roles to Add

| Role Slug | Display Name | What They Can Access |
|---|---|---|
| `billing_staff` | Billing Coordinator | Charge entry, invoice generation, claim submission, PA requests |
| `billing_admin` | Billing Manager | All of above + payment posting, denial management, reports |
| `billing_readonly` | Billing Auditor | Read-only access to all billing tables, no write permissions |

### 4.2 JWT Payload for Billing Persona

```json
{
  "user_id": "usr-xxxx",
  "employee_id": "EMP-2045",
  "name": "Priya Sharma",
  "role": "billing_staff",
  "department": "billing",
  "allowed_tables": [
    "billing", "billing_line_items", "claims",
    "claim_transactions", "insurance_policies",
    "prior_authorizations", "claim_denials", "patients"
  ],
  "forbidden_departments": ["icu", "er", "pharmacy"],
  "persona_header": "You are a hospital billing coordinator. You handle charges, invoices, and insurance claims. You CANNOT access clinical notes, ICU/ER bed data, or staff HR records."
}
```

### 4.3 Orchestrator Routing Rule

Add to the Consensus Router:

```python
BILLING_PATTERNS = [
    r"(invoice|bill|charge|CPT|claim|insurance|copay|deductible|prior auth|PA|EOB|payment|denial)"
]
# If match → route to BillingAgent with billing persona context
# JWT role check: reject if role not in ['billing_staff', 'billing_admin', 'billing_readonly']
```

---

## PART 5 — COMPLETE BILLING WORKFLOW (End-to-End)

```
PHASE 1: ADMISSION → INSURANCE VERIFICATION
  [Admission Agent] Patient admitted → encounter opened
  [Billing Agent] Triggered on new encounter
  → Query insurance_policies for active policy
  → Verify: active, coverage type, copay, deductible
  → Flag PA-required CPT codes from clinical plan

PHASE 2: CHARGE CAPTURE
  [Doctor/Billing Staff] Add CPT codes to encounter
  → Billing Agent validates CPT + ICD-10 pairing
  → Checks PA status (block if PA pending)
  → Inserts into billing_line_items

PHASE 3: PRIOR AUTHORIZATION (if needed)
  → Billing Staff initiates PA via agent
  → PA record created (PENDING)
  → On approval: auth_number recorded
  → Invoice generation unblocked

PHASE 4: INVOICE GENERATION
  → Aggregate all line items
  → Apply contracted rate (insurance write-off)
  → Split: Insurance Amt + Patient Amt (copay + deductible + coinsurance)
  → Insert into billing table

PHASE 5: CLAIM SUBMISSION
  → Auto-populate CLM-xxxx with all required fields
  → Embed: ICD-10, CPT, PA number, NPI, dates
  → Status: SUBMITTED
  → Generate UB-04 (printable)

PHASE 6: ADJUDICATION TRACKING
  → Billing Staff records insurer decision
  → APPROVED → proceed to payment posting
  → DENIED → capture denial code → trigger denial workflow
  → PARTIAL → post partial, calculate remaining

PHASE 7: PAYMENT POSTING
  → Record in claim_transactions
  → Reconcile with EOB/RA
  → Update patient balance
  → Generate patient statement

PHASE 8: CLOSURE
  → All balances settled → claim status = CLOSED
  → Audit log entry
```

---

## PART 6 — STEP-BY-STEP TESTING GUIDE

### Test 1: Billing Persona Login

```
1. Create a user with role = billing_staff in the users table
2. POST /auth/login with billing staff credentials
3. Verify JWT contains: role=billing_staff, department=billing
4. Attempt to query ICU beds via the agent → should be REJECTED by orchestrator
5. Attempt to query billing → should be ALLOWED
✓ Pass criteria: RBAC isolation confirmed
```

---

### Test 2: Insurance Eligibility Check

```
1. Admit a test patient (use Admission Agent)
2. Attach an insurance policy to the patient in insurance_policies:
   - provider = "Star Health", type = "PPO", copay = 500, status = "active"
3. As billing_staff, ask: "Verify insurance for patient PAT-0001"
4. Agent should return:
   - Policy number, provider, coverage type
   - Copay amount
   - Active status confirmed
✓ Pass criteria: Correct policy data returned, no clinical data leaked
```

---

### Test 3: Prior Authorization Request

```
1. Doctor adds CPT 27447 (Total Knee Replacement) to encounter
2. Billing Agent should FLAG: "PA required for CPT 27447"
3. As billing_staff, say: "Initiate prior authorization for PAT-0001, CPT 27447, ICD-10 M17.11"
4. Verify: prior_authorizations row created with status=PENDING
5. Simulate insurer approval: update status=APPROVED, auth_number=AUTH-9921
6. Attempt invoice generation → should now SUCCEED
✓ Pass criteria: Invoice blocked without PA, unblocked after PA approval
```

---

### Test 4: Charge Entry & Invoice Generation

```
1. Add CPT codes to encounter:
   - 99291 (Critical care, first hour)
   - 71046 (Chest X-Ray)
2. Verify billing_line_items entries created
3. Ask agent: "Generate invoice for encounter ENC-0042"
4. Verify billing table entry:
   - total_charges = sum of line items
   - insurance_responsibility = (total - copay) * coinsurance%
   - patient_responsibility = copay + (remaining * patient_coinsurance%)
✓ Pass criteria: Correct financial split calculated
```

---

### Test 5: Claim Submission

```
1. From Test 4 invoice, ask: "Submit claim for invoice INV-0042"
2. Verify claims table entry:
   - claim_id = CLM-xxxx
   - status = SUBMITTED
   - icd10_codes populated
   - cpt_codes populated
   - auth_number from Test 3 embedded
3. Request: "Generate UB-04 form for CLM-xxxx"
4. Verify downloadable UB-04 PDF generated with all 81 fields populated
✓ Pass criteria: Claim created, UB-04 exportable
```

---

### Test 6: Claim Denial & Re-submission

```
1. Simulate denial: update claims.status = DENIED
2. Ask agent: "Record denial for CLM-xxxx, code CO-45"
3. Verify claim_denials row created
4. Agent should suggest: "CO-45 = contractual adjustment. Check contracted rate."
5. Correct the charge and re-submit
6. Verify claim_status_history shows: SUBMITTED → DENIED → SUBMITTED
✓ Pass criteria: Full denial audit trail maintained
```

---

### Test 7: Payment Posting & EOB

```
1. Simulate insurance payment: ₹45,000 received for CLM-xxxx
2. Ask agent: "Post payment of ₹45,000 for CLM-xxxx"
3. Verify claim_transactions entry
4. Agent should calculate remaining patient balance
5. Ask: "Generate patient statement for PAT-0001"
6. Verify printable PDF statement with itemized charges and payments
✓ Pass criteria: Correct balance, printable statement generated
```

---

### Test 8: Full End-to-End Regression

```
Run Tests 1 → 7 in sequence with a single patient.
Verify at the end:
□ billing_line_items: all CPT codes present
□ prior_authorizations: auth_number linked to claim
□ billing: correct insurance/patient split
□ claims: status = CLOSED
□ claim_transactions: payments reconciled
□ claim_status_history: full audit trail
□ access_audit_logs: all billing actions logged
```

---

## PART 7 — PRINTABLE FORMS TO IMPLEMENT

| Form | Use Case | Key Fields |
|---|---|---|
| **UB-04 (CMS-1450)** | Hospital inpatient billing to insurer | 81 form locators: patient info, diagnoses, procedures, room charges, provider NPI |
| **CMS-1500** | Physician professional fee billing | 33 items: diagnoses, CPT codes, referring physician, dates of service |
| **Patient Invoice / Statement** | Patient-facing bill | Itemized charges, insurance payment, patient balance due |
| **PA Request Form** | Prior authorization to insurer | CPT, ICD-10, clinical justification, provider signature |
| **EOB Summary** | Internal reconciliation | Claim details, insurer payment, adjustments, denial codes |
| **Billing Summary Report** | Management / Audit | Total billed vs. collected, claim denial rate, outstanding AR |

> **Implementation tip**: Use a PDF generation library (e.g., `reportlab` for Python or `jsPDF` for frontend) to render these as downloadable PDFs. Templates can be stored and pre-filled with Supabase query results.

---

## PART 8 — PITCH SUMMARY: Why the Insurance Module Matters

> *"ClinicalOS's insurance module transforms billing from a reactive paperwork exercise into a proactive, AI-orchestrated revenue protection system."*

**Three-sentence pitch:**
The insurance approval workflow in ClinicalOS ensures that every procedure requiring prior authorization is flagged before it is performed, eliminating post-service denials that are the #1 cause of revenue loss in hospitals. By automating eligibility verification, claim submission, and denial management through the Billing Agent, the system reduces claim processing time from days to minutes. Staff no longer chase approvals manually — the system surfaces pending authorizations, tracks expiry dates, and generates audit-ready claim forms on demand.

**Key numbers to cite:**
- Eligibility-related claim denials drop by **45%** with automated pre-verification
- Documentation-related denials drop by **28%** with EHR-integrated coding prompts
- Prior authorization misses are the **#1 source of avoidable denials** in hospital billing

---

*Document version 1.0 — ClinicalOS Billing Blueprint*
*Prepared for internal development team use*