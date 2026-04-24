# Persona Feature & Permission Matrix

This document provides a final summary of exactly what each persona can see and do within the Clinical Workflow System, covering both the **Frontend UI** and **Backend RBAC**.

---

## 1. Sidebar Navigation Visibility
*Which menu items are visible in the sidebar.*

| Feature | CMO | Doctor | Nurse | Admin | Board |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **Dashboard** | ✅ | ✅ | ✅ | ✅ | ✅ |
| **ICU** | ✅ | ✅ | ✅ | ❌ | ❌ |
| **Patients** | ✅ | ✅ | ✅ | ❌ | ❌ |
| **Emergency Room** | ✅ | ✅ | ✅ | ❌ | ❌ |
| **Surgery** | ✅ | ✅ | ❌ | ❌ | ❌ |
| **Pharmacy** | ✅ | ✅ | ✅ | ✅ | ❌ |
| **Laboratory** | ✅ | ✅ | ✅ | ❌ | ❌ |
| **Radiology** | ✅ | ✅ | ❌ | ❌ | ❌ |
| **Resources** | ✅ | ❌ | ❌ | ✅ | ❌ |
| **Staff** | ✅ | ❌ | ❌ | ✅ | ❌ |
| **Departments** | ✅ | ❌ | ❌ | ❌ | ✅ |
| **Analytics** | ✅ | ❌ | ❌ | ❌ | ✅ |
| **Finance** | ✅ | ❌ | ❌ | ✅ | ✅ |
| **Compliance** | ✅ | ❌ | ❌ | ✅ | ✅ |

---

## 2. API & Data Permissions (RBAC)
*What actions the persona is authorized to perform via the backend API.*

### 🩺 Clinical Personas
*   **CMO (Chief Medical Officer):**
    *   `read:all_clinical_data` — Full visibility across all departments.
    *   `read:audit_logs` — Access to the immutable Supabase audit trail.
    *   `read:analytics` — Can view hospital-wide performance metrics.
*   **Doctor:**
    *   `read:patient_records` — Access to detailed medical history.
    *   `write:clinical_notes` — Can add/update patient diagnoses.
    *   `read:icu_status` — Can check bed and ventilator availability.
*   **Nurse:**
    *   `read:icu_status` — **(Fixed)** Now has access to bed status and ICU monitoring.
    *   `read:department_data` — Can view clinical data for their assigned ward.

### ⚙️ Administrative & Governance
*   **Admin:**
    *   `manage:users` — Can create and modify staff accounts.
    *   `read:audit_logs` — Access to security and compliance logs.
    *   `manage:inventory` — Access to resources and equipment management.
*   **Board Member:**
    *   `read:analytics` — Strategic view of hospital metrics.
    *   `read:audit_logs` — Governance oversight of system activity.

---

## 3. AI Agent Capabilities
*How the AI Assistant (Chat & Agent Mode) interacts with each persona.*

| Capability | CMO | Doctor | Nurse | Admin |
| :--- | :--- | :--- | :--- | :--- |
| **Data Injection** | Full Hospital | Dept-specific | Ward-specific | Inventory only |
| **Context Awareness** | "You are the CMO..." | "You are a Doctor..." | "You are a Nurse..." | "You are an Admin..." |
| **Orchestration** | Complex hospital-wide tasks | Clinical workflows | Bed/Medication tasks | Resource allocation |
| **Audit Logging** | Every action logged | Every action logged | Every action logged | Every action logged |

---

## 4. Verification Checklist
1.  ✅ **Nurse Access:** Log in as `nurse_1` -> Verify ICU sidebar item is visible -> Ask "how many beds free" -> AI injects real-time bed data.
2.  ✅ **Audit Integrity:** Log in as `cmo_1` -> Go to Compliance -> Verify real-time logs are loading from Supabase.
3.  ✅ **Zero-Trust:** Try to access `/compliance` as a Nurse -> Sidebar should hide it; Backend should return 403 Forbidden.
4.  ✅ **Immutable Trail:** Perform any action -> Check Supabase dashboard -> Verify `entry_hash` and `previous_hash` are generated.
