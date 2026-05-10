# End-to-End Testing Guide

This guide answers three key questions:
1. **Which account should I use to test each workflow?**
2. **What are the exact prompts to test each step?**
3. **How do I verify emergency RBAC access elevation?**

---

## Prerequisites: Know Your Test Accounts

Log in to the system using the credentials your Admin set up. The role is determined by the account, not a setting. Here are the typical test accounts:

| Role | Username (example) | What to test |
|------|-------------------|--------------|
| **Doctor** | `doctor_1` / `rahul` | Admit patients, create encounters, add diagnoses, close visits |
| **Admin** | `admin_1` | Add charges, generate invoices, add insurance, submit claims, post payments |
| **Board** | `board_1` | View financial reports, manage prescription templates, grant emergency overrides |
| **Nurse** | `nurse_1` | Verify access is limited — bed/patient status only |
| **CMO** | `cmo_1` | Cross-department oversight, grant emergency overrides |

---

## Understanding: Admission vs Encounter vs Discharge

> This is the most important concept to understand before testing.

| Concept | What it does | Who does it | Agent |
|---------|-------------|-------------|-------|
| **Admit patient** | Physical bed assignment — places the patient in a ward/bed | Doctor / Nurse | `AdmissionAgent` |
| **Create encounter** (inpatient) | Opens the clinical visit record for an admitted patient | Doctor | `EncounterAgent` |
| **Close encounter** | Ends the clinical visit — effectively the **discharge** | Doctor | `EncounterAgent` |

**The short answer to your question:**
- `admit patient P-1001 to ICU` → bed assignment via `AdmissionAgent` (physical)
- `create encounter for P-1001` (type: inpatient) → clinical documentation via `EncounterAgent`
- `close encounter ENC-XXXX` → clinical discharge (triggers billing)
- The encounter IS the primary driver. Admission is a physical step that can happen independently.

---

## Scenario 1: Full Lifecycle — Bed Admission → Clinical Encounter → Billing → Discharge

### Step 1 — Physical Bed Admission (Login as **Doctor**)
```
admit patient P-1001 to ICU
```
*The wizard starts — fill: ward, bed number, reason for admission, attending doctor.*

```
show patients in ICU
```
*Expected: P-1001 appears with status "admitted" in ICU.*

### Step 2 — Create Inpatient Clinical Encounter (Login as **Doctor**)
```
create encounter for P-1001
```
*Wizard prompts:*
- Encounter type → `inpatient`
- Department → `icu`
- Provider → your name or `none`
- Chief complaint → `Chest pain with shortness of breath`
- Diagnoses → `I21.9`
- Confirm → `yes`

**📌 Note the `ENC-XXXXXXXX-XXXX` ID shown in the response.**

### Step 3 — Add Diagnoses (Login as **Doctor**)
```
add diagnosis I10 to ENC-[YOUR_ID]
add diagnosis J18.9 to ENC-[YOUR_ID]
```

### Step 4 — Generate Prescription (Login as **Doctor**)
```
generate prescription for P-1001
```
*Wizard starts — enter medicines one by one, then type `done`.*

### Step 5 — Close Encounter = Clinical Discharge (Login as **Doctor**)
```
close encounter ENC-[YOUR_ID]
```
*Expected: Visit marked complete. Patient is clinically discharged. Billing workflow can now begin.*

### Step 6 — Add Insurance Policy (Login as **Admin**)
```
show insurance for P-1001
```
*Expected: If "No active policies found" → add one:*
```
add insurance Aetna policy AET-99944 for P-1001
```
*Expected: Returns `POL-XXXXXX` — the policy ID. Patient is now insured.*

### Step 7 — Verify Claimable Status (Login as **Admin**)
```
show insurance for P-1001
```
*Expected: Lists active primary policy with provider name and policy number.*
*The encounter can now be claimed against this policy.*

### Step 8 — Add Charges & Generate Invoice (Login as **Admin**)
```
add charge 99213 $150 to ENC-[YOUR_ID]
add charge 71020 $200 to ENC-[YOUR_ID]
show billing for ENC-[YOUR_ID]
```
*Expected: 2 line items, total charge $350.*

```
generate invoice for ENC-[YOUR_ID]
```
*Expected: Returns `INV-XXXXXXXX`. Invoice created with due date.*

### Step 9 — Submit Insurance Claim (Login as **Admin**)
```
submit claim for ENC-[YOUR_ID]
```
*Expected: Returns `CLM-XXXXXXXX`. Status = "submitted". System auto-finds the primary policy.*

### Step 10 — Post Payment (Login as **Admin**)
```
post payment $350 to CLM-[YOUR_CLM_ID]
```
*Expected: Claim status changes to "paid". Total paid = $350.*

### Step 11 — Verify Final Billing (Login as **Admin** or **Board**)
```
show billing for ENC-[YOUR_ID]
```
*Expected: Shows full breakdown — charges, invoice, claim, payment posted.*

> **Note on discharge:** There is no separate "discharge patient" command. `close encounter` IS the discharge for inpatient encounters. The physical bed is freed via the AdmissionAgent, but the primary discharge record is the closed encounter.



---

## Scenario 2: Security Verification (RBAC Blocks)

Run these checks to verify that RBAC is correctly enforced:

### As **Nurse** — should be blocked from:
```
create encounter for P-1001        ← Access Denied
add charge 99213 to ENC-XXXX       ← Access Denied
generate invoice for ENC-XXXX      ← Access Denied
```

### As **Doctor** — should be blocked from:
```
generate invoice for ENC-XXXX      ← Access Denied (Admin only)
submit claim for ENC-XXXX          ← Access Denied (Admin only)
post payment $200 to CLM-XXXX      ← Access Denied (Admin only)
```

### As **Admin** — should be blocked from:
```
create encounter for P-1001        ← Access Denied (Doctor only)
add diagnosis I10 to ENC-XXXX      ← Access Denied (Doctor only)
```

*All blocked attempts are logged in the audit trail in the Compliance section.*

---

## Scenario 3: Emergency RBAC Access Elevation

This tests the emergency override system where a doctor urgently needs access to a department they don't normally have access to.

### Who can grant overrides?
- **CMO** — can grant overrides to any staff
- **Board** — can grant overrides to any staff
- **Dept Head** — can grant overrides within their domain

### How to grant an override (Login as **CMO** or **Board**)

**Via Settings UI:**
1. Go to **Settings → Emergency Overrides**
2. Click **Grant New Override**
3. Select the staff member (e.g., `doctor_1`)
4. Select the target department (e.g., `er` for ER access)
5. Enter justification: `"Code Blue in ER — ICU doctor assistance needed"`
6. Set duration: `2` hours
7. Click Confirm

**Via API directly (for testing):**
```http
POST /api/emergency-overrides
Authorization: Bearer <cmo_token>
{
  "granted_to_user_id": "<doctor_uuid>",
  "department": "er",
  "justification": "Code Blue in ER — ICU doctor needs immediate assistance",
  "duration_hours": 2
}
```
*Expected: `{ "status": "granted", "expires_at": "..." }`*

### Verify the override works (Login as **Doctor** with override):
```
show patients in ER
```
*Expected BEFORE override: "Access Denied: doctor role cannot access er department"*
*Expected AFTER override: Shows ER patient list (emergency access active)*

### Check the audit trail (Login as **CMO** or **Board**)
Go to **Compliance → Audit Logs** and filter by:
- Event type: `emergency_override`
- Actor: the CMO who granted it

*Expected: Immutable log entry showing who granted, to whom, department, justification, timestamp.*

### Revoke the override early (Login as **CMO**)
```http
DELETE /api/emergency-overrides/<override-id>
{
  "reason": "Emergency resolved, patient stabilized"
}
```
*Override expires automatically at the set duration even without manual revocation.*

### Post-incident review (Login as **Board**)
```http
POST /api/emergency-overrides/<override-id>/review
{
  "review_notes": "Override was appropriate. Patient required immediate ER specialist intervention."
}
```

---

## Quick Reference: Which Account for What

| Task | Login as |
|------|----------|
| Admit patient | Doctor |
| Create encounter | Doctor |
| Add diagnoses | Doctor |
| Close encounter | Doctor |
| Add insurance policy | Admin |
| Check claimable status | Admin |
| Add charges (CPT codes) | Admin or Doctor |
| Generate invoice | Admin |
| Submit insurance claim | Admin |
| Post payment | Admin |
| Discharge patient | Doctor |
| View full financial report | Admin or Board |
| Manage prescription templates | Board or CMO |
| Grant emergency override | CMO or Board |
| View audit trail | Board, CMO, or Admin |
| Create custom roles | Board only |
