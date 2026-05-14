# Clinical Encounter & Billing Guide

This guide provides a comprehensive overview of how medical billing and insurance work in the Clinical Workflow System. It explains clinical coding terminology (CPT and ICD) and outlines the exact natural language keywords used to trigger billing and encounter workflows.

---

## 1. Medical Coding Terminology

The system bridges the gap between clinical actions (diagnosing a patient) and administrative actions (billing for a service) using standard medical codes.

### ICD-10 Codes (Diagnoses)
*   **What it is:** International Classification of Diseases.
*   **What it does:** It tells the insurance company **WHY** the patient was seen. It represents the patient's medical condition or diagnosis.
*   **Examples:**
    *   `J18.9` (Pneumonia, unspecified organism)
    *   `I10` (Essential primary hypertension)
    *   `Z00.00` (Encounter for general adult medical examination without abnormal findings)
*   **Who enters it:** The Doctor (via the `EncounterAgent`).

### CPT Codes (Procedures & Charges)
*   **What it is:** Current Procedural Terminology.
*   **What it does:** It tells the insurance company **WHAT** service was provided. This dictates how much the hospital gets paid.
*   **Examples:**
    *   `99213` (Outpatient office visit, established patient, 15 minutes)
    *   `71020` (Chest X-Ray, 2 views)
    *   `33510` (Coronary artery bypass)
*   **Who enters it:** The Admin or Doctor (via the `BillingAgent`).

---

## 2. How Insurance Works in the System

When a patient visits a hospital, they accrue **Charges** (e.g., $150 for a doctor visit CPT code, $200 for an X-Ray CPT code). 
Instead of the patient paying the full $350 out of pocket, the hospital sends an **Invoice** and a **Claim** to the patient's **Insurance Policy** (e.g., Aetna, BlueCross).
The insurance company reviews the claim, pays a portion of it (a **Payment**), and the patient might pay the rest.

### The 6 Steps of Insurance in ClinicalOS
Your system models this exact flow via the `BillingAgent`. Here is the lifecycle of a visit's finances:

1. **The Policy (POL):** The patient must have an active insurance policy on file.
2. **The Encounter (ENC):** The clinical visit where medical services happen (and where ICD codes are recorded).
3. **The Charges:** The specific medical services billed to the encounter (CPT codes + prices).
4. **The Invoice (INV):** The formal bill generated for the total charges.
5. **The Claim (CLM):** The request sent to the insurance company asking them to pay the invoice.
6. **The Payment:** The money received from the insurance company to pay off the claim.

---

## 3. Workflow Keywords & Commands

The system uses early-pattern routing to intercept specific keywords and map them directly to the `EncounterAgent` or `BillingAgent`. Below is the complete list of supported commands.

### Clinical Workflow (Doctor Actions)

| Command / Keyword | Example | Action |
| :--- | :--- | :--- |
| **"create encounter"** | `create encounter for P-1001` | Opens a new visit record. Initiates a wizard asking for department, complaint, and initial ICD code. Returns an `ENC-` ID. |
| **"add diagnosis"** | `add diagnosis J18.9 to ENC-12345` | Appends an ICD-10 diagnosis code to the encounter to justify future charges. |
| **"close encounter"** | `close encounter ENC-12345` | Marks the clinical visit as complete. This signifies to billing that the patient has been discharged and the bill can be finalized. |
| **"show encounter"** | `show encounter ENC-12345` | Retrieves the clinical summary, including complaint, diagnoses, and status. |

### Financial & Billing Workflow (Admin/Board Actions)

| Command / Keyword | Example | Action |
| :--- | :--- | :--- |
| **"add insurance"** | `add insurance Aetna policy AET-99944 for P-1001` | Links a primary insurance policy to a patient, replacing "Self-pay". Returns a `POL-` ID. |
| **"show insurance"** | `show insurance for P-1001` | Verifies active coverage and policy numbers. |
| **"add charge"** | `add charge 99213 $150 to ENC-12345` | Adds a CPT procedural code and fee to the encounter. |
| **"generate invoice"** | `generate invoice for ENC-12345` | Finalizes charges and creates a formal bill. Returns an `INV-` ID. |
| **"submit claim"** | `submit claim for ENC-12345` | Looks up the primary insurance policy and submits the invoice for payment. Returns a `CLM-` ID. |
| **"post payment"** | `post payment $150 to CLM-12345` | Records money received from the insurance company, marking the claim as "paid" or "partial". |
| **"show billing"** | `show billing for ENC-12345` | Retrieves a full financial summary of the encounter (charges, invoices, claims, and remaining balance). |

---

## 4. Security Note (RBAC)

These keywords are strictly governed by the Access Control Engine.
- **Nurses** are blocked from triggering any billing commands.
- **Doctors** can manage encounters and add charges, but cannot generate invoices or submit claims.
- **Admins** manage the entire revenue cycle (insurance, invoices, claims) but cannot alter clinical diagnoses or create encounters.
