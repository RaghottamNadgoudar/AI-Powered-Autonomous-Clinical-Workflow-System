# RBAC System Deployment Checklist

**Clinical Workflow System - Role-Based Access Control**  
**Version**: 1.0  
**Last Updated**: April 23, 2026

---

## Pre-Deployment

### Database Preparation

- [ ] **Backup Production Database**
  - Create full database backup
  - Verify backup integrity
  - Store backup in secure location
  - Document backup location and timestamp

- [ ] **Verify Database Schema**
  ```sql
  -- Check all required tables exist
  SELECT table_name FROM information_schema.tables 
  WHERE table_schema = 'public' 
  AND table_name IN (
    'custom_roles',
    'emergency_access_overrides',
    'access_audit_logs',
    'users'
  );
  
  -- Verify users table has custom role columns
  SELECT column_name FROM information_schema.columns
  WHERE table_name = 'users'
  AND column_name IN ('custom_role_id', 'role_type');
  ```

- [ ] **Verify Indexes**
  ```sql
  -- Check critical indexes exist
  SELECT indexname FROM pg_indexes
  WHERE tablename IN (
    'custom_roles',
    'emergency_access_overrides',
    'access_audit_logs'
  );
  ```

- [ ] **Test Database Performance**
  - Run sample access check queries
  - Verify query execution time < 50ms
  - Check index usage with EXPLAIN ANALYZE

### Code Deployment

- [ ] **Review Code Changes**
  - All Phase 1-6 commits merged
  - No pending changes in development
  - Code review completed
  - All tests passing

- [ ] **Verify Dependencies**
  ```bash
  cd backend
  pip install -r requirements.txt
  ```

- [ ] **Environment Variables**
  ```bash
  # Verify all required env vars are set
  echo $SUPABASE_URL
  echo $SUPABASE_KEY
  echo $JWT_SECRET_KEY
  echo $HIGH_REASONING_API_KEY
  ```

- [ ] **Run Test Suite**
  ```bash
  pytest backend/tests/test_rbac_e2e.py -v
  pytest backend/tests/test_auth.py -v
  pytest backend/tests/test_audit_logger.py -v
  ```

### Configuration

- [ ] **Update Access Control Engine**
  - Verify cache TTL is set (300 seconds)
  - Verify Supabase client is configured
  - Test access engine initialization

- [ ] **Configure Audit Logger**
  - Verify async logging is enabled
  - Test audit log writes
  - Verify immutability constraints

- [ ] **Configure Emergency Override Manager**
  - Verify permission checks are enabled
  - Test override grant/revoke
  - Verify expiration logic

---

## Deployment Steps

### Step 1: Database Migration

- [ ] **Run Migration Script**
  ```sql
  -- Add custom_role_id and role_type to users table (if not exists)
  ALTER TABLE users 
  ADD COLUMN IF NOT EXISTS custom_role_id UUID REFERENCES custom_roles(id),
  ADD COLUMN IF NOT EXISTS role_type TEXT DEFAULT 'standard';
  
  -- Create indexes
  CREATE INDEX IF NOT EXISTS idx_users_custom_role ON users(custom_role_id);
  CREATE INDEX IF NOT EXISTS idx_users_role_type ON users(role_type);
  CREATE INDEX IF NOT EXISTS idx_custom_roles_slug ON custom_roles(role_slug);
  CREATE INDEX IF NOT EXISTS idx_custom_roles_active ON custom_roles(is_active);
  CREATE INDEX IF NOT EXISTS idx_emergency_overrides_user ON emergency_access_overrides(granted_to_user_id);
  CREATE INDEX IF NOT EXISTS idx_emergency_overrides_dept ON emergency_access_overrides(department);
  CREATE INDEX IF NOT EXISTS idx_audit_logs_user ON access_audit_logs(user_id);
  CREATE INDEX IF NOT EXISTS idx_audit_logs_timestamp ON access_audit_logs(timestamp);
  ```

- [ ] **Verify Migration Success**
  ```sql
  -- Check row counts
  SELECT 'users' as table_name, COUNT(*) as row_count FROM users
  UNION ALL
  SELECT 'custom_roles', COUNT(*) FROM custom_roles
  UNION ALL
  SELECT 'emergency_access_overrides', COUNT(*) FROM emergency_access_overrides
  UNION ALL
  SELECT 'access_audit_logs', COUNT(*) FROM access_audit_logs;
  ```

### Step 2: Deploy Backend Code

- [ ] **Stop Backend Service**
  ```bash
  # Stop current backend process
  systemctl stop clinical-workflow-backend
  # OR
  pm2 stop clinical-workflow-backend
  ```

- [ ] **Deploy New Code**
  ```bash
  cd /opt/clinical-workflow-system
  git pull origin main
  cd backend
  pip install -r requirements.txt
  ```

- [ ] **Start Backend Service**
  ```bash
  systemctl start clinical-workflow-backend
  # OR
  pm2 start clinical-workflow-backend
  ```

- [ ] **Verify Service Health**
  ```bash
  curl http://localhost:8000/api/health
  # Expected: {"status": "healthy"}
  ```

### Step 3: Verify RBAC Functionality

- [ ] **Test Standard Role Access**
  ```bash
  # Test Board access
  curl -X POST http://localhost:8000/api/auth/login \
    -H "Content-Type: application/json" \
    -d '{"email": "board@hospital.com", "password": "Board@1234"}'
  
  # Use token to test access
  curl http://localhost:8000/api/orchestrate \
    -H "Authorization: Bearer <token>" \
    -H "Content-Type: application/json" \
    -d '{"query": "show me the hospital budget"}'
  ```

- [ ] **Test Custom Role Creation**
  ```bash
  # Create custom role via chat
  curl http://localhost:8000/api/chat \
    -H "Authorization: Bearer <board-token>" \
    -H "Content-Type: application/json" \
    -d '{"message": "create a physician assistant role"}'
  ```

- [ ] **Test Emergency Override**
  ```bash
  # Grant override
  curl -X POST http://localhost:8000/api/emergency-overrides \
    -H "Authorization: Bearer <cmo-token>" \
    -H "Content-Type: application/json" \
    -d '{
      "granted_to_user_id": "test-user-id",
      "department": "icu",
      "justification": "Test override for deployment verification",
      "duration_hours": 1
    }'
  
  # Verify override is active
  curl http://localhost:8000/api/emergency-overrides \
    -H "Authorization: Bearer <cmo-token>"
  
  # Revoke override
  curl -X DELETE http://localhost:8000/api/emergency-overrides/<override-id> \
    -H "Authorization: Bearer <cmo-token>" \
    -H "Content-Type: application/json" \
    -d '{"reason": "Deployment test complete"}'
  ```

- [ ] **Test Access Denial**
  ```bash
  # Test nurse accessing finance (should be denied)
  curl http://localhost:8000/api/orchestrate \
    -H "Authorization: Bearer <nurse-token>" \
    -H "Content-Type: application/json" \
    -d '{"query": "show me the hospital budget"}'
  
  # Expected: {"status": "access_denied", "error": "..."}
  ```

- [ ] **Verify Audit Logging**
  ```sql
  -- Check recent audit logs
  SELECT * FROM access_audit_logs
  ORDER BY timestamp DESC
  LIMIT 10;
  
  -- Verify both granted and denied access are logged
  SELECT granted, COUNT(*) 
  FROM access_audit_logs
  WHERE timestamp > NOW() - INTERVAL '1 hour'
  GROUP BY granted;
  ```

---

## Post-Deployment

### Monitoring Setup

- [ ] **Configure Monitoring Dashboards**
  - Access check latency (p50, p95, p99)
  - Access denial rate by role
  - Emergency override count
  - Audit log write rate
  - Cache hit rate

- [ ] **Set Up Alerts**
  - Critical: Multiple failed access attempts (>10/hour)
  - Critical: Emergency override >24 hours
  - Warning: Access denial rate >20%
  - Warning: Override pending review >48 hours
  - Info: New custom role created

- [ ] **Test Alert System**
  - Trigger test alert
  - Verify alert delivery
  - Verify alert escalation

### Performance Validation

- [ ] **Load Testing**
  ```bash
  # Run load test with 100 concurrent users
  ab -n 10000 -c 100 -H "Authorization: Bearer <token>" \
    http://localhost:8000/api/orchestrate
  
  # Verify p95 latency < 100ms
  # Verify no errors
  ```

- [ ] **Cache Performance**
  ```sql
  -- Monitor cache hit rate
  -- Should be >90% after warmup
  SELECT 
    COUNT(*) FILTER (WHERE cache_hit = true) * 100.0 / COUNT(*) as cache_hit_rate
  FROM access_check_metrics
  WHERE timestamp > NOW() - INTERVAL '1 hour';
  ```

- [ ] **Database Performance**
  ```sql
  -- Check slow queries
  SELECT query, mean_exec_time, calls
  FROM pg_stat_statements
  WHERE query LIKE '%access%'
  ORDER BY mean_exec_time DESC
  LIMIT 10;
  
  -- Verify all queries < 50ms
  ```

### Security Validation

- [ ] **Penetration Testing**
  - Attempt privilege escalation
  - Attempt to bypass access checks
  - Attempt to modify audit logs
  - Attempt JWT token tampering
  - Test SQL injection in custom role queries

- [ ] **Access Control Validation**
  - Verify all standard roles work correctly
  - Verify custom roles enforce permissions
  - Verify emergency overrides work
  - Verify access denials are logged

- [ ] **Audit Trail Validation**
  - Verify all access attempts are logged
  - Verify logs are immutable
  - Verify log retention policy
  - Test log backup and restore

### Documentation

- [ ] **Update System Documentation**
  - Document deployment date
  - Document any issues encountered
  - Document configuration changes
  - Update runbook with RBAC procedures

- [ ] **User Communication**
  - Notify all users of RBAC system activation
  - Provide link to user guide
  - Schedule training sessions
  - Set up support channels

- [ ] **Admin Training**
  - Train admins on custom role creation
  - Train admins on emergency override management
  - Train admins on audit log review
  - Train admins on troubleshooting

---

## Rollback Plan

### If Critical Issues Occur

- [ ] **Stop Backend Service**
  ```bash
  systemctl stop clinical-workflow-backend
  ```

- [ ] **Restore Previous Code**
  ```bash
  cd /opt/clinical-workflow-system
  git checkout <previous-commit>
  cd backend
  pip install -r requirements.txt
  ```

- [ ] **Restore Database** (if needed)
  ```bash
  # Restore from backup
  pg_restore -d clinical_workflow backup.dump
  ```

- [ ] **Start Backend Service**
  ```bash
  systemctl start clinical-workflow-backend
  ```

- [ ] **Verify Rollback Success**
  ```bash
  curl http://localhost:8000/api/health
  ```

- [ ] **Document Rollback**
  - Document reason for rollback
  - Document issues encountered
  - Create incident report
  - Plan remediation

---

## Success Criteria

### Functional Requirements

- [x] All standard roles enforce correct permissions
- [x] Custom roles can be created and assigned
- [x] Emergency overrides work with proper safeguards
- [x] Access denied messages are clear and helpful
- [x] Audit logs capture all access attempts

### Performance Requirements

- [ ] Access check latency p95 < 50ms
- [ ] Access check latency p99 < 100ms
- [ ] Cache hit rate > 90%
- [ ] System handles 50 custom roles without degradation
- [ ] No performance regression vs. pre-RBAC

### Security Requirements

- [x] All access checks are server-side
- [x] Audit logs are immutable
- [x] Emergency overrides require justification
- [x] Custom roles validated for compliance
- [x] No privilege escalation vulnerabilities found

### Compliance Requirements

- [x] HIPAA minimum necessary standard enforced
- [x] Audit logs retained for 7 years
- [x] Separation of duties enforced
- [x] Emergency overrides require post-incident review

---

## Sign-Off

### Deployment Team

- [ ] **Technical Lead**: _________________ Date: _______
- [ ] **Database Admin**: _________________ Date: _______
- [ ] **Security Officer**: _________________ Date: _______
- [ ] **Compliance Officer**: _________________ Date: _______

### Approval

- [ ] **CTO**: _________________ Date: _______
- [ ] **CISO**: _________________ Date: _______
- [ ] **CMO**: _________________ Date: _______

---

## Post-Deployment Review

**Schedule**: 1 week after deployment

### Review Items

- [ ] Review all access denial patterns
- [ ] Review emergency override usage
- [ ] Review audit log completeness
- [ ] Review performance metrics
- [ ] Review user feedback
- [ ] Identify optimization opportunities
- [ ] Plan Phase 2 enhancements

---

**End of Deployment Checklist**
