# RBAC System User Guide

**Clinical Workflow System - Role-Based Access Control**  
**Version**: 1.0  
**Last Updated**: April 23, 2026

---

## Table of Contents

1. [Introduction](#introduction)
2. [Standard Roles](#standard-roles)
3. [Custom Roles](#custom-roles)
4. [Emergency Overrides](#emergency-overrides)
5. [Access Denied Scenarios](#access-denied-scenarios)
6. [Best Practices](#best-practices)
7. [FAQ](#faq)

---

## Introduction

The Clinical Workflow System uses Role-Based Access Control (RBAC) to ensure that users can only access information and perform actions appropriate to their role. This guide explains how the system works and what you can do with your assigned role.

### Key Concepts

- **Role**: Your job function (e.g., Doctor, Nurse, Board Member)
- **Department**: Your primary work area (e.g., ICU, ER, Pharmacy)
- **Access Level**: What you can do (Read, Write, Admin)
- **Emergency Override**: Temporary elevated access during emergencies

---

## Standard Roles

### Hospital Board

**Access Level**: Full System Access

**What you can do**:
- View all departments and data
- Create and manage staff accounts
- Create custom roles
- View financial data and approve budgets
- Grant emergency overrides
- Access all audit logs

**What you cannot do**:
- Prescribe medications (clinical function)
- Directly modify patient records (clinical function)

**Example queries**:
- "Show me the hospital budget"
- "Create a new doctor account"
- "Create a physician assistant role"
- "List all staff members"

---

### Chief Medical Officer (CMO)

**Access Level**: Full Clinical Access

**What you can do**:
- Access all clinical departments (ICU, ER, Surgery, Pharmacy, etc.)
- View all patient records
- Prescribe medications (including controlled substances)
- View staff information (no salary data)
- View budgets (read-only)
- Grant emergency overrides

**What you cannot do**:
- Approve budgets or payments
- Hire or fire staff
- Modify salary information

**Example queries**:
- "Show me ICU bed availability"
- "Check drug interactions for patient 12345"
- "List all doctors in the ER"
- "Grant emergency access to Dr. Smith for ICU"

---

### Department Head

**Access Level**: Own Department + Limited Cross-Department

**What you can do**:
- Full access to your own department
- View limited data from other clinical departments
- View staff schedules in your department
- View your department's budget
- Grant emergency overrides

**What you cannot do**:
- Access patient records in other departments
- Approve budgets
- Hire or fire staff
- View salary information

**Example queries**:
- "Show me ICU bed status"
- "List staff in my department"
- "What's my department budget?"
- "Check ER bed availability for transfer"

---

### Doctor

**Access Level**: Own Department + Clinical Cross-Department

**What you can do**:
- Full access to your own department's patients
- Prescribe medications
- View bed availability in other departments
- View staff names and schedules (no contact info)
- Order lab tests and radiology
- Request consultations from other departments

**What you cannot do**:
- Access patient records in other departments (unless assigned)
- View financial data
- View salary information
- Hire or fire staff
- Grant emergency overrides

**Example queries**:
- "Show me my patients in ICU"
- "Prescribe medication for patient 12345"
- "Check ER bed availability"
- "Order chest X-ray for patient 67890"
- "How many nurses are available today?"

---

### Nurse

**Access Level**: Own Department Only

**What you can do**:
- View patients in your department
- Mark medications as administered
- View bed availability for transfers
- View staff schedules in your department
- Document patient care

**What you cannot do**:
- Prescribe medications
- Access patient records in other departments
- View financial data
- View salary information
- Grant emergency overrides

**Example queries**:
- "Show me my assigned patients"
- "Mark medication administered for patient 12345"
- "Check bed availability in ICU"
- "Who's on shift today?"

---

### Admin

**Access Level**: Administrative Functions Only

**What you can do**:
- View schedules across all departments
- View reports and metrics
- Enter financial data
- View bed capacity and equipment inventory
- Update staff schedules

**What you cannot do**:
- Access patient medical records
- Prescribe medications
- Approve budgets or payments
- Hire or fire staff
- View salary information

**Example queries**:
- "Show me today's staff schedule"
- "What's the bed occupancy rate?"
- "Enter billing data for patient 12345"
- "Show me equipment inventory"

---

## Custom Roles

Custom roles allow the Hospital Board to create specialized positions with tailored access permissions.

### Creating a Custom Role

**Who can create**: Hospital Board only

**Steps**:
1. Login as Board user
2. Send message: "create a custom role"
3. Follow the wizard prompts:
   - **Name**: Role name (e.g., "Physician Assistant")
   - **Category**: clinical, administrative, or support
   - **Description**: Primary responsibilities
   - **Primary Department**: Main work area
   - **Multi-Department**: Can work across departments?
   - **Patient Records**: Access level (none, own_department, all_departments, assigned_only)
   - **Staff Info**: Access level (none, own_department, all_departments)
   - **Financial**: Access level (none, own_department_budget, all_budgets, full_access)
4. Review and confirm

**Example**:
```
User: "create a physician assistant role"

System: "Let's create a new custom role. What is the name of this role?"

User: "Physician Assistant"

System: "Is this a clinical, administrative, or support role?"

User: "clinical"

[... continue through wizard ...]
```

### Assigning a Custom Role

**Who can assign**: Hospital Board or CMO

**Steps**:
1. Create staff member as usual
2. When asked for role, enter the custom role slug
3. System will show custom role access summary
4. Confirm creation

**Example**:
```
User: "create doctor with physician_assistant role"

System: "What is the full name of the new staff member?"

User: "John Smith"

System: "What role should they have?"

User: "physician_assistant"

System: "Custom role 'Physician Assistant' selected.
Primary department: icu
Category: clinical

Which departments should they have ACCESS to?"

[... continue through onboarding ...]
```

---

## Emergency Overrides

Emergency overrides provide temporary elevated access during critical situations.

### When to Use

- **Code Blue**: Need immediate access to patient in another department
- **Mass Casualty**: Need cross-department coordination
- **Equipment Failure**: Need access to backup systems
- **Staff Shortage**: Need to cover another department temporarily

### Requesting an Override

**Who can grant**: CMO or Department Heads

**Via API** (for frontend integration):
```http
POST /api/emergency-overrides
{
  "granted_to_user_id": "user-uuid",
  "department": "icu",
  "justification": "Code blue in ICU, need ER doctor assistance immediately",
  "duration_hours": 2
}
```

**Via Chat** (future feature):
```
User: "grant emergency access to Dr. Smith for ICU"
System: "Please provide justification:"
User: "Code blue in ICU, need immediate assistance"
System: "Duration in hours (1-48)?"
User: "2"
System: "Emergency override granted. Expires in 2 hours."
```

### Override Rules

- **Duration**: 1-48 hours (default 24)
- **Justification**: Required (minimum 10 characters)
- **Automatic Expiration**: Yes
- **Post-Incident Review**: Required
- **Audit Trail**: All overrides logged

### Revoking an Override

**Who can revoke**: CMO or Department Heads

```http
DELETE /api/emergency-overrides/{override-id}
{
  "reason": "Emergency resolved, patient stabilized"
}
```

### Post-Incident Review

All emergency overrides require review after expiration or revocation.

**Who can review**: Board, CMO, or Department Heads

```http
POST /api/emergency-overrides/{override-id}/review
{
  "review_notes": "Override was appropriate. Patient required immediate intervention from ER specialist. Outcome: patient stabilized and transferred to ICU."
}
```

---

## Access Denied Scenarios

### Common Access Denied Messages

#### "Access denied: nurse role cannot access finance department"

**Why**: Nurses don't have permission to view financial data  
**Solution**: Contact your Department Head or CMO if you need this information

#### "Access denied: doctor role cannot modify HR data"

**Why**: Only Board and CMO can modify HR records  
**Solution**: Contact HR department or Board for staff changes

#### "Access denied: insufficient permissions to prescribe controlled substances"

**Why**: Your role doesn't have DEA authorization  
**Solution**: Contact CMO to update your permissions if you have DEA certification

### What to Do When Access is Denied

1. **Check if you need this access**: Is this information necessary for your job?
2. **Contact your supervisor**: Department Head or CMO can grant emergency override
3. **Request role update**: If you regularly need this access, request a role change
4. **Use proper channels**: Don't try to bypass access controls

---

## Best Practices

### For All Users

1. **Use your own account**: Never share login credentials
2. **Log out when done**: Especially on shared workstations
3. **Report suspicious activity**: If you see unusual access patterns
4. **Request only what you need**: Follow principle of least privilege

### For Department Heads

1. **Grant overrides sparingly**: Only for genuine emergencies
2. **Document justifications**: Be specific about why override is needed
3. **Complete reviews promptly**: Review overrides within 24 hours
4. **Monitor your team**: Check audit logs for unusual access patterns

### For Board Members

1. **Create custom roles carefully**: Ensure access rules are appropriate
2. **Review audit logs regularly**: Check for access violations
3. **Update roles as needed**: Adjust permissions based on job changes
4. **Train staff on RBAC**: Ensure everyone understands access rules

---

## FAQ

### Q: Can I access patient records in other departments?

**A**: Depends on your role:
- **CMO**: Yes, all departments
- **Doctor**: Only if patient is assigned to you or you have emergency override
- **Nurse**: No, only your own department
- **Admin**: No, admins cannot access medical records

### Q: How long do emergency overrides last?

**A**: 1-48 hours (default 24). They expire automatically and cannot be extended. A new override must be granted if needed.

### Q: Can I see who accessed my patient's records?

**A**: Yes, all access is logged. Contact your Department Head or Compliance to review audit logs.

### Q: What happens if I try to access something I don't have permission for?

**A**: You'll receive an "Access Denied" message with the reason. The attempt is logged in the audit trail.

### Q: Can custom roles be modified after creation?

**A**: Yes, Board members can update custom role permissions. Changes apply to all users with that role.

### Q: How do I know what my access level is?

**A**: Send message: "what can I access?" or check your user profile in the system.

### Q: Can I request a role change?

**A**: Yes, contact your Department Head or HR. Role changes require Board approval.

### Q: What if I need access during an emergency but can't reach CMO?

**A**: Any Department Head can grant emergency overrides. In extreme cases, contact the Hospital Board.

---

## Support

### Technical Issues

- **Email**: support@hospital.com
- **Phone**: (555) 123-4567
- **Hours**: 24/7

### Access Requests

- **Contact**: HR Department or Hospital Board
- **Email**: hr@hospital.com
- **Response Time**: 1-2 business days

### Emergency Override Requests

- **Contact**: CMO or Department Head
- **Available**: 24/7
- **Response Time**: Immediate for genuine emergencies

---

## Appendix: Access Matrix

| Role | Own Dept | Other Clinical | HR | Finance | Pharmacy | Emergency Override |
|------|----------|----------------|----|---------|-----------|--------------------|
| Board | ✅ Full | ✅ Full | ✅ Full | ✅ Full | ✅ View | ✅ Grant |
| CMO | ✅ Full | ✅ Full | ✅ View | ✅ View | ✅ Full | ✅ Grant |
| Dept Head | ✅ Full | ✅ Limited | ✅ View | ✅ Own Budget | ✅ View | ✅ Grant |
| Doctor | ✅ Full | ✅ Limited | ✅ View | ❌ None | ✅ Prescribe | ❌ None |
| Nurse | ✅ Full | ❌ None | ✅ View | ❌ None | ✅ Administer | ❌ None |
| Admin | ✅ View | ✅ View | ✅ View | ✅ Data Entry | ✅ View | ❌ None |

**Legend**:
- ✅ Full: Complete access (read + write + admin)
- ✅ View: Read-only access
- ✅ Limited: Restricted access (e.g., bed availability only)
- ❌ None: No access

---

**End of User Guide**
