# Hospital Access Control Rules (RBAC + ABAC)

## Overview

This document defines the access control model for the Clinical Workflow System, combining Role-Based Access Control (RBAC) with Attribute-Based Access Control (ABAC) to mirror real-world hospital management scenarios.

## Core Principles

1. **Need-to-Know Basis**: Users can only access information necessary for their job function
2. **Hierarchical Authority**: Higher roles have broader access but not unlimited access
3. **Department Boundaries**: Clinical staff primarily access their own department data
4. **Cross-Department Collaboration**: Certain roles can access multiple departments for coordination
5. **Sensitive Data Protection**: Financial, HR, and compliance data have strict access controls
6. **Emergency Override**: Critical care scenarios may require temporary elevated access

---

## Role Definitions & Access Matrix

### 1. Hospital Board (board)
**Purpose**: Strategic oversight, governance, institutional policy

**Access Rights**:
- ✅ **HR Department**: Full access (hire, fire, view all staff, set policies)
- ✅ **Finance Department**: Full access (budgets, billing, financial reports)
- ✅ **Compliance Functions**: Full access (audit logs, policy enforcement, incident reports)
- ✅ **All Clinical Departments**: Read-only access (high-level metrics, capacity, alerts)
- ✅ **Admin Department**: Full access (system configuration, reporting)
- ❌ **Patient Medical Records**: No direct access (HIPAA compliance - must go through CMO)
- ❌ **Individual Clinical Operations**: Cannot override clinical decisions

**Rationale**: Board governs the institution but doesn't practice medicine. They need financial and operational oversight without interfering in clinical care. Compliance is a Board-level function, not a separate department.

---

### 2. Chief Medical Officer (cmo)
**Purpose**: Medical leadership, clinical quality, cross-department coordination

**Access Rights**:
- ✅ **All Clinical Departments**: Full access (ICU, ER, Surgery, Pharmacy, Radiology, Lab)
- ✅ **HR Department**: Read access (view staff), limited write (recommend hires, cannot directly hire)
- ✅ **Finance Department**: Read access (department budgets, cost analysis)
- ✅ **Compliance Functions**: Read access (clinical quality metrics, incident reports)
- ✅ **Patient Records**: Full access across all departments
- ✅ **Resource Allocation**: Can reassign staff/equipment across departments in emergencies
- ❌ **HR Hiring/Firing**: Cannot directly hire/fire (must go through Board)
- ❌ **Financial Transactions**: Cannot approve payments (must go through Finance)

**Rationale**: CMO is the medical authority and needs visibility across all clinical operations for quality assurance and coordination, but doesn't control HR or finances directly. CMO has access to compliance data for quality oversight.

---

### 3. Department Head (dept_head)
**Purpose**: Manage a specific clinical department, coordinate with other departments

**Access Rights**:
- ✅ **Own Department**: Full access (all operations, staff management, resource allocation)
- ✅ **Other Clinical Departments**: Limited read access (bed availability, staff on-call, equipment status)
- ✅ **HR Department**: Read access (view staff in own department), request access (submit hiring requests)
- ✅ **Finance Department**: Read access (own department budget), request access (submit budget requests)
- ✅ **Pharmacy**: Read/write access (medication orders for own department patients)
- ✅ **Lab/Radiology**: Read/write access (order tests, view results for own department patients)
- ✅ **Patient Records**: Full access for patients in own department, read access for transferred patients
- ❌ **Other Departments' Operations**: Cannot modify other departments' schedules, staff, or resources
- ❌ **HR Hiring**: Cannot hire staff (must request through HR)
- ❌ **Financial Approval**: Cannot approve budgets (must request through Finance)

**Rationale**: Department heads manage their domain but need coordination with other departments for patient transfers, consultations, and resource sharing.

---

### 4. Doctor (doctor)
**Purpose**: Provide medical care, diagnose, prescribe, coordinate patient treatment

**Access Rights**:
- ✅ **Own Department**: Full clinical access (patient records, treatment plans, orders)
- ✅ **Assigned Patients**: Full access regardless of department (for consultations, transfers)
- ✅ **Pharmacy**: Write access (prescribe medications, check drug interactions)
- ✅ **Lab/Radiology**: Write access (order tests), read access (view results)
- ✅ **Other Departments**: Read access (bed availability for transfers, specialist availability)
- ✅ **HR Department**: Read access (view staff schedules, on-call doctors, nurse availability)
- ✅ **Equipment**: Read access (availability), request access (reserve equipment)
- ❌ **Other Patients' Records**: Cannot access patients not assigned to them (HIPAA)
- ❌ **HR Operations**: Cannot view salaries, hire/fire staff
- ❌ **Finance**: Cannot view billing details, budgets (except own patients' insurance status)
- ❌ **Compliance**: Cannot access audit logs, incident reports (unless involved)

**Rationale**: Doctors need broad clinical access for patient care but are restricted from administrative and financial data. They can see staff availability for coordination but not HR details.

---

### 5. Nurse (nurse)
**Purpose**: Patient care, medication administration, vital monitoring, care coordination

**Access Rights**:
- ✅ **Own Department**: Full clinical access (assigned patients, care plans, vital signs)
- ✅ **Assigned Patients**: Full access to care plans, medication schedules, vital history
- ✅ **Pharmacy**: Read access (view medication orders, check administration times)
- ✅ **Lab/Radiology**: Read access (view test results for assigned patients)
- ✅ **Equipment**: Read access (availability), write access (mark equipment in-use/available)
- ✅ **HR Department**: Read access (view shift schedules, on-call staff in own department)
- ✅ **Other Departments**: Read access (bed availability for patient transfers)
- ❌ **Prescribing**: Cannot prescribe medications (must be ordered by doctor)
- ❌ **Other Patients**: Cannot access patients not assigned to them
- ❌ **HR Operations**: Cannot view salaries, hiring decisions
- ❌ **Finance**: No access to billing, budgets
- ❌ **Compliance**: No access to audit logs

**Rationale**: Nurses need clinical access for their assigned patients and coordination information, but cannot prescribe or access administrative data.

---

### 6. Administrator (admin)
**Purpose**: System administration, scheduling, reporting, non-clinical operations

**Access Rights**:
- ✅ **Admin Department**: Full access (system configuration, user management, reporting)
- ✅ **All Departments**: Read access (schedules, capacity, resource utilization)
- ✅ **HR Department**: Read access (staff lists, schedules), limited write (update schedules)
- ✅ **Finance Department**: Read access (reports), limited write (data entry)
- ✅ **Equipment**: Full access (maintenance schedules, inventory management)
- ✅ **Compliance**: Read access (generate reports, view audit logs)
- ❌ **Patient Medical Records**: No access (not clinical staff)
- ❌ **Clinical Operations**: Cannot modify treatment plans, prescribe, order tests
- ❌ **HR Hiring/Firing**: Cannot hire/fire (can only manage schedules)
- ❌ **Financial Approval**: Cannot approve budgets or payments

**Rationale**: Admins manage the system and operations but have no clinical authority and limited access to sensitive patient data.

---

## Department-Specific Access Rules

### HR Department Access
**Who Can Access**:
- **Board**: Full access (hire, fire, set salaries, view all staff data)
- **CMO**: Read access (view staff qualifications, schedules), request access (recommend hires)
- **Dept Head**: Read access (view own department staff), request access (submit hiring requests)
- **Doctor**: Read access (view staff availability, on-call schedules, nurse assignments)
- **Nurse**: Read access (view shift schedules, on-call staff in own department)
- **Admin**: Read access (staff lists, schedules), limited write (update schedules)

**Restricted Data**:
- Salaries: Board only
- Performance reviews: Board, CMO, Dept Head (own staff only)
- Hiring/firing decisions: Board only
- Disciplinary actions: Board, CMO, Dept Head (own staff only)

---

### Finance Department Access
**Who Can Access**:
- **Board**: Full access (budgets, billing, financial reports, approve payments)
- **CMO**: Read access (department budgets, cost analysis)
- **Dept Head**: Read access (own department budget), request access (submit budget requests)
- **Doctor**: No access (except patient insurance status for care planning)
- **Nurse**: No access
- **Admin**: Read access (reports), limited write (data entry, invoice processing)

**Restricted Data**:
- Budget approval: Board only
- Payment authorization: Board, Finance Dept Head
- Salary information: Board only
- Patient billing: Finance staff only (doctors can see insurance status)

---

### Pharmacy Department Access
**Who Can Access**:
- **Board**: Read access (inventory levels, costs)
- **CMO**: Full access (oversight, drug formulary decisions)
- **Dept Head**: Full access (own department medication orders)
- **Doctor**: Write access (prescribe medications), read access (drug interactions, inventory)
- **Nurse**: Read access (medication orders, administration schedules), write access (mark administered)
- **Admin**: Read access (inventory reports)
- **Pharmacy Staff**: Full access (dispense, inventory management, drug interactions)

**Restricted Data**:
- Controlled substances: Requires additional audit trail (all prescriptions logged)
- Drug costs: Board, CMO, Pharmacy Dept Head only

---

### Lab/Radiology Department Access
**Who Can Access**:
- **Board**: Read access (utilization metrics, costs)
- **CMO**: Full access (oversight, quality assurance)
- **Dept Head**: Full access (own department test orders)
- **Doctor**: Write access (order tests), read access (view results for assigned patients)
- **Nurse**: Read access (view results for assigned patients)
- **Admin**: Read access (scheduling, equipment utilization)
- **Lab/Radiology Staff**: Full access (process tests, enter results, equipment management)

**Restricted Data**:
- Test results: Only accessible to ordering physician and patient's care team
- Quality control data: CMO, Lab/Radiology Dept Head only

---

### ICU/ER/Surgery Departments Access
**Who Can Access**:
- **Board**: Read access (capacity, utilization, high-level metrics)
- **CMO**: Full access (oversight, quality assurance, resource allocation)
- **Dept Head**: Full access (own department operations)
- **Doctor**: Full access (assigned patients), read access (bed availability, equipment)
- **Nurse**: Full access (assigned patients), read access (department resources)
- **Admin**: Read access (scheduling, capacity planning)

**Cross-Department Access**:
- Doctors can access patient records across departments if patient is transferred or consultation requested
- Dept Heads can view bed availability and staff on-call in other departments for coordination
- CMO can access all departments for oversight and emergency resource allocation

---

### Compliance Functions Access
**Who Can Access**:
- **Board**: Full access (audit logs, incident reports, policy enforcement)
- **CMO**: Read access (clinical quality metrics, incident reports)
- **Dept Head**: Read access (own department incidents, quality metrics)
- **Doctor/Nurse**: No access (unless involved in specific incident)
- **Admin**: Read access (generate compliance reports)
- **Compliance Staff**: Full access (investigations, audits, policy enforcement)

**Note**: Compliance is a cross-departmental function, not a separate department. Compliance staff typically report to the Board and work across all departments for auditing and oversight.

**Restricted Data**:
- Audit logs: Board, Compliance staff only
- Incident investigations: Board, CMO, Compliance staff, involved parties only
- Policy violations: Board, Compliance staff only

---

## Special Access Scenarios

### 1. Emergency Override
**Scenario**: Critical patient emergency requiring immediate access to resources outside normal permissions

**Rules**:
- CMO can grant temporary elevated access to any clinical staff
- Dept Head can grant temporary access within own department
- All emergency overrides are logged and require post-incident review
- Override expires after 24 hours or when emergency is resolved

**Example**: ER doctor needs immediate access to ICU bed during mass casualty event

---

### 2. Patient Transfer
**Scenario**: Patient moves from one department to another

**Rules**:
- Transferring doctor retains read access for 48 hours (continuity of care)
- Receiving department gains full access immediately
- Both departments can view transfer notes and history
- Original department loses write access upon transfer completion

**Example**: Patient transferred from ER to ICU - ER doctor can still view records for 48 hours

---

### 3. Consultation Request
**Scenario**: Specialist consultation requested from another department

**Rules**:
- Consulting doctor gains read access to relevant patient records
- Consulting doctor can write consultation notes
- Consulting doctor cannot modify primary treatment plan (only recommend)
- Access expires 7 days after consultation unless follow-up requested

**Example**: ICU requests cardiology consultation - cardiologist can view ICU patient records

---

### 4. On-Call Coverage
**Scenario**: Doctor covering for another doctor's patients

**Rules**:
- On-call doctor gains temporary full access to covered patients
- Access is time-limited to on-call shift duration
- All actions are logged with "on-call coverage" flag
- Primary doctor retains access and is notified of significant changes

**Example**: Night shift doctor covering ICU patients

---

### 5. Quality Assurance Review
**Scenario**: CMO or Dept Head reviewing clinical quality metrics

**Rules**:
- Can access de-identified patient data for statistical analysis
- Can access specific cases flagged for quality review
- Cannot access patient records for non-clinical purposes
- All QA access is logged and auditable

**Example**: CMO reviewing surgical complication rates

---

## Data Classification & Sensitivity Levels

### Level 1: Public (No Restrictions)
- Department names and general descriptions
- Hospital contact information
- General visiting hours and policies

### Level 2: Internal (Staff Only)
- Staff schedules and on-call rotations
- Equipment availability and locations
- Bed capacity and utilization metrics
- General department statistics

### Level 3: Confidential (Role-Based Access)
- Patient medical records (clinical staff only)
- Staff qualifications and certifications (HR, management)
- Department budgets (management, finance)
- Incident reports (compliance, management)

### Level 4: Highly Confidential (Restricted Access)
- Patient psychiatric records (treating physician only)
- Staff salaries and compensation (Board, HR Director)
- Financial transactions and payments (Board, Finance)
- Audit logs and investigations (Board, Compliance)
- Controlled substance prescriptions (DEA-registered physicians, Pharmacy)

### Level 5: Restricted (Explicit Authorization Required)
- Board meeting minutes (Board members only)
- Legal documents and litigation records (Board, Legal Counsel)
- Security credentials and system access keys (IT Security)
- Whistleblower reports (Board, Compliance Director)

---

## Implementation Guidelines

### 1. Default Deny Principle
- All access is denied by default
- Permissions must be explicitly granted
- Absence of permission = no access

### 2. Least Privilege Principle
- Users receive minimum permissions needed for their role
- Temporary elevated access requires justification and approval
- Regular access reviews to remove unused permissions

### 3. Separation of Duties
- No single role can complete sensitive transactions alone
- HR hiring requires Board approval
- Financial payments require dual authorization
- Clinical decisions require physician oversight

### 4. Audit Trail Requirements
- All access to sensitive data is logged
- Failed access attempts are logged and monitored
- Emergency overrides require post-incident review
- Audit logs are immutable and retained for 7 years (HIPAA compliance)

### 5. Dynamic Access Control
- Access can be granted/revoked in real-time
- Temporary access expires automatically
- Role changes immediately affect permissions
- Department transfers update access within 1 hour

---

## Access Control Enforcement Points

### 1. API Gateway Level
- JWT token validation (role, department, restrictions)
- Rate limiting per role
- IP whitelisting for sensitive operations

### 2. Orchestrator Level
- Department-based routing
- Cross-department access validation
- Emergency override handling

### 3. Agent Level
- Action-specific permission checks
- Data filtering based on role
- Audit logging for all operations

### 4. Database Level
- Row-level security (RLS) policies
- Column-level encryption for sensitive data
- Audit triggers on sensitive tables

---

## Real-World Scenarios & Expected Behavior

### Scenario 1: Doctor Asks "How many nurses are available?"
**Context**: Doctor in ICU department wants to know nurse availability

**Expected Behavior**:
- ✅ Doctor can see: Number of nurses on-duty in ICU, their shift times, specializations
- ✅ Doctor can see: Which nurses are assigned to which patients
- ✅ Doctor can see: On-call nurses for ICU department
- ❌ Doctor cannot see: Nurse salaries, performance reviews, personal contact info
- ❌ Doctor cannot see: Nurses in other departments (unless requesting consultation)

**Access Path**: Doctor → HR Agent (read-only, filtered by department + role)

---

### Scenario 2: Dept Head Asks "Show me surgery schedule for next week"
**Context**: Surgery Dept Head wants to view upcoming surgeries

**Expected Behavior**:
- ✅ Dept Head can see: All surgeries scheduled in Surgery department
- ✅ Dept Head can see: Assigned surgeons, nurses, equipment, OR rooms
- ✅ Dept Head can see: Patient names and procedure types
- ✅ Dept Head can modify: Schedule changes, staff assignments, resource allocation
- ❌ Dept Head cannot see: Detailed patient medical history (unless treating physician)
- ❌ Dept Head cannot see: Surgeries in other departments

**Access Path**: Dept Head → Surgery Agent (full access to own department)

---

### Scenario 3: Board Member Asks "What's our monthly payroll cost?"
**Context**: Board member reviewing financial metrics

**Expected Behavior**:
- ✅ Board can see: Total payroll by department
- ✅ Board can see: Individual staff salaries
- ✅ Board can see: Overtime costs, benefits, total compensation
- ✅ Board can see: Year-over-year comparisons, budget vs actual
- ❌ Board cannot see: Individual patient medical records
- ❌ Board cannot see: Specific clinical decisions or treatment plans

**Access Path**: Board → Finance Agent (full access) + HR Agent (full access)

---

### Scenario 4: Nurse Asks "What medications are due for my patients?"
**Context**: Nurse checking medication administration schedule

**Expected Behavior**:
- ✅ Nurse can see: All medications for assigned patients
- ✅ Nurse can see: Dosages, administration times, special instructions
- ✅ Nurse can see: Drug interaction warnings
- ✅ Nurse can mark: Medications as administered
- ❌ Nurse cannot see: Medications for non-assigned patients
- ❌ Nurse cannot: Prescribe new medications or change dosages
- ❌ Nurse cannot see: Medication costs or pharmacy inventory

**Access Path**: Nurse → Pharmacy Agent (read-only for assigned patients, write for administration)

---

### Scenario 5: CMO Asks "Show me all critical patients across the hospital"
**Context**: CMO doing rounds and quality oversight

**Expected Behavior**:
- ✅ CMO can see: All critical patients in ICU, ER, Surgery, any department
- ✅ CMO can see: Full medical records, treatment plans, attending physicians
- ✅ CMO can see: Resource utilization, bed capacity, equipment status
- ✅ CMO can: Request patient transfers, reallocate resources
- ❌ CMO cannot: Directly hire/fire staff (must go through Board)
- ❌ CMO cannot: Approve financial payments (must go through Finance)

**Access Path**: CMO → All Clinical Agents (full access) + Resource Agents (read access)

---

---

## Custom Role Configuration

### Overview
Each hospital has unique organizational structures and may need custom roles beyond the standard six roles (Board, CMO, Dept Head, Doctor, Nurse, Admin). The Config Agent enables hospitals to define custom roles with granular access controls during system setup.

### Custom Role Creation Process

When a hospital administrator creates a custom role through the Config Agent, the system must collect:

#### 1. Basic Role Information
**Questions the Config Agent Should Ask**:
- **Role Name**: "What is the name of this custom role?" (e.g., "Physician Assistant", "Medical Technician", "Case Manager")
- **Role Slug**: Auto-generated from name (e.g., "physician_assistant", "medical_technician")
- **Role Description**: "Describe the primary responsibilities of this role" (for documentation and UI display)
- **Role Category**: "Is this a clinical, administrative, or support role?"

#### 2. Department Assignment
**Questions**:
- **Primary Department**: "Which department does this role primarily belong to?" (ICU, ER, Surgery, etc.)
- **Multi-Department Access**: "Can this role work across multiple departments?" (Yes/No)
- **If Yes**: "Which departments can they access?" (Select multiple)

#### 3. Access Level Configuration

The Config Agent should present a structured questionnaire for each department/resource type:

##### A. Clinical Data Access
**For each clinical department (ICU, ER, Surgery, etc.)**:
- "Can this role view patient medical records?" (None / Own Department / All Departments / Assigned Patients Only)
- "Can this role modify patient treatment plans?" (Yes / No / With Supervision)
- "Can this role order lab tests?" (Yes / No)
- "Can this role order radiology scans?" (Yes / No)
- "Can this role prescribe medications?" (Yes / No / Controlled Substances Only / Non-Controlled Only)
- "Can this role admit/discharge patients?" (Yes / No)

##### B. HR Department Access
**Questions**:
- "Can this role view staff information?" (None / Own Department / All Departments)
- "What staff information can they see?" (Select multiple):
  - [ ] Names and contact info
  - [ ] Schedules and shifts
  - [ ] Qualifications and certifications
  - [ ] Performance reviews
  - [ ] Salary information
- "Can this role request new hires?" (Yes / No)
- "Can this role approve hiring decisions?" (Yes / No)
- "Can this role modify staff schedules?" (None / Own Department / All Departments)

##### C. Finance Department Access
**Questions**:
- "Can this role view financial data?" (None / Own Department Budget / All Budgets / Full Financial Access)
- "What financial information can they see?" (Select multiple):
  - [ ] Department budgets
  - [ ] Patient billing information
  - [ ] Staff salaries
  - [ ] Vendor payments
  - [ ] Financial reports
- "Can this role approve budget requests?" (Yes / No)
- "Can this role authorize payments?" (Yes / No / Up to $X limit)

##### D. Pharmacy Access
**Questions**:
- "Can this role view medication orders?" (None / Own Patients / Own Department / All)
- "Can this role prescribe medications?" (Yes / No)
- "If Yes, can they prescribe controlled substances?" (Yes / No)
- "Can this role administer medications?" (Yes / No)
- "Can this role view pharmacy inventory?" (Yes / No)
- "Can this role manage pharmacy inventory?" (Yes / No)

##### E. Lab/Radiology Access
**Questions**:
- "Can this role order lab tests?" (Yes / No)
- "Can this role order radiology scans?" (Yes / No)
- "Can this role view test results?" (None / Own Patients / Own Department / All)
- "Can this role enter test results?" (Yes / No)
- "Can this role manage equipment?" (Yes / No)

##### F. Compliance Functions Access
**Questions**:
- "Can this role view audit logs?" (Yes / No)
- "Can this role view incident reports?" (None / Own Department / All)
- "Can this role create incident reports?" (Yes / No)
- "Can this role investigate compliance issues?" (Yes / No)

**Note**: Compliance is a function, not a department. These permissions control access to compliance data across all departments.

##### G. Admin Department Access
**Questions**:
- "Can this role manage system configuration?" (Yes / No)
- "Can this role create/modify user accounts?" (Yes / No)
- "Can this role view system reports?" (Yes / No)
- "Can this role manage equipment inventory?" (Yes / No)

#### 4. Special Permissions
**Questions**:
- "Can this role grant emergency access overrides?" (Yes / No)
- "Can this role access patient records outside their department in emergencies?" (Yes / No)
- "Can this role delegate tasks to other staff?" (Yes / No)
- "Can this role approve time-off requests?" (None / Own Department / All Departments)

#### 5. Data Sensitivity Level
**Questions**:
- "What is the maximum data sensitivity level this role can access?"
  - [ ] Level 1: Public
  - [ ] Level 2: Internal (Staff Only)
  - [ ] Level 3: Confidential (Role-Based)
  - [ ] Level 4: Highly Confidential (Restricted)
  - [ ] Level 5: Restricted (Explicit Authorization)

#### 6. Audit and Compliance
**Questions**:
- "Should all actions by this role be logged?" (Yes / No / Only Sensitive Actions)
- "Does this role require dual authorization for sensitive operations?" (Yes / No)
- "Should this role's access be reviewed periodically?" (Yes / No)
- "If Yes, review frequency?" (Monthly / Quarterly / Annually)

---

### Custom Role Configuration Example

**Example: Creating a "Physician Assistant" Role**

```
Config Agent Conversation:

Agent: "Let's create a new custom role. What is the name of this role?"
User: "Physician Assistant"

Agent: "Describe the primary responsibilities of this role."
User: "Assist physicians with patient care, perform examinations, order tests, and prescribe medications under physician supervision."

Agent: "Is this a clinical, administrative, or support role?"
User: "Clinical"

Agent: "Which department does this role primarily belong to?"
User: "ICU"

Agent: "Can this role work across multiple departments?"
User: "Yes"

Agent: "Which departments can they access?"
User: "ICU, ER, Surgery"

Agent: "Can this role view patient medical records?"
User: "Assigned Patients Only"

Agent: "Can this role modify patient treatment plans?"
User: "With Supervision"

Agent: "Can this role order lab tests?"
User: "Yes"

Agent: "Can this role prescribe medications?"
User: "Yes"

Agent: "Can they prescribe controlled substances?"
User: "No"

Agent: "Can this role view staff information?"
User: "Own Department"

Agent: "What staff information can they see? (Select multiple: Names, Schedules, Qualifications, Performance, Salary)"
User: "Names, Schedules, Qualifications"

Agent: "Can this role view financial data?"
User: "None"

Agent: "Should all actions by this role be logged?"
User: "Only Sensitive Actions"

Agent: "Summary of Physician Assistant role:
- Primary Department: ICU
- Multi-Department Access: ICU, ER, Surgery
- Patient Records: Assigned patients only
- Treatment Plans: Can modify with supervision
- Lab Tests: Can order
- Prescriptions: Can prescribe (non-controlled only)
- Staff Info: Can view names, schedules, qualifications in own department
- Financial Access: None
- Audit: Sensitive actions logged

Is this correct?"
User: "Yes"

Agent: "Physician Assistant role created successfully. This role will be available for assignment during staff onboarding."
```

---

### Custom Role Storage Schema

Custom roles should be stored in the database with the following structure:

```json
{
  "role_id": "uuid",
  "role_name": "Physician Assistant",
  "role_slug": "physician_assistant",
  "role_category": "clinical",
  "description": "Assist physicians with patient care...",
  "is_custom": true,
  "created_by": "board_user_id",
  "created_at": "2026-04-23T10:00:00Z",
  "access_rules": {
    "departments": {
      "primary": "icu",
      "multi_department": true,
      "accessible": ["icu", "er", "surgery"]
    },
    "clinical_data": {
      "view_patient_records": "assigned_only",
      "modify_treatment_plans": "with_supervision",
      "order_lab_tests": true,
      "order_radiology": true,
      "prescribe_medications": true,
      "prescribe_controlled": false,
      "admit_discharge": false
    },
    "hr_access": {
      "view_staff": "own_department",
      "staff_info_visible": ["names", "schedules", "qualifications"],
      "request_hires": false,
      "approve_hires": false,
      "modify_schedules": false
    },
    "finance_access": {
      "view_financial": "none",
      "visible_data": [],
      "approve_budgets": false,
      "authorize_payments": false
    },
    "pharmacy_access": {
      "view_orders": "own_patients",
      "prescribe": true,
      "prescribe_controlled": false,
      "administer": false,
      "view_inventory": true,
      "manage_inventory": false
    },
    "lab_radiology_access": {
      "order_lab": true,
      "order_radiology": true,
      "view_results": "own_patients",
      "enter_results": false,
      "manage_equipment": false
    },
    "compliance_access": {
      "view_audit_logs": false,
      "view_incidents": "none",
      "create_incidents": true,
      "investigate": false
    },
    "admin_access": {
      "system_config": false,
      "user_management": false,
      "view_reports": true,
      "equipment_inventory": false
    },
    "special_permissions": {
      "emergency_override": false,
      "cross_dept_emergency": true,
      "delegate_tasks": true,
      "approve_timeoff": "none"
    },
    "data_sensitivity_max": 3,
    "audit_requirements": {
      "log_all_actions": false,
      "log_sensitive_only": true,
      "require_dual_auth": false,
      "periodic_review": true,
      "review_frequency": "quarterly"
    }
  }
}
```

---

### Custom Role Validation Rules

When creating custom roles, the Config Agent must enforce these validation rules:

1. **Hierarchy Consistency**: Custom roles cannot have more access than Board or CMO
2. **Clinical Safety**: Roles that can prescribe must have appropriate clinical training flags
3. **Separation of Duties**: Roles cannot have both financial approval and payment authorization
4. **Audit Requirements**: Roles with high-sensitivity access must have audit logging enabled
5. **Department Boundaries**: Non-clinical roles cannot access patient medical records
6. **Compliance**: All roles must comply with HIPAA minimum necessary standard

**Validation Examples**:
- ❌ **Invalid**: Administrative role with patient record access
- ❌ **Invalid**: Custom role with salary view but no HR department access
- ❌ **Invalid**: Role that can prescribe controlled substances without DEA flag
- ✅ **Valid**: Clinical role with limited prescribing and supervised treatment plans
- ✅ **Valid**: Support role with read-only access to schedules and equipment

---

### Custom Role Assignment During Onboarding

When the HR Agent onboards a new staff member, if custom roles exist:

**Modified HR Agent Flow**:
```
Agent: "What role should they have?"
Agent: "Standard roles: board, cmo, dept_head, doctor, nurse, admin"
Agent: "Custom roles: physician_assistant, medical_technician, case_manager"
User: "physician_assistant"

Agent: "Role set to 'physician_assistant'. This role has access to ICU, ER, and Surgery departments with supervised prescribing privileges."
```

The HR Agent should display a summary of the custom role's access rights before confirmation.

---

### Custom Role Management

**Board and CMO can**:
- Create new custom roles
- Modify existing custom roles
- Deactivate custom roles (existing users keep role until reassigned)
- View all custom roles and their access rules
- Audit custom role usage and access patterns

**Custom Role Lifecycle**:
1. **Creation**: Config Agent guides through access rule definition
2. **Activation**: Role becomes available for assignment
3. **Assignment**: HR Agent assigns role to staff during onboarding
4. **Review**: Periodic access reviews ensure role is still appropriate
5. **Modification**: Access rules can be updated (affects all users with that role)
6. **Deactivation**: Role is disabled, users must be reassigned to different role

---

### Config Agent Implementation Notes

**When Config Agent is invoked for custom role creation**:

1. **Validate Requester**: Only Board or CMO can create custom roles
2. **Guided Questionnaire**: Present questions in logical order (basic info → department → access rules)
3. **Smart Defaults**: Suggest defaults based on role category (clinical vs administrative)
4. **Validation**: Check for conflicts and compliance issues in real-time
5. **Preview**: Show complete access summary before final confirmation
6. **Audit**: Log all custom role creation/modification with justification
7. **Documentation**: Auto-generate role description for staff handbook

**Example Config Agent Prompt**:
```
You are configuring a custom role for this hospital. I'll ask you a series of questions to define the access rules. You can type 'help' at any time for guidance, or 'back' to change a previous answer.

Let's start with the basics...
```

---

## Conclusion

This access control model balances:
- **Clinical Autonomy**: Doctors and nurses have the access they need for patient care
- **Administrative Oversight**: Board and management can govern without interfering in clinical decisions
- **Privacy Protection**: Patient data is restricted to care team only
- **Operational Efficiency**: Cross-department coordination is enabled while maintaining boundaries
- **Compliance**: HIPAA, audit trails, and regulatory requirements are enforced
- **Flexibility**: Hospitals can define custom roles that match their unique organizational structure

The system should feel natural to hospital staff - they can access what they need for their job, but are appropriately restricted from sensitive data outside their domain. Custom roles enable hospitals to adapt the system to their specific needs while maintaining security and compliance.
