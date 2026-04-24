# Custom Roles Creation Guide

**Clinical Workflow System - Custom Role Configuration**  
**Version**: 1.0  
**Last Updated**: April 24, 2026

---

## Table of Contents

1. [Overview](#overview)
2. [Who Can Create Custom Roles](#who-can-create-custom-roles)
3. [Creating a Custom Role](#creating-a-custom-role)
4. [Access Rules Configuration](#access-rules-configuration)
5. [Assigning Custom Roles to Staff](#assigning-custom-roles-to-staff)
6. [Examples](#examples)
7. [Best Practices](#best-practices)
8. [Troubleshooting](#troubleshooting)

---

## Overview

Custom roles allow your hospital to create specialized positions with tailored access permissions beyond the six standard roles (Board, CMO, Department Head, Doctor, Nurse, Admin).

### When to Create a Custom Role

Create a custom role when:
- You have a unique position not covered by standard roles (e.g., Physician Assistant, Medical Technician, Case Manager)
- The position needs a specific combination of permissions
- You want to restrict access more than standard roles allow
- You need multi-department access with specific limitations

### Standard vs Custom Roles

**Standard Roles** (Built-in):
- Board
- Chief Medical Officer (CMO)
- Department Head
- Doctor
- Nurse
- Administrator

**Custom Roles** (You Define):
- Physician Assistant
- Medical Technician
- Case Manager
- Nurse Practitioner
- Clinical Coordinator
- Any other specialized position

---

## Who Can Create Custom Roles

**Only Hospital Board members** can create custom roles.

**Why**: Custom roles define access permissions across the entire hospital system. This is a governance function that requires Board-level authority.

**To check if you can create custom roles**:
1. Login to the system
2. Your role should show as "Board Member" in the top right
3. If you're not a Board member, contact your hospital administrator

---

## Creating a Custom Role

### Method 1: Using the Chat Interface (Recommended)

1. **Login as Board member**
2. **Send message**: `"create a custom role"` or `"create a physician assistant role"`
3. **Follow the wizard prompts** - The Config Agent will guide you through each step

### Method 2: Using the API (Advanced)

```bash
POST /api/config/custom-roles
Authorization: Bearer <your_jwt_token>
Content-Type: application/json

{
  "role_name": "Physician Assistant",
  "role_category": "clinical",
  "description": "Assist physicians with patient care, perform examinations, order tests",
  "access_rules": {
    // ... see Access Rules Configuration section ...
  }
}
```

---

## Access Rules Configuration

When creating a custom role, you'll configure access across 8 major areas:

### 1. Department Assignment

**Questions the system will ask**:

**Q: "Which department does this role primarily belong to?"**
- Options: ICU, ER, Surgery, Pharmacy, Radiology, Lab, HR, Finance, Admin
- Example: `"ICU"`

**Q: "Can this role work across multiple departments?"**
- Options: Yes / No
- Example: `"Yes"`

**Q: "Which departments can they access?"** (if multi-department = Yes)
- Select multiple: ICU, ER, Surgery, Pharmacy, etc.
- Example: `"ICU, ER, Surgery"`

**Configuration in JSON**:
```json
{
  "departments": {
    "primary": "icu",
    "multi_department": true,
    "accessible": ["icu", "er", "surgery"]
  }
}
```

---

### 2. Clinical Data Access

**Questions**:

**Q: "Can this role view patient medical records?"**
- Options:
  - `None` - Cannot view any patient records
  - `Own Department` - Can view patients in their primary department
  - `All Departments` - Can view patients across all departments
  - `Assigned Patients Only` - Can only view patients specifically assigned to them
- Example: `"Assigned Patients Only"`

**Q: "Can this role modify patient treatment plans?"**
- Options: Yes / No / With Supervision
- Example: `"With Supervision"`

**Q: "Can this role order lab tests?"**
- Options: Yes / No
- Example: `"Yes"`

**Q: "Can this role order radiology scans?"**
- Options: Yes / No
- Example: `"Yes"`

**Q: "Can this role prescribe medications?"**
- Options: Yes / No
- Example: `"Yes"`

**Q: "Can they prescribe controlled substances?"** (if prescribe = Yes)
- Options: Yes / No
- Example: `"No"` (requires DEA authorization)

**Q: "Can this role admit/discharge patients?"**
- Options: Yes / No
- Example: `"No"`

**Configuration in JSON**:
```json
{
  "clinical_data": {
    "view_patient_records": "assigned_only",
    "modify_treatment_plans": "with_supervision",
    "order_lab_tests": true,
    "order_radiology": true,
    "prescribe_medications": true,
    "prescribe_controlled": false,
    "admit_discharge": false
  }
}
```

---

### 3. HR Department Access

**Questions**:

**Q: "Can this role view staff information?"**
- Options: None / Own Department / All Departments
- Example: `"Own Department"`

**Q: "What staff information can they see?"** (if view_staff != None)
- Select multiple:
  - [ ] Names and contact info
  - [ ] Schedules and shifts
  - [ ] Qualifications and certifications
  - [ ] Performance reviews
  - [ ] Salary information
- Example: `"Names, Schedules, Qualifications"`

**Q: "Can this role request new hires?"**
- Options: Yes / No
- Example: `"No"`

**Q: "Can this role approve hiring decisions?"**
- Options: Yes / No
- Example: `"No"`

**Q: "Can this role modify staff schedules?"**
- Options: None / Own Department / All Departments
- Example: `"None"`

**Configuration in JSON**:
```json
{
  "hr_access": {
    "view_staff": "own_department",
    "staff_info_visible": ["names", "schedules", "qualifications"],
    "request_hires": false,
    "approve_hires": false,
    "modify_schedules": "none"
  }
}
```

---

### 4. Finance Department Access

**Questions**:

**Q: "Can this role view financial data?"**
- Options:
  - `None` - No financial access
  - `Own Department Budget` - Can view their department's budget only
  - `All Budgets` - Can view all department budgets
  - `Full Financial Access` - Can view all financial data including payments
- Example: `"None"`

**Q: "What financial information can they see?"** (if view_financial != None)
- Select multiple:
  - [ ] Department budgets
  - [ ] Patient billing information
  - [ ] Staff salaries
  - [ ] Vendor payments
  - [ ] Financial reports
- Example: `"Department budgets"`

**Q: "Can this role approve budget requests?"**
- Options: Yes / No
- Example: `"No"`

**Q: "Can this role authorize payments?"**
- Options: Yes / No / Up to $X limit
- Example: `"No"`

**Configuration in JSON**:
```json
{
  "finance_access": {
    "view_financial": "none",
    "visible_data": [],
    "approve_budgets": false,
    "authorize_payments": false,
    "payment_limit": null
  }
}
```

---

### 5. Pharmacy Access

**Questions**:

**Q: "Can this role view medication orders?"**
- Options: None / Own Patients / Own Department / All
- Example: `"Own Patients"`

**Q: "Can this role prescribe medications?"**
- Options: Yes / No
- Example: `"Yes"`

**Q: "Can they prescribe controlled substances?"** (if prescribe = Yes)
- Options: Yes / No
- Example: `"No"`

**Q: "Can this role administer medications?"**
- Options: Yes / No
- Example: `"No"` (typically nurses only)

**Q: "Can this role view pharmacy inventory?"**
- Options: Yes / No
- Example: `"Yes"`

**Q: "Can this role manage pharmacy inventory?"**
- Options: Yes / No
- Example: `"No"`

**Configuration in JSON**:
```json
{
  "pharmacy_access": {
    "view_orders": "own_patients",
    "prescribe": true,
    "prescribe_controlled": false,
    "administer": false,
    "view_inventory": true,
    "manage_inventory": false
  }
}
```

---

### 6. Lab/Radiology Access

**Questions**:

**Q: "Can this role order lab tests?"**
- Options: Yes / No
- Example: `"Yes"`

**Q: "Can this role order radiology scans?"**
- Options: Yes / No
- Example: `"Yes"`

**Q: "Can this role view test results?"**
- Options: None / Own Patients / Own Department / All
- Example: `"Own Patients"`

**Q: "Can this role enter test results?"**
- Options: Yes / No
- Example: `"No"` (typically lab staff only)

**Q: "Can this role manage equipment?"**
- Options: Yes / No
- Example: `"No"`

**Configuration in JSON**:
```json
{
  "lab_radiology_access": {
    "order_lab": true,
    "order_radiology": true,
    "view_results": "own_patients",
    "enter_results": false,
    "manage_equipment": false
  }
}
```

---

### 7. Compliance Functions Access

**Questions**:

**Q: "Can this role view audit logs?"**
- Options: Yes / No
- Example: `"No"` (typically Board/Compliance only)

**Q: "Can this role view incident reports?"**
- Options: None / Own Department / All
- Example: `"None"`

**Q: "Can this role create incident reports?"**
- Options: Yes / No
- Example: `"Yes"` (all clinical staff should be able to report incidents)

**Q: "Can this role investigate compliance issues?"**
- Options: Yes / No
- Example: `"No"`

**Configuration in JSON**:
```json
{
  "compliance_access": {
    "view_audit_logs": false,
    "view_incidents": "none",
    "create_incidents": true,
    "investigate": false
  }
}
```

---

### 8. Admin Department Access

**Questions**:

**Q: "Can this role manage system configuration?"**
- Options: Yes / No
- Example: `"No"`

**Q: "Can this role create/modify user accounts?"**
- Options: Yes / No
- Example: `"No"`

**Q: "Can this role view system reports?"**
- Options: Yes / No
- Example: `"Yes"`

**Q: "Can this role manage equipment inventory?"**
- Options: Yes / No
- Example: `"No"`

**Configuration in JSON**:
```json
{
  "admin_access": {
    "system_config": false,
    "user_management": false,
    "view_reports": true,
    "equipment_inventory": false
  }
}
```

---

### 9. Special Permissions

**Questions**:

**Q: "Can this role grant emergency access overrides?"**
- Options: Yes / No
- Example: `"No"` (typically CMO/Dept Heads only)

**Q: "Can this role access patient records outside their department in emergencies?"**
- Options: Yes / No
- Example: `"Yes"` (for clinical roles)

**Q: "Can this role delegate tasks to other staff?"**
- Options: Yes / No
- Example: `"Yes"`

**Q: "Can this role approve time-off requests?"**
- Options: None / Own Department / All Departments
- Example: `"None"`

**Configuration in JSON**:
```json
{
  "special_permissions": {
    "emergency_override": false,
    "cross_dept_emergency": true,
    "delegate_tasks": true,
    "approve_timeoff": "none"
  }
}
```

---

### 10. Data Sensitivity & Audit Requirements

**Questions**:

**Q: "What is the maximum data sensitivity level this role can access?"**
- Options:
  - Level 1: Public
  - Level 2: Internal (Staff Only)
  - Level 3: Confidential (Role-Based)
  - Level 4: Highly Confidential (Restricted)
  - Level 5: Restricted (Explicit Authorization)
- Example: `"Level 3: Confidential"`

**Q: "Should all actions by this role be logged?"**
- Options: Yes / No / Only Sensitive Actions
- Example: `"Only Sensitive Actions"`

**Q: "Does this role require dual authorization for sensitive operations?"**
- Options: Yes / No
- Example: `"No"`

**Q: "Should this role's access be reviewed periodically?"**
- Options: Yes / No
- Example: `"Yes"`

**Q: "Review frequency?"** (if periodic review = Yes)
- Options: Monthly / Quarterly / Annually
- Example: `"Quarterly"`

**Configuration in JSON**:
```json
{
  "data_sensitivity_max": 3,
  "audit_requirements": {
    "log_all_actions": false,
    "log_sensitive_only": true,
    "require_dual_auth": false,
    "periodic_review": true,
    "review_frequency": "quarterly"
  }
}
```

---

## Complete Access Rules JSON Example

Here's a complete example for a **Physician Assistant** role:

```json
{
  "role_name": "Physician Assistant",
  "role_slug": "physician_assistant",
  "role_category": "clinical",
  "description": "Assist physicians with patient care, perform examinations, order tests, and prescribe medications under physician supervision",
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
      "modify_schedules": "none"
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

## Assigning Custom Roles to Staff

Once you've created a custom role, you can assign it to staff members during onboarding.

### Method 1: Using the Chat Interface

1. **Login as Board member or CMO**
2. **Send message**: `"create doctor John Smith"`
3. **When asked for role**, enter the custom role slug: `"physician_assistant"`
4. **System will show custom role summary** and ask for confirmation
5. **Complete the onboarding** as usual

### Example Conversation:

```
User: "create doctor John Smith"

System: "What is the full name of the new staff member?"
User: "John Smith"

System: "What role should they have?"
User: "physician_assistant"

System: "Custom role 'Physician Assistant' selected.
Primary department: ICU
Category: clinical
Multi-department access: ICU, ER, Surgery

Which departments should they have ACCESS to?"
User: "ICU, ER"

System: "What is their email address?"
User: "john.smith@hospital.com"

[... continue through onboarding ...]

System: "Staff member created successfully!
Name: John Smith
Role: Physician Assistant (custom)
Department: ICU
Access: ICU, ER departments
Email: john.smith@hospital.com"
```

---

## Examples

### Example 1: Nurse Practitioner

**Role**: Nurse Practitioner  
**Category**: Clinical  
**Primary Department**: ER  
**Multi-Department**: Yes (ER, ICU)

**Key Permissions**:
- ✅ View and modify patient records (assigned patients)
- ✅ Order lab tests and radiology
- ✅ Prescribe medications (non-controlled only)
- ✅ Admit/discharge patients (with supervision)
- ❌ Cannot prescribe controlled substances
- ❌ Cannot approve budgets or hire staff

**Use Case**: Nurse Practitioners need more clinical authority than nurses but less than doctors. They can manage patient care independently for routine cases but need physician oversight for complex cases.

---

### Example 2: Medical Technician

**Role**: Medical Technician  
**Category**: Support  
**Primary Department**: Lab  
**Multi-Department**: No

**Key Permissions**:
- ✅ View test orders for lab department
- ✅ Enter test results
- ✅ Manage lab equipment
- ✅ View inventory
- ❌ Cannot view patient medical records
- ❌ Cannot order tests
- ❌ Cannot access other departments

**Use Case**: Medical Technicians process lab tests and manage equipment but don't need access to full patient records or other departments.

---

### Example 3: Case Manager

**Role**: Case Manager  
**Category**: Administrative  
**Primary Department**: Admin  
**Multi-Department**: Yes (All clinical departments)

**Key Permissions**:
- ✅ View patient records (all departments, read-only)
- ✅ View staff schedules
- ✅ View bed availability
- ✅ Coordinate patient transfers
- ❌ Cannot modify treatment plans
- ❌ Cannot prescribe medications
- ❌ Cannot view financial data

**Use Case**: Case Managers coordinate patient care across departments, arrange transfers, and ensure continuity of care. They need visibility across departments but no clinical authority.

---

### Example 4: Clinical Coordinator

**Role**: Clinical Coordinator  
**Category**: Administrative  
**Primary Department**: ICU  
**Multi-Department**: No

**Key Permissions**:
- ✅ View staff schedules (own department)
- ✅ Modify staff schedules (own department)
- ✅ View equipment inventory
- ✅ Manage equipment inventory
- ✅ View bed capacity
- ❌ Cannot view patient medical records
- ❌ Cannot access other departments
- ❌ Cannot approve budgets

**Use Case**: Clinical Coordinators manage department operations, schedules, and resources but don't provide direct patient care.

---

## Best Practices

### 1. Start with Standard Roles

Before creating a custom role, check if a standard role fits:
- **Doctor**: For licensed physicians
- **Nurse**: For registered nurses
- **Admin**: For non-clinical administrative staff

Only create custom roles when standard roles don't fit.

### 2. Follow Principle of Least Privilege

Grant only the minimum permissions needed for the job:
- ❌ Don't give "All Departments" access if "Own Department" is sufficient
- ❌ Don't give "Full Financial Access" if "Own Department Budget" is enough
- ❌ Don't give "Prescribe Controlled" if not required by law

### 3. Use Descriptive Role Names

Good role names:
- ✅ "Physician Assistant"
- ✅ "Nurse Practitioner"
- ✅ "Medical Technician"
- ✅ "Case Manager"

Bad role names:
- ❌ "Special Role 1"
- ❌ "Custom Doctor"
- ❌ "PA"

### 4. Document Role Purpose

Always provide a clear description:
- What are the primary responsibilities?
- Why does this role need these specific permissions?
- What are the limitations?

### 5. Review Roles Periodically

- Review custom roles quarterly
- Check if permissions are still appropriate
- Update roles as job functions change
- Deactivate unused roles

### 6. Test Before Deploying

- Create a test user with the custom role
- Verify they can access what they need
- Verify they cannot access what they shouldn't
- Test edge cases (emergency access, cross-department)

### 7. Train Staff on Role Limitations

- Explain what the role can and cannot do
- Document common access denied scenarios
- Provide escalation path for exceptions
- Review role permissions during onboarding

---

## Troubleshooting

### Issue 1: "Only Board or CMO can create custom roles"

**Cause**: You're not logged in as a Board member

**Solution**:
1. Check your role in the top right corner
2. If you're not Board, contact your hospital administrator
3. Board members must create custom roles

---

### Issue 2: "Invalid access rules: Clinical role cannot have finance approval permissions"

**Cause**: You're trying to give a clinical role financial approval authority

**Solution**:
- Clinical roles (doctor, nurse, physician assistant) should not approve budgets
- Only Board and Finance roles should have financial approval
- Separate clinical and financial responsibilities

---

### Issue 3: "Custom role not appearing in staff creation"

**Cause**: Role may not be active or not saved correctly

**Solution**:
1. List all custom roles: `"show me all custom roles"`
2. Check if your role appears in the list
3. Check if `is_active` is true
4. If not found, recreate the role

---

### Issue 4: "Staff member with custom role denied access to expected resource"

**Cause**: Access rules may not be configured correctly

**Solution**:
1. Review the custom role's access rules
2. Check if the department is in the `accessible` list
3. Check if the specific permission is granted
4. Update the role if needed: `"update physician_assistant role"`

---

### Issue 5: "Cannot prescribe controlled substances"

**Cause**: Custom role doesn't have `prescribe_controlled: true`

**Solution**:
1. Only roles with DEA authorization should prescribe controlled substances
2. Update the role: `"update physician_assistant role"`
3. Set `prescribe_controlled: true` in pharmacy access
4. Ensure compliance with DEA regulations

---

## Support

### For Custom Role Creation Issues

- **Contact**: Hospital Board or IT Administrator
- **Email**: admin@hospital.com
- **Documentation**: This guide + RBAC User Guide

### For Access Denied Issues

- **Contact**: Your Department Head or CMO
- **Emergency**: Request emergency override
- **Non-Emergency**: Request role update

### For Technical Issues

- **Email**: support@hospital.com
- **Phone**: (555) 123-4567
- **Hours**: 24/7

---

## Appendix: Quick Reference

### Custom Role Creation Checklist

- [ ] Login as Board member
- [ ] Send message: "create a custom role"
- [ ] Provide role name and description
- [ ] Select role category (clinical/administrative/support)
- [ ] Configure department access
- [ ] Configure clinical data access
- [ ] Configure HR access
- [ ] Configure finance access
- [ ] Configure pharmacy access
- [ ] Configure lab/radiology access
- [ ] Configure compliance access
- [ ] Configure admin access
- [ ] Configure special permissions
- [ ] Set data sensitivity level
- [ ] Configure audit requirements
- [ ] Review and confirm
- [ ] Test with a test user
- [ ] Document role in hospital policies

### Access Rules Quick Reference

| Permission Type | Options | Example |
|----------------|---------|---------|
| View Patient Records | None / Own Dept / All / Assigned | Assigned |
| Prescribe Medications | Yes / No | Yes |
| Prescribe Controlled | Yes / No | No |
| View Staff Info | None / Own Dept / All | Own Dept |
| View Financial | None / Own Budget / All / Full | None |
| Multi-Department | Yes / No | Yes |
| Emergency Override | Yes / No | No |

---

**End of Custom Roles Guide**
