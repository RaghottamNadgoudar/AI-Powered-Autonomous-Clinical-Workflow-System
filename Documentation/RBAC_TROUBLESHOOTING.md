# RBAC System Troubleshooting Guide

**Clinical Workflow System - Role-Based Access Control**  
**Version**: 1.0  
**Last Updated**: April 23, 2026

---

## Quick Reference

| Issue | Likely Cause | Quick Fix |
|-------|--------------|-----------|
| Access Denied | Insufficient permissions | Check user role and department |
| Custom Role Not Working | Role not assigned correctly | Verify custom_role_id in users table |
| Emergency Override Not Working | Override expired or revoked | Check override status in database |
| Slow Access Checks | Missing indexes or cache issues | Verify indexes, check cache hit rate |
| Audit Logs Not Writing | Database connection issue | Check Supabase connection |

---

## Access Denied Issues

### Issue: "Access denied: [role] cannot access [department]"

**Symptoms**:
- User receives access denied message
- Message indicates role cannot access specific department
- User believes they should have access

**Diagnosis Steps**:

1. **Check User's Current Role**:
```sql
SELECT 
  email,
  role,
  department,
  role_type,
  custom_role_id
FROM users
WHERE email = 'user@hospital.com';
```

2. **Check Standard Role Permissions**:
- Board: Full access to all departments
- CMO: Full clinical access
- Dept Head: Own department + limited cross-department
- Doctor: Own department + clinical cross-department
- Nurse: Own department only
- Admin: Read access to all departments

3. **Check Custom Role Permissions** (if role_type = 'custom'):
```sql
SELECT 
  role_name,
  access_rules->'departments'->'accessible' as accessible_departments,
  access_rules->'departments'->'multi_department' as multi_department
FROM custom_roles
WHERE id = '<custom-role-id>';
```

**Solutions**:

**Solution 1: Grant Emergency Override** (temporary):
```http
POST /api/emergency-overrides
{
  "granted_to_user_id": "<user-uuid>",
  "department": "target-department",
  "justification": "User needs temporary access for specific task",
  "duration_hours": 2
}
```

**Solution 2: Update User's Role** (permanent):
```sql
-- Assign different standard role
UPDATE users
SET role = 'cmo', role_type = 'standard', custom_role_id = NULL
WHERE email = 'user@hospital.com';

-- OR assign custom role with broader access
UPDATE users
SET role = 'physician_assistant', role_type = 'custom', custom_role_id = '<role-uuid>'
WHERE email = 'user@hospital.com';
```

**Solution 3: Update Custom Role Permissions**:
```sql
-- Add department to accessible list
UPDATE custom_roles
SET access_rules = jsonb_set(
  access_rules,
  '{departments,accessible}',
  access_rules->'departments'->'accessible' || '["new_department"]'::jsonb
)
WHERE id = '<custom-role-id>';
```

---

### Issue: "Access denied: insufficient permissions to [action]"

**Symptoms**:
- User can access department but cannot perform specific action
- Examples: prescribe medications, approve budgets, modify HR data

**Diagnosis Steps**:

1. **Identify Required Permission**:
- Prescribe: Requires Doctor or CMO role
- Approve Budgets: Requires Board role
- Modify HR: Requires Board role
- View Salaries: Requires Board role

2. **Check User's Resource-Specific Permissions**:
```sql
-- For custom roles
SELECT 
  role_name,
  access_rules->'clinical_data'->'prescribe_medications' as can_prescribe,
  access_rules->'finance_access'->'approve_budgets' as can_approve_budgets,
  access_rules->'hr_access'->'view_staff' as hr_access
FROM custom_roles
WHERE id = '<custom-role-id>';
```

**Solutions**:

**Solution 1: Update Custom Role Permissions**:
```sql
-- Grant prescribing permission
UPDATE custom_roles
SET access_rules = jsonb_set(
  access_rules,
  '{clinical_data,prescribe_medications}',
  'true'::jsonb
)
WHERE id = '<custom-role-id>';
```

**Solution 2: Assign Higher-Privilege Role**:
```sql
UPDATE users
SET role = 'cmo', role_type = 'standard', custom_role_id = NULL
WHERE email = 'user@hospital.com';
```

---

## Custom Role Issues

### Issue: Custom Role Not Applying to User

**Symptoms**:
- User assigned custom role but has standard role permissions
- Custom role access rules not being enforced

**Diagnosis Steps**:

1. **Verify User Has Custom Role Assigned**:
```sql
SELECT 
  u.email,
  u.role,
  u.role_type,
  u.custom_role_id,
  cr.role_name,
  cr.is_active
FROM users u
LEFT JOIN custom_roles cr ON u.custom_role_id = cr.id
WHERE u.email = 'user@hospital.com';
```

2. **Check JWT Token**:
```bash
# Decode JWT token to verify custom_role_id is included
echo "<jwt-token>" | cut -d'.' -f2 | base64 -d | jq
# Should show: "custom_role_id": "<uuid>", "role_type": "custom"
```

3. **Check Access Control Engine Cache**:
- Cache may have stale data
- Wait 5 minutes for cache to expire
- OR restart backend service to clear cache

**Solutions**:

**Solution 1: Fix User Assignment**:
```sql
UPDATE users
SET 
  role = '<custom-role-slug>',
  role_type = 'custom',
  custom_role_id = '<custom-role-uuid>'
WHERE email = 'user@hospital.com';
```

**Solution 2: User Must Re-Login**:
- JWT tokens are issued at login
- User must log out and log back in for role changes to take effect

**Solution 3: Verify Custom Role is Active**:
```sql
UPDATE custom_roles
SET is_active = true
WHERE id = '<custom-role-id>';
```

---

### Issue: Custom Role Has Wrong Permissions

**Symptoms**:
- Custom role grants too much or too little access
- Need to modify custom role permissions

**Diagnosis Steps**:

1. **Review Current Permissions**:
```sql
SELECT 
  role_name,
  role_slug,
  access_rules
FROM custom_roles
WHERE role_slug = 'physician_assistant';
```

2. **Identify Required Changes**:
- Compare current permissions with desired permissions
- Document specific changes needed

**Solutions**:

**Solution 1: Update Specific Permission**:
```sql
-- Update patient record access
UPDATE custom_roles
SET access_rules = jsonb_set(
  access_rules,
  '{clinical_data,view_patient_records}',
  '"all_departments"'::jsonb
)
WHERE role_slug = 'physician_assistant';

-- Update department access
UPDATE custom_roles
SET access_rules = jsonb_set(
  access_rules,
  '{departments,accessible}',
  '["icu", "er", "surgery"]'::jsonb
)
WHERE role_slug = 'physician_assistant';
```

**Solution 2: Recreate Custom Role**:
- Deactivate old role
- Create new role with correct permissions
- Reassign users to new role

---

## Emergency Override Issues

### Issue: Emergency Override Not Working

**Symptoms**:
- Override granted but user still denied access
- User reports override not active

**Diagnosis Steps**:

1. **Check Override Status**:
```sql
SELECT 
  id,
  granted_to_user_id,
  department,
  granted_at,
  expires_at,
  revoked_at,
  CASE 
    WHEN revoked_at IS NOT NULL THEN 'revoked'
    WHEN expires_at < NOW() THEN 'expired'
    ELSE 'active'
  END as status
FROM emergency_access_overrides
WHERE granted_to_user_id = '<user-uuid>'
ORDER BY granted_at DESC;
```

2. **Verify User ID Matches**:
```sql
SELECT id, email FROM users WHERE email = 'user@hospital.com';
-- Compare with granted_to_user_id in override
```

3. **Verify Department Matches**:
- Override must be for exact department user is trying to access
- Check spelling and case sensitivity

**Solutions**:

**Solution 1: Grant New Override** (if expired):
```http
POST /api/emergency-overrides
{
  "granted_to_user_id": "<user-uuid>",
  "department": "icu",
  "justification": "Continued emergency access needed",
  "duration_hours": 2
}
```

**Solution 2: Fix User ID Mismatch**:
```sql
-- Revoke incorrect override
UPDATE emergency_access_overrides
SET revoked_at = NOW(), revoked_by_user_id = '<admin-uuid>'
WHERE id = '<override-id>';

-- Grant new override with correct user ID
-- (use API endpoint)
```

**Solution 3: Check Access Control Engine**:
```python
# Verify check_emergency_override is being called
from app.core.access_control.engine import get_access_engine
engine = get_access_engine()
has_override = engine.check_emergency_override('<user-uuid>', 'icu')
print(f"Has override: {has_override}")
```

---

### Issue: Cannot Grant Emergency Override

**Symptoms**:
- API returns 403 Forbidden
- Error: "Only CMO or Department Heads can grant emergency overrides"

**Diagnosis Steps**:

1. **Check Granting User's Role**:
```sql
SELECT email, role FROM users WHERE email = 'granting-user@hospital.com';
```

2. **Verify JWT Token**:
```bash
# Decode token to check role
echo "<jwt-token>" | cut -d'.' -f2 | base64 -d | jq '.role'
# Should be: "cmo" or "dept_head"
```

**Solutions**:

**Solution 1: Use Authorized Account**:
- Log in as CMO or Department Head
- Grant override from authorized account

**Solution 2: Escalate to Board**:
- Board members can grant overrides
- Contact Hospital Board for emergency access

---

## Performance Issues

### Issue: Slow Access Checks (>100ms)

**Symptoms**:
- API requests taking longer than expected
- Users experiencing delays
- High database load

**Diagnosis Steps**:

1. **Check Access Check Latency**:
```sql
SELECT 
  AVG(response_time_ms) as avg_latency,
  PERCENTILE_CONT(0.95) WITHIN GROUP (ORDER BY response_time_ms) as p95_latency,
  PERCENTILE_CONT(0.99) WITHIN GROUP (ORDER BY response_time_ms) as p99_latency
FROM access_check_metrics
WHERE timestamp > NOW() - INTERVAL '1 hour';
```

2. **Check Database Query Performance**:
```sql
SELECT 
  query,
  mean_exec_time,
  calls,
  total_exec_time
FROM pg_stat_statements
WHERE query LIKE '%custom_roles%' OR query LIKE '%emergency_access_overrides%'
ORDER BY mean_exec_time DESC
LIMIT 10;
```

3. **Check Cache Hit Rate**:
```python
# Monitor cache effectiveness
from app.core.access_control.engine import get_access_engine
engine = get_access_engine()
# Cache should have >90% hit rate after warmup
```

**Solutions**:

**Solution 1: Add Missing Indexes**:
```sql
-- Verify all indexes exist
CREATE INDEX IF NOT EXISTS idx_custom_roles_slug ON custom_roles(role_slug);
CREATE INDEX IF NOT EXISTS idx_custom_roles_active ON custom_roles(is_active);
CREATE INDEX IF NOT EXISTS idx_emergency_overrides_user_dept 
  ON emergency_access_overrides(granted_to_user_id, department);
CREATE INDEX IF NOT EXISTS idx_emergency_overrides_expires 
  ON emergency_access_overrides(expires_at) WHERE revoked_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_audit_logs_user_time 
  ON access_audit_logs(user_id, timestamp);

-- Analyze tables
ANALYZE custom_roles;
ANALYZE emergency_access_overrides;
ANALYZE access_audit_logs;
```

**Solution 2: Increase Cache TTL**:
```python
# In backend/app/core/access_control/engine.py
# Increase cache_ttl from 300 to 600 seconds
self._cache_ttl = 600  # 10 minutes
```

**Solution 3: Optimize Database Connection Pool**:
```python
# In backend/app/services/supabase_client.py
# Increase connection pool size
```

---

### Issue: High Memory Usage

**Symptoms**:
- Backend service using excessive memory
- Out of memory errors
- System slowdown

**Diagnosis Steps**:

1. **Check Cache Size**:
```python
from app.core.access_control.engine import get_access_engine
engine = get_access_engine()
cache_size = len(engine._cache)
print(f"Cache entries: {cache_size}")
```

2. **Check for Memory Leaks**:
```bash
# Monitor memory usage over time
ps aux | grep python
# OR
top -p <backend-pid>
```

**Solutions**:

**Solution 1: Reduce Cache TTL**:
```python
# Reduce cache lifetime to free memory faster
self._cache_ttl = 180  # 3 minutes
```

**Solution 2: Implement Cache Size Limit**:
```python
# Add max cache size limit
MAX_CACHE_SIZE = 1000
if len(self._cache) > MAX_CACHE_SIZE:
    # Remove oldest entries
    oldest_keys = sorted(self._cache.keys(), 
                        key=lambda k: self._cache[k][1])[:100]
    for key in oldest_keys:
        del self._cache[key]
```

**Solution 3: Restart Backend Service**:
```bash
systemctl restart clinical-workflow-backend
```

---

## Audit Log Issues

### Issue: Audit Logs Not Being Written

**Symptoms**:
- No new entries in access_audit_logs table
- Missing audit trail for recent access attempts

**Diagnosis Steps**:

1. **Check Recent Audit Logs**:
```sql
SELECT COUNT(*), MAX(timestamp)
FROM access_audit_logs
WHERE timestamp > NOW() - INTERVAL '1 hour';
```

2. **Check Audit Logger Service**:
```python
from app.services.access_audit_logger import get_audit_logger
logger = get_audit_logger()
# Verify logger is initialized
```

3. **Check Database Connection**:
```sql
-- Test write access
INSERT INTO access_audit_logs (
  user_id, user_role, target_department, 
  resource_type, action, granted, timestamp
) VALUES (
  'test-user', 'doctor', 'icu',
  'test', 'test', true, NOW()
);
-- Should succeed
```

**Solutions**:

**Solution 1: Restart Audit Logger**:
```bash
# Restart backend service
systemctl restart clinical-workflow-backend
```

**Solution 2: Check Database Permissions**:
```sql
-- Verify service account has INSERT permission
GRANT INSERT ON access_audit_logs TO service_account;
```

**Solution 3: Check for Errors**:
```bash
# Check backend logs for audit logger errors
tail -f /var/log/clinical-workflow/backend.log | grep audit
```

---

### Issue: Cannot Modify or Delete Audit Logs

**Symptoms**:
- UPDATE or DELETE operations fail on audit logs
- Error: "Audit logs are immutable"

**Diagnosis**:
- This is expected behavior
- Audit logs are intentionally immutable for compliance

**Solution**:
- Audit logs cannot be modified or deleted
- This is a security feature, not a bug
- For HIPAA compliance, logs must be retained for 7 years
- Contact database administrator if logs must be archived

---

## JWT Token Issues

### Issue: "Invalid token" or "Token expired"

**Symptoms**:
- API returns 401 Unauthorized
- User cannot access system despite valid credentials

**Diagnosis Steps**:

1. **Check Token Expiration**:
```bash
# Decode token and check exp field
echo "<jwt-token>" | cut -d'.' -f2 | base64 -d | jq '.exp'
# Compare with current timestamp
date +%s
```

2. **Verify Token Signature**:
```python
from app.core.auth.jwt_handler import decode_token
try:
    payload = decode_token("<jwt-token>")
    print(f"Token valid for user: {payload.email}")
except Exception as e:
    print(f"Token invalid: {e}")
```

**Solutions**:

**Solution 1: User Must Re-Login**:
- Tokens expire after configured time (default 60 minutes)
- User must log in again to get new token

**Solution 2: Increase Token Expiry** (if appropriate):
```python
# In backend/app/config.py
JWT_EXPIRY_MINUTES = 120  # 2 hours
```

---

## Common Error Messages

### "Access denied: nurse role cannot access finance department"
- **Cause**: Nurse role doesn't have finance access
- **Fix**: This is correct behavior. Contact supervisor if access needed.

### "Custom role 'physician_assistant' not found"
- **Cause**: Custom role doesn't exist or is inactive
- **Fix**: Create custom role or activate existing role

### "Emergency override already exists for this user and department"
- **Cause**: User already has active override
- **Fix**: Revoke existing override first, or wait for expiration

### "Justification must be at least 10 characters"
- **Cause**: Override justification too short
- **Fix**: Provide detailed justification (minimum 10 characters)

### "Duration must be between 1 and 48 hours"
- **Cause**: Invalid override duration
- **Fix**: Use duration between 1-48 hours

---

## Getting Help

### Support Channels

**Technical Support**:
- Email: support@hospital.com
- Phone: (555) 123-4567
- Hours: 24/7

**RBAC System Issues**:
- Email: rbac-support@hospital.com
- Slack: #rbac-support
- Response Time: <1 hour for critical issues

**Emergency Access**:
- Contact: CMO or Department Head
- Phone: (555) 987-6543
- Available: 24/7

### Escalation Path

1. **Level 1**: Technical Support (general issues)
2. **Level 2**: RBAC Administrator (access control issues)
3. **Level 3**: Security Team (security concerns)
4. **Level 4**: CTO/CISO (critical system issues)

---

**End of Troubleshooting Guide**
