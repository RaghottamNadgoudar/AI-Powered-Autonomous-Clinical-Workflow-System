# Comprehensive Architecture & Implementation Document: Clinical Workflow System

This document provides an in-depth technical explanation of the entire Clinical Workflow System, detailing the problem statement, frontend architecture, backend orchestration, data access layers, and all specific workflows (querying, data-entry, and action execution).

---

## 1. Problem Statement & System Goals

Traditional Hospital Information Systems (HIS) and Electronic Health Records (EHR) suffer from rigid user interfaces, siloed data, and steep learning curves. Clinical staff (doctors, nurses) and administrative staff (billing, HR, board members) often struggle to extract actionable insights or execute complex workflows without navigating through dozens of forms.

**The Solution:**
An **Agentic AI-Orchestrated Autonomous Clinical Workflow System**. 
Instead of rigid menus, users interact with the system via natural language (chat) or intelligent dynamic forms. The system acts as a "smart operating system" for the hospital, capable of autonomously routing requests, enforcing strict Role-Based Access Control (RBAC), preventing AI hallucinations, and executing operations across multiple hospital departments (ER, ICU, Pharmacy, Billing, HR).

---

## 2. System Architecture Overview

The system is built on a modern, decoupled architecture:
* **Frontend**: Next.js 14+ (App Router), React, Tailwind CSS.
* **Backend**: FastAPI (Python), asynchronous event loops.
* **AI Layer**: Dual-model architecture combining **Gemini Flash** (for low-latency routing and simple tasks) and **DeepSeek-R1** (for high-reasoning task decomposition and SQL generation).
* **Database & Auth**: Supabase (PostgreSQL) handling Identity, Row Level Security, and structured data storage.
* **Data Retrieval Protocol**: Model Context Protocol (MCP) server for secure native database interaction.

---

## 3. Frontend Architecture

The frontend is designed to adapt dynamically to the user's role and the ongoing conversational context.

### Dynamic Dashboards & Layouts
* **Role-Based Views**: The `(platform)` routing group uses server-side and client-side logic to render role-specific dashboards. A Board Member sees high-level financial and capacity metrics, while a Doctor sees patient encounter lists and active prescriptions.
* **Hybrid Input Modes (Chat vs. Form)**:
  * **Chat Interface**: The primary UI is a conversational pane where users converse with the AI. 
  * **WizardFormModal Bypass**: For complex data entry (e.g., patient admission, encounter creation, or adding billing charges), the AI can inject `wizard_fields` metadata. The frontend detects this and renders a structured React form, allowing the user to bypass the tedious step-by-step chat wizard and submit a payload in a single click via direct API routes (e.g., `/api/wizard/submit`).

---

## 4. Backend Orchestration (`orchestrator.py`)

The "Brain" of the system is the **Clinical Orchestrator**. When a user sends a message, it doesn't just go to a generic LLM. It undergoes a rigorous routing pipeline.

### Step 1: Follow-Up & Regex Fast-Path
Before utilizing LLMs, the orchestrator checks conversation history. If the user says "yes" or "tell me more" (a follow-up), it routes back to the previous agent. It also catches explicit record IDs (e.g., `ENC-` for encounters, `P-` for patients) and routes them instantly.

### Step 2: Dual-Model Consensus Routing (`consensus_router.py`)
To prevent routing failures (e.g., sending a billing request to the pharmacy agent), the system uses a consensus mechanism:
1. **Parallel Voting**: Both the Low-Reasoning Model (Gemini Flash) and the High-Reasoning Model (DeepSeek-R1) analyze the user's role, department, and query. They independently vote on the target department (e.g., `query`, `admission`, `billing`).
2. **Consensus**: If they agree, the system proceeds instantly.
3. **Tiebreaker**: If they disagree, the High-Reasoning Model gets a tiebreaker prompt containing the reasoning of both previous votes to make a final deterministic choice.

### Step 3: Access Control Engine (`engine.py`)
Once a destination is chosen, the `AccessControlEngine` evaluates the request.
* **In-Memory & DB Rules**: Evaluates standard roles (Doctor, Nurse, Admin) and custom dynamic roles loaded from the database.
* **Emergency Overrides**: Checks if the user has an active "break-glass" emergency override allowing temporary elevated access.
* **Granular Matrix**: E.g., A Receptionist has write access to `admission` and `billing`, but only read access to clinical data in `icu` or `er`. A Doctor has write access to `prescription` and `encounter`, but no access to `hr` salaries.
* **Result**: If access is denied, the orchestrator intercepts the request, logs the violation to the `AccessAuditLogger`, and returns a polite denial message to the frontend.

---

## 5. The Query & Data Retrieval Workflow (`query_agent.py`)

The `QueryAgent` is the **only** agent permitted to perform database reads. This strictly separates read (analytical) from write (transactional) boundaries.

### Tier 1: Supabase MCP Client (Primary Path)
Instead of generating raw SQL strings (which are prone to syntax errors and hallucinated columns), the system uses the official **Supabase Model Context Protocol (MCP) Server** running as a Node.js subprocess.
* The LLM operates in an **Agentic Loop**. It is given the live database schema (only tables the user's role is allowed to see).
* It uses native tool calling (e.g., `execute_sql`, `list_tables`) to query the database.
* **Safety**: Because it uses the MCP protocol with a dedicated connection, it bypasses the need to parse raw SQL strings in Python and relies on the LLM's tool-calling accuracy.

### Tier 2: DeepSeek-R1 SQL Fallback
If the MCP subprocess crashes or times out (after 15 seconds):
* DeepSeek-R1 takes over to generate a raw PostgreSQL query.
* **Validation**: A Python validator checks the SQL for forbidden keywords (`DROP`, `INSERT`, `UPDATE`, `--`) and enforces `SELECT` only. 
* **Count Optimization**: Automatically intercepts "how many" queries and rewrites them to use `COUNT(*)` to prevent fetching massive arrays to the Python layer.

### Zero-Hallucination Formatting
* **Critical Medical Queries**: If a user asks for a patient ID, medication, or attending physician, the system **bypasses LLM prose generation entirely** and returns raw JSON arrays to the frontend to guarantee zero hallucinations.
* **Standard Queries**: Safe queries with < 5 results are passed to a low-temperature LLM to format into a friendly sentence, which is then strictly validated against the raw database output to ensure no fake names ("Dr. Smith") were injected.

---

## 6. Action Workflows & Specialized Agents

When a request is an action (a write/update), the Orchestrator dispatches it to a specific Python Agent class. All agents inherit from `BaseAgent`.

### A. Patient Admission (`admission_agent.py`)
* Evaluates requests to admit patients to specific wards (`ICU`, `ER`).
* Checks real-time bed capacity and allocates beds.
* Processes patient discharge events, freeing up hospital resources.

### B. Clinical Encounters (`encounter_agent.py`)
* Manages the lifecycle of a patient visit.
* Doctors and Nurses create an encounter. Doctors can add ICD-10 diagnosis codes and close the encounter.
* Generates `ENC-XXXX` record IDs for traceability.

### C. Pharmacy & Prescriptions (`prescription_agent.py`, `pharmacy_agent.py`)
* **Prescriptions**: Allows Doctors to generate new medication prescriptions (`RX-XXXX`) for active encounters.
* **Pharmacy**: Nurses can mark medications as administered. Tracks inventory levels and triggers reorder alerts if stock is low.

### D. Billing, Finance & Claims (`billing_agent.py`)
* Highly restricted to Admin, Billing Staff, and Board roles.
* Allows Doctors to append CPT procedure charges to encounters.
* Generates Patient Invoices (`INV-XXXX`).
* Interfaces with the `BillingPDFService` to automatically generate standardized medical forms (like **CMS-1500** or **UB-04**) for insurance submission.
* Submits insurance claims (`CLM-XXXX`), handles Prior Authorizations (`PA-XXXX`), and logs claim denials.

### E. Human Resources (`hr_agent.py`)
* Initiates a conversational onboarding wizard to create new staff members (Doctors, Nurses, Admins).
* Integrates with Auth systems to provision new user accounts.

### F. System Configuration (`config_agent.py` & `db_agent.py`)
* Allows admins to create custom hospital roles dynamically, assigning granular matrix permissions.
* Bootstraps the system during the initial launch phase (Phase 0).
* Manages dynamic agents that map to newly created hospital wings.

---

## 7. Audit & Security Layers

Every single action in the system is meticulously logged for HIPAA/compliance reasons.

1. **Access Audit Logger (`access_audit_logger.py`)**: Logs every time the `AccessControlEngine` grants or denies access, recording the exact user UUID, role, target department, and the reason for denial.
2. **Action Audit Logger (`audit_logger.py`)**: Logs the exact payload of any write operation performed by the Action Agents (e.g., the exact dosage of a medication prescribed, or the exact diagnosis code added to an encounter).
3. **Emergency Override Audit**: If a user utilizes the "break-glass" emergency protocol to bypass standard RBAC, the system flags the session and forces a mandatory review by the CMO/Board.

---

## Conclusion
This system represents a state-of-the-art implementation of Agentic workflows. By chaining deterministic RBAC engines, dual-model consensus voting, secure MCP-based database reading, and modular write-agents, it achieves an orchestration pipeline that is secure, scalable, and entirely dynamic based on conversational input.
