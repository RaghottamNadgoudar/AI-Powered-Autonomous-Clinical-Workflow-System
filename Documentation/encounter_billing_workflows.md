# Clinical Encounter and Billing Workflows

This document outlines the core clinical and financial workflows implemented in the AI-Orchestrated Autonomous Clinical Workflow System. It explains what an encounter is, the actions that can be performed, how the system enforces security through Role-Based Access Control (RBAC), and how to verify the end-to-end functionality.

---

## 1. What is an Encounter?

In the context of this hospital system, an **Encounter** is a comprehensive record of a single patient visit or clinical interaction. It acts as the central hub that ties together all clinical data, procedures, and financial transactions related to that specific visit.

An encounter links:
*   **Patient:** Who received care.
*   **Provider:** The doctor responsible for the care.
*   **Department:** Where the care took place (e.g., General, Outpatient, ICU).
*   **Clinical Data:** Chief complaint, diagnoses, and status (active vs. closed).
*   **Financial Data:** Line item charges, invoices, insurance claims, and payments.

**Why are there two separate tables for `patients` and `encounters`?**
They represent a classic **One-to-Many** relationship in healthcare data architecture:
*   **`patients` (The Person):** Holds permanent demographic information (e.g., Name, Date of Birth, Gender). A patient exists here only once.
*   **`encounters` (The Event/Visit):** Holds information about a specific visit at a specific point in time. A patient can have multiple encounters over their lifetime (e.g., an ER visit in January, an outpatient checkup in May). Each encounter has its own separate bill, diagnosis, and attending provider.

The system uses intelligent agents to manage this lifecycle autonomously:
*   **EncounterAgent:** Handles the clinical side (creating encounters, updating diagnoses, closing visits).
*   **BillingAgent:** Handles the financial side (adding charges, generating invoices, submitting insurance claims, posting payments).

---

## 2. Implemented Actions

The following actions are fully implemented and can be triggered via natural language through the AI Chat Interface.

### 2.1 Encounter Agent (Clinical Actions)
These actions modify the clinical state of the visit.

*   **Create Encounter:** `create encounter for P-1001`
    *   *Description:* Initiates a multi-turn, interactive conversational wizard. The AI Assistant will step-by-step ask for the encounter type (inpatient/outpatient), department, provider, chief complaint, and initial diagnoses before finalizing the creation.
*   **Add Diagnosis:** `add diagnosis J18.9 to ENC-XXXXXXXX`
    *   *Description:* Appends an ICD-10 diagnosis code to an active encounter.
*   **Close Encounter:** `close encounter ENC-XXXXXXXX`
    *   *Description:* Marks the clinical visit as complete. *Note:* Closing an encounter automatically triggers a backend process to generate a draft invoice for the billing department.
*   **View Encounter:** `show encounter ENC-XXXXXXXX`
    *   *Description:* Retrieves a clinical summary of the encounter.

### 2.2 Billing Agent (Financial & Insurance Actions)
These actions manage the revenue cycle and insurance coverage for a patient/encounter.

*   **Add Insurance:** `add insurance Aetna policy AET-99944 for P-1001`
    *   *Description:* Links a new insurance policy to a patient. The AI automatically parses the provider name ("Aetna") and policy number ("AET-99944") from the prompt. Patients default to "Self-pay" until a policy is added.
*   **View Insurance:** `show insurance for P-1001`
    *   *Description:* Retrieves a list of active policies for a patient and confirms coverage status. Once active, submitting a claim for an encounter will automatically utilize this policy.
*   **Add Charge:** `add charge 99213 $150 to ENC-XXXXXXXX`
    *   *Description:* Adds a CPT procedure code and associated fee to the encounter's bill.
*   **Generate Invoice:** `generate invoice for ENC-XXXXXXXX`
    *   *Description:* Finalizes the draft charges and generates a formal invoice with a calculated due date.
*   **Submit Claim:** `submit claim for ENC-XXXXXXXX`
    *   *Description:* Looks up the patient's primary insurance policy and submits the finalized invoice as an insurance claim.
*   **Post Payment:** `post payment $200 to CLM-XXXXXXXX`
    *   *Description:* Records a payment against an insurance claim. Automatically updates the claim status to `partial` or `paid` based on the remaining balance.
*   **View Billing:** `show billing for ENC-XXXXXXXX`
    *   *Description:* Retrieves a comprehensive financial summary, including total charges, total paid, and the current outstanding balance.

---

## 3. Role-Based Access Control (RBAC)

The system strictly enforces permissions across all actions. Access is evaluated at two levels: the global Access Engine (which gates access to virtual departments) and the individual Agents (which gate specific actions).

| Action | Allowed Roles | Blocked Roles |
| :--- | :--- | :--- |
| **View Encounters** | Doctor, Nurse, Admin, Board | (None) |
| **Create/Close Encounter** | Doctor, Admin | Nurse, Board |
| **Add Diagnosis** | Doctor | Nurse, Admin, Board |
| **View Billing/Invoices** | Admin, Board, Doctor | Nurse |
| **Add Charges** | Doctor, Admin | Nurse, Board |
| **Generate Invoices** | Admin, Board | Doctor, Nurse |
| **Submit Claims** | Admin, Board | Doctor, Nurse |
| **Post Payments** | Admin, Board | Doctor, Nurse |

---

## 4. End-to-End Verification Guide

To test the system, you can follow this step-by-step verification script. You must log out and log back in as the specified roles to verify both the "happy path" and the security blocks.

### Step 1: Verify Nurse Limitations
1. **Login as:** Nurse
2. **Test View:** `show encounters for P-1001` *(Expected: Shows list of encounters)*
3. **Test Security (Clinical):** `create encounter for P-1001` *(Expected: Access Denied)*
4. **Test Security (Financial):** `add charge 99213 to ENC-...` *(Expected: Access Denied)*

### Step 2: Drive the Clinical Workflow
1. **Login as:** Doctor
2. **Create Encounter:** `create encounter for P-1001`
    *   *Follow the wizard prompts:* "outpatient" → "general" → "none" → "Routine checkup" → "Z00.00" → "yes".
    *   *Result:* Note the generated ID (e.g., `ENC-12345678-ABCD`).
3. **Add Diagnosis:** `add diagnosis I10 to ENC-[YOUR_ID]` *(Expected: Success)*
4. **Test Security (Financial Finalization):** `generate invoice for ENC-[YOUR_ID]` *(Expected: Access Denied)*
5. **Close Encounter:** `close encounter ENC-[YOUR_ID]` *(Expected: Success, visit marked closed)*

### Step 3: Complete the Revenue Cycle
1. **Login as:** Admin
2. **Add Charge:** `add charge 99213 $150 to ENC-[YOUR_ID]` *(Expected: Success)*
3. **Add Second Charge:** `add charge 71020 $200 to ENC-[YOUR_ID]` *(Expected: Success)*
4. **Verify Balance:** `show billing for ENC-[YOUR_ID]` *(Expected: Shows 2 items, total $350)*
5. **Generate Invoice:** `generate invoice for ENC-[YOUR_ID]` *(Expected: Returns an `INV-` ID)*
6. **Submit Claim:** `submit claim for ENC-[YOUR_ID]` *(Expected: Returns a `CLM-` ID)*
7. **Post Payment:** `post payment $350 to CLM-[YOUR_CLAIM_ID]` *(Expected: Claim status changes to `paid`)*
8. **Test Security (Clinical):** `create encounter for P-1001` *(Expected: Access Denied)*

### Step 4: Executive Oversight
1. **Login as:** Board (or CMO)
2. **Test View:** `show billing for ENC-[YOUR_ID]` *(Expected: Shows financial summary)*
3. **Test Global Query:** `how many claims are paid?` *(Expected: QueryAgent calculates the total)*

---

## 5. Technical Routing Note

When a user submits a prompt, the system routes the message intelligently:
1.  **Session Passthrough:** If a user is mid-wizard (e.g., creating an encounter), the message bypasses normal routing and goes straight to the active `EncounterAgent`.
2.  **Early Pattern Routing:** For specific actions (e.g., `"add charge"`), regex patterns ensure the message hits the `BillingAgent` before the LLM attempts generic classification.
3.  **Dual-Tier Query Resolution:** For complex data questions, the `QueryAgent` takes over. It first attempts to resolve the query via **Tier 1 (Supabase MCP)** for ultra-fast, secure execution. If the query requires complex reasoning (e.g., multi-table joins), it automatically falls back to **Tier 2 (DeepSeek-R1 SQL generation)** to fulfill the request. All data access during this phase is strictly filtered by the user's RBAC scope.
