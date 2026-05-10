# Insurance & Billing Guide

This guide explains how insurance works in the Clinical Workflow System, what it means in a clinical setting, and the exact queries used to manage it.

---

## 1. How Insurance Works in the System

When a patient visits a hospital, they accrue **Charges** (e.g., $150 for a doctor visit, $200 for an X-Ray). 
Instead of the patient paying the full $350 out of pocket, the hospital sends an **Invoice** and a **Claim** to the patient's **Insurance Policy** (e.g., Aetna, BlueCross).
The insurance company reviews the claim, pays a portion of it (a **Payment**), and the patient might pay the rest.

### The 6 Steps of Insurance in ClinicalOS
Your system models this exact flow via the `BillingAgent`. Here is the lifecycle of a visit's finances:

1. **The Policy (POL):** The patient must have an active insurance policy on file.
2. **The Encounter (ENC):** The clinical visit where medical services happen.
3. **The Charges:** The specific medical services billed to the encounter (CPT codes + prices).
4. **The Invoice (INV):** The formal bill generated for the total charges.
5. **The Claim (CLM):** The request sent to the insurance company asking them to pay the invoice.
6. **The Payment:** The money received from the insurance company to pay off the claim.

---

## 2. Walkthrough: Managing Insurance

*Note: The following tasks should be performed by users with the **Admin** or **Board** role. Doctors can add charges, but cannot generate invoices or submit claims.*

### Step 1: Check if a patient has insurance
> *"show insurance for P-1001"*

**What it does:** Checks the database to see if Patient P-1001 has any active policies.

### Step 2: Add an insurance policy
> *"add insurance Aetna policy AET-99944 for P-1001"*

**What it does:** Links a new primary insurance policy to the patient. It returns a `POL-XXXX` record ID.

### Step 3: Add charges to their visit
> *"add charge 99213 $150 to ENC-12345"*

**What it does:** Adds a medical billing code (99213 is a standard doctor visit code) and a $150 price tag to the encounter.

### Step 4: Generate the bill
> *"generate invoice for ENC-12345"*

**What it does:** Totals up all the charges and creates an official invoice (`INV-XXXX`).

### Step 5: Ask insurance to pay
> *"submit claim for ENC-12345"*

**What it does:** The system automatically looks up the patient's primary insurance policy from Step 2, and submits a claim (`CLM-XXXX`) for the total invoice amount. The status becomes "submitted".

### Step 6: Receive the money
> *"post payment $150 to CLM-XXXX"*

**What it does:** Records that the insurance company actually paid the claim. The claim status changes to "paid".

### Step 7: See the final summary
> *"show billing for ENC-12345"*

**What it does:** Shows you the complete financial story: The total charges, the generated invoice, the submitted claim, and the payments received against it.
