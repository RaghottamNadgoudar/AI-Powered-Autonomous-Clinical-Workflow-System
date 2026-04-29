# RBAC System Administrator Guide

**Clinical Workflow System - Role-Based Access Control**  
**Version**: 1.0  
**Last Updated**: April 23, 2026  
**Audience**: System Administrators, Hospital Board Members

---

## Table of Contents

1. [Overview](#overview)
2. [Custom Role Management](#custom-role-management)
3. [Emergency Override Management](#emergency-override-management)
4. [Audit Log Review](#audit-log-review)
5. [User Management](#user-management)
6. [Troubleshooting](#troubleshooting)
7. [Security Best Practices](#security-best-practices)
8. [Monitoring & Alerts](#monitoring--alerts)

---

## Overview

This guide provides detailed instructions for administrators managing the RBAC system. As an administrator, you are responsible for:

- Creating and managing custom roles
- Monitoring emergency overrides
- Reviewing audit logs for compliance
- Managing user accounts and permissions
- Troubleshooting access issues
- Ensuring system security

### Prerequisites

- Hospital Board account access
- Understanding of hospital departments and workflows
- Familiarity with HIPAA compliance requirements
- Basic understanding of access control concepts

---

## Custom Role Management

### Creating Custom Roles

Custom roles allow you to create specialized positions with tailored permissions beyond the 6 standard roles.

#### Step-by-Step Process

**1. Initiate Role Creation**

Login as Board user and send message:
```
"create a custom role"
```

**2. Provide Basic Information**

- **Role Name**: Descriptive name (e.g., "Physician Assistant", "Medical Technician")
- **Category**: clinical, administrative, or support
- **Description**: Primary responsibilities and duties

**3. Configure Department Access**

- **Primary Department**: Main work area
- **Multi-Department Access**: Can work across departments?
- **Accessible Departments**: List of departments they can access

**4. Configure Clinical Access**

- **Patient Records**: 
  - `none` - No access to patient records
  - `own_department` - Only patients in their department
  - `all_departments` - All patient records
  - `assigned_only` - Only assigned patients

**5. Configure HR Access**

- **Staff Information**:
  - `none` - No access to staff data
  - `own_department` - Staff in their department only
  - `all_departments` - All staff information

**6. Configure Finance Access**

- **Financial Data**:
  - `none` - No financial access
  - `own_department_budget` - Department budget only
  - `all_budgets` - All department budgets
  - `full_access` - Complete financial access

**7. Review and Confirm**

System will display complete access summary. Review carefully before confirming.

#### Example: Creating a Physician Assistant Role

```
User: "create a physician assistant role"

System: "What is the name of this role?"
User: "Physician Assistant"

System: "Is this a clinical, administrative, or support role?"
User: "clinical"

System: "Describe the primary responsibilities:"
User: "Assists physicians with patient care, performs examinations, orders tests"

System: "Which department does this role primarily belong to?"
User: "icu"

System: "Can this role work across multiple departments?"
User: "yes"

System: "Which departments can they access?"
User: "icu,er,surgery"

System: "Can this role view patient medical records?"
User: "assigned_only"

System: "Can this role view staff information?"
User: "own_department"

System: "Can this role view financial data?"
User: "none"

System: [Shows summary]
"Please confirm..."

User: "yes"

System: "✅ Custom role 'Physician Assistant' created successfully!
Role slug: physician_assistant"
```

### Custom Role Best Practices

#### Principle of Least Privilege

- Grant only the minimum access needed for the job
- Start restrictive, expand as needed
- Review and adjust based on actual usage

#### Role Naming Conventions

- Use clear, descriptive names
- Avoid abbreviations unless standard
- Include specialty if applicable (e.g., "Pediatric Nurse Practitioner")

#### Access Rule Guidelines

**Clinical Roles**:
- Should have `assigned_only` patient access unless CMO-level
- Should have `own_department` staff access
- Should have `none` or `own_department_budget` finance access

**Administrative Roles**:
- Should have `none` patient access
- Should have appropriate staff access for scheduling
- May have budget access based on responsibilities

**Support Roles**:
- Should have minimal access
- Focus on specific functional needs
- No patient record access unless absolutely necessary

### Modifying Custom Roles

Custom roles can be updated after creation. Changes apply to all users with that role.

**Via Database** (for advanced admins):
```sql
-- Update custom role access rules
UPDATE custom_roles
SET access_rules = jsonb_set(
  access_rules,
  '{clinical_data,view_patient_records}',
  '"all_departments"'
)
WHERE role_slug = 'physician_assistant';
```

**Via API** (future feature):
```http
PUT /api/config/custom-roles/{role-id}
{
  "access_rules": {
    "clinical_data": {
      "view_patient_records": "all_departments"
    }
  }
}
```

### Deactivating Custom Roles

To deactivate a custom role:

```sql
UPDATE custom_roles
SET is_active = false
WHERE role_slug = 'physician_assistant';
```

**Note**: Users with deactivated roles will lose access. Reassign users before deactivating.

---

## Emergency Override Management

### Monitoring Active Overrides

**View All Active Overrides**:
```http
GET /api/emergency-overrides
Authorization: Bearer <board-token>
```

**Filter by Department**:
```http
GET /api/emergency-overrides?department=icu
Authorization: Bearer <board-token>
```

### Override Review Process

All emergency overrides require post-incident review.

**1. List Pending Reviews**:
```http
GET /api/emergency-overrides/pending-review
Authorization: Bearer <board-token>
```

**2. Review Each Override**:

Evaluate:
- Was the override justified?
- Was it used appropriately?
- What was the outcome?
- Are there patterns indicating systemic issues?

**3. Complete Review**:
```http
POST /api/emergency-overrides/{override-id}/review
Authorization: Bearer <board-token>
Content-Type: application/json

{
  "review_notes": "Override was appropriate. Code blue situation required immediate cross-department assistance. Patient stabilized successfully. No policy violations observed."
}
```

### Override Patterns to Watch

**Red Flags**:
- Same user requesting frequent overrides
- Overrides for non-emergency situations
- Long-duration overrides (>24 hours)
- Overrides without clear justification
- Overrides never used (granted but no access logged)

**Action Items**:
- Investigate frequent override users
- Consider role adjustments if overrides are routine
- Provide additional training on proper override use
- Review and update access policies

### Revoking Overrides

If an override is no longer needed or was granted inappropriately:

```http
DELETE /api/emergency-overrides/{override-id}
Authorization: Bearer <board-token>
Content-Type: application/json

{
  "reason": "Emergency resolved, patient transferred to appropriate department"
}
```

---

## Audit Log Review

### Accessing Audit Logs

**Via Database**:
```sql
-- Recent access attempts
SELECT 
  timestamp,
  user_role,
  target_department,
  action,
  granted,
  denial_reason
FROM access_audit_logs
ORDER BY timestamp DESC
LIMIT 100;
```

**Via API** (if implemented):
```http
GET /api/audit/access-logs?limit=100
Authorization: Bearer <board-token>
```

### Compliance Queries

**Failed Access Attempts**:
```sql
SELECT 
  user_id,
  user_role,
  target_department,
  denial_reason,
  COUNT(*) as attempt_count
FROM access_audit_logs
WHERE granted = false
  AND timestamp > NOW() - INTERVAL '7 days'
GROUP BY user_id, user_role, target_department, denial_reason
ORDER BY attempt_count DESC;
```

**Emergency Override Usage**:
```sql
SELECT 
  granted_to_user_id,
  department,
  justification,
  granted_at,
  expires_at,
  reviewed_at
FROM emergency_access_overrides
WHERE granted_at > NOW() - INTERVAL '30 days'
ORDER BY granted_at DESC;
```

**High-Sensitivity Access**:
```sql
SELECT 
  user_id,
  user_role,
  target_department,
  resource_type,
  timestamp
FROM access_audit_logs
WHERE resource_type IN ('patient_record', 'financial_data', 'salary_data')
  AND granted = true
  AND timestamp > NOW() - INTERVAL '24 hours'
ORDER BY timestamp DESC;
```

### HIPAA Compliance Reports

**Monthly Access Report**:
```sql
-- Generate monthly access summary for HIPAA compliance
SELECT 
  DATE_TRUNC('day', timestamp) as date,
  user_role,
  target_department,
  COUNT(*) as access_count,
  SUM(CASE WHEN granted THEN 1 ELSE 0 END) as granted_count,
  SUM(CASE WHEN NOT granted THEN 1 ELSE 0 END) as denied_count
FROM access_audit_logs
WHERE timestamp >= DATE_TRUNC('month', CURRENT_DATE)
GROUP BY DATE_TRUNC('day', timestamp), user_role, target_department
ORDER BY date DESC, user_role;
```

---

## User Management

### Creating Users with Custom Roles

**1. Create Custom Role First** (if needed)

**2. Create User via HR Agent**:
```
User: "create doctor with physician_assistant role"

System: "What is the full name?"
User: "John Smith"

System: "What role should they have?"
User: "physician_assistant"

System: "Custom role 'Physician Assistant' selected.
Primary department: icu
Category: clinical

Which departments should they have ACCESS to?"
User: "icu,er,surgery"

[... continue through onboarding ...]
```

### Viewing User Permissions

**Check User's Role**:
```sql
SELECT 
  full_name,
  email,
  role,
  department,
  role_type,
  custom_role_id
FROM users
WHERE email = 'john.smith@hospital.com';
```

**Check Custom Role Rules**:
```sql
SELECT 
  role_name,
  role_category,
  access_rules
FROM custom_roles
WHERE id = '<custom-role-id>';
```

### Modifying User Roles

**Change User's Role**:
```sql
UPDATE users
SET 
  role = 'doctor',
  role_type = 'standard',
  custom_role_id = NULL
WHERE email = 'john.smith@hospital.com';
```

**Assign Custom Role**:
```sql
UPDATE users
SET 
  role = 'physician_assistant',
  role_type = 'custom',
  custom_role_id = '<custom-role-uuid>'
WHERE email = 'john.smith@hospital.com';
```

**Note**: User must log out and log back in for role changes to take effect.

---

## Troubleshooting

### Common Issues

#### Issue: User Cannot Access Department

**Symptoms**: "Access denied: [role] cannot access [department]"

**Diagnosis**:
1. Check user's role and department
2. Check if department access is allowed for that role
3. Check if emergency override is needed

**Solution**:
```sql
-- Check user's current role
SELECT role, department, role_type, custom_role_id
FROM users
WHERE email = 'user@hospital.com';

-- If custom role, check access rules
SELECT access_rules->'departments'->'accessible'
FROM custom_roles
WHERE id = '<custom-role-id>';

-- Grant emergency override if appropriate
-- (via API or HR Agent)
```

#### Issue: Custom Role Not Working

**Symptoms**: User with custom role has incorrect permissions

**Diagnosis**:
1. Verify custom role exists and is active
2. Check access_rules JSONB structure
3. Verify user has correct custom_role_id

**Solution**:
```sql
-- Verify custom role
SELECT * FROM custom_roles
WHERE role_slug = 'physician_assistant';

-- Verify user assignment
SELECT 
  u.email,
  u.role,
  u.custom_role_id,
  cr.role_name,
  cr.is_active
FROM users u
LEFT JOIN custom_roles cr ON u.custom_role_id = cr.id
WHERE u.email = 'user@hospital.com';

-- Fix if needed
UPDATE users
SET custom_role_id = '<correct-uuid>'
WHERE email = 'user@hospital.com';
```

#### Issue: Emergency Override Not Working

**Symptoms**: User still denied access despite active override

**Diagnosis**:
1. Check if override is active (not expired/revoked)
2. Check if override is for correct department
3. Check if user_id matches

**Solution**:
```sql
-- Check active overrides
SELECT *
FROM emergency_access_overrides
WHERE granted_to_user_id = '<user-uuid>'
  AND department = 'icu'
  AND revoked_at IS NULL
  AND expires_at > NOW();

-- If expired, grant new override
-- If wrong department, grant correct override
```

### Performance Issues

#### Slow Access Checks

**Symptoms**: API requests taking >100ms

**Diagnosis**:
1. Check database indexes
2. Check cache hit rate
3. Check query performance

**Solution**:
```sql
-- Verify indexes exist
SELECT indexname, indexdef
FROM pg_indexes
WHERE tablename IN ('custom_roles', 'emergency_access_overrides', 'access_audit_logs');

-- Check slow queries
SELECT query, mean_exec_time, calls
FROM pg_stat_statements
WHERE query LIKE '%custom_roles%'
ORDER BY mean_exec_time DESC;

-- Add missing indexes if needed
CREATE INDEX IF NOT EXISTS idx_custom_roles_slug ON custom_roles(role_slug);
CREATE INDEX IF NOT EXISTS idx_emergency_overrides_user_dept 
  ON emergency_access_overrides(granted_to_user_id, department);
```

---

## Security Best Practices

### Access Control

1. **Regular Audits**: Review access logs weekly
2. **Role Reviews**: Audit user roles quarterly
3. **Override Monitoring**: Review all emergency overrides within 24 hours
4. **Least Privilege**: Grant minimum necessary access
5. **Separation of Duties**: No single user should have complete system access

### Password Management

1. **Strong Passwords**: Enforce complexity requirements
2. **Regular Rotation**: Change passwords every 90 days
3. **No Sharing**: Each user must have unique credentials
4. **Immediate Revocation**: Disable accounts immediately upon termination

### Audit Trail

1. **Immutable Logs**: Never delete or modify audit logs
2. **7-Year Retention**: Keep logs for HIPAA compliance
3. **Regular Backups**: Backup audit logs daily
4. **Anomaly Detection**: Monitor for unusual access patterns

### Emergency Overrides

1. **Justification Required**: Always require detailed justification
2. **Time-Limited**: Use shortest duration necessary
3. **Post-Incident Review**: Review all overrides within 48 hours
4. **Pattern Analysis**: Look for abuse or systemic issues

---

## Monitoring & Alerts

### Key Metrics to Monitor

**Access Control**:
- Access check latency (target: p95 < 50ms)
- Cache hit rate (target: > 90%)
- Access denial rate by role
- Failed access attempts per user

**Emergency Overrides**:
- Active override count
- Overrides pending review
- Average override duration
- Overrides per user per month

**Audit Logs**:
- Log write throughput
- Log storage growth rate
- High-sensitivity access count
- Cross-department access patterns

### Recommended Alerts

**Critical Alerts** (immediate action):
- Multiple failed access attempts from same user (>10 in 1 hour)
- Emergency override granted for >24 hours
- Access to patient records outside normal hours
- Attempt to modify audit logs

**Warning Alerts** (review within 24 hours):
- User with >5 access denials in 1 day
- Emergency override pending review >48 hours
- Custom role with overly broad permissions
- Unusual cross-department access pattern

**Info Alerts** (review weekly):
- New custom role created
- User role changed
- Emergency override granted
- High volume of access checks from single user

### Setting Up Monitoring

**Database Queries for Metrics**:
```sql
-- Access check performance
SELECT 
  AVG(response_time_ms) as avg_latency,
  PERCENTILE_CONT(0.95) WITHIN GROUP (ORDER BY response_time_ms) as p95_latency
FROM access_check_metrics
WHERE timestamp > NOW() - INTERVAL '1 hour';

-- Failed access attempts
SELECT 
  user_id,
  COUNT(*) as failed_attempts
FROM access_audit_logs
WHERE granted = false
  AND timestamp > NOW() - INTERVAL '1 hour'
GROUP BY user_id
HAVING COUNT(*) > 10;

-- Pending override reviews
SELECT COUNT(*)
FROM emergency_access_overrides
WHERE requires_review = true
  AND reviewed_at IS NULL
  AND (expires_at < NOW() OR revoked_at IS NOT NULL);
```

---

## Appendix

### Database Schema Reference

**custom_roles**:
- `id` (UUID, PK)
- `role_name` (TEXT)
- `role_slug` (TEXT, UNIQUE)
- `role_category` (TEXT)
- `description` (TEXT)
- `is_active` (BOOLEAN)
- `access_rules` (JSONB)
- `created_by` (UUID)
- `created_at` (TIMESTAMP)

**emergency_access_overrides**:
- `id` (UUID, PK)
- `granted_to_user_id` (UUID)
- `granted_by_user_id` (UUID)
- `department` (TEXT)
- `justification` (TEXT)
- `granted_at` (TIMESTAMP)
- `expires_at` (TIMESTAMP)
- `revoked_at` (TIMESTAMP)
- `revoked_by_user_id` (UUID)
- `requires_review` (BOOLEAN)
- `reviewed_at` (TIMESTAMP)
- `reviewed_by_user_id` (UUID)
- `review_notes` (TEXT)

**access_audit_logs**:
- `id` (UUID, PK)
- `user_id` (UUID)
- `user_role` (TEXT)
- `target_department` (TEXT)
- `resource_type` (TEXT)
- `action` (TEXT)
- `granted` (BOOLEAN)
- `denial_reason` (TEXT)
- `access_level` (TEXT)
- `emergency_override` (BOOLEAN)
- `timestamp` (TIMESTAMP)

### API Endpoints Reference

**Emergency Overrides**:
- `POST /api/emergency-overrides` - Grant override
- `DELETE /api/emergency-overrides/{id}` - Revoke override
- `GET /api/emergency-overrides` - List active
- `GET /api/emergency-overrides/pending-review` - List pending reviews
- `POST /api/emergency-overrides/{id}/review` - Complete review
- `GET /api/emergency-overrides/history/{user_id}` - Get history

**Custom Roles** (future):
- `POST /api/config/custom-roles` - Create role
- `GET /api/config/custom-roles` - List roles
- `GET /api/config/custom-roles/{id}` - Get role
- `PUT /api/config/custom-roles/{id}` - Update role
- `DELETE /api/config/custom-roles/{id}` - Deactivate role

---

**End of Administrator Guide**
