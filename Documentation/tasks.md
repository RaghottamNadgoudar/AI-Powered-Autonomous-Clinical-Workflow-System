# Tasks: RBAC System Implementation

## Overview
Implementation tasks for the Role-Based Access Control (RBAC) system, following the 7-phase plan outlined in the design document.

---

## Phase 1: Core Infrastructure (Week 1-2)

### 1.1 Database Schema Setup
- [ ] 1.1.1 Create `custom_roles` table with JSONB access_rules column
- [ ] 1.1.2 Create indexes on custom_roles (slug, active, category)
- [ ] 1.1.3 Create `access_audit_logs` table with immutability constraints
- [ ] 1.1.4 Create indexes on audit logs (user_id, timestamp, resource_type)
- [ ] 1.1.5 Create `emergency_access_overrides` table
- [ ] 1.1.6 Create indexes on emergency overrides (user_id, active status)
- [ ] 1.1.7 Add `custom_role_id` and `role_type` columns to users table
- [ ] 1.1.8 Create database migration script
- [ ] 1.1.9 Test migration on development database

### 1.2 Access Control Engine Implementation
- [ ] 1.2.1 Create `backend/app/core/access_control/__init__.py`
- [ ] 1.2.2 Create `backend/app/core/access_control/engine.py` with AccessControlEngine class
- [ ] 1.2.3 Implement `AccessDecision` dataclass
- [ ] 1.2.4 Implement `AccessRules` dataclass
- [ ] 1.2.5 Implement `AccessLevel` enum
- [ ] 1.2.6 Implement `check_access()` method with department validation
- [ ] 1.2.7 Implement `load_role_rules()` method with caching
- [ ] 1.2.8 Implement `check_emergency_override()` method
- [ ] 1.2.9 Implement `evaluate_department_access()` method
- [ ] 1.2.10 Implement standard role access rules (Board, CMO, Dept Head, Doctor, Nurse, Admin)
- [ ] 1.2.11 Implement custom role access rules loading from database
- [ ] 1.2.12 Add cache invalidation logic for role updates

### 1.3 Testing Core Infrastructure
- [ ] 1.3.1 Write unit tests for AccessControlEngine with all standard roles
- [ ] 1.3.2 Write unit tests for custom role loading
- [ ] 1.3.3 Write unit tests for emergency override checks
- [ ] 1.3.4 Write unit tests for cache behavior
- [ ] 1.3.5 Test database schema with sample data
- [ ] 1.3.6 Verify audit log immutability

---

## Phase 2: Orchestrator Integration (Week 2-3)

### 2.1 JWT Token Enhancement
- [ ] 2.1.1 Add `custom_role_id` field to TokenPayload model
- [ ] 2.1.2 Add `role_type` field to TokenPayload model
- [ ] 2.1.3 Update `create_access_token()` to include custom role fields
- [ ] 2.1.4 Update `verify_token()` to extract custom role fields
- [ ] 2.1.5 Test JWT token generation with custom roles

### 2.2 Orchestrator Access Checks
- [ ] 2.2.1 Import AccessControlEngine in orchestrator
- [ ] 2.2.2 Initialize AccessControlEngine instance
- [ ] 2.2.3 Add access check before agent dispatch in `process()` method
- [ ] 2.2.4 Implement access denied response formatting
- [ ] 2.2.5 Add department extraction logic from query
- [ ] 2.2.6 Handle emergency override parameter
- [ ] 2.2.7 Update early routing to respect access controls

### 2.3 Audit Logging Integration
- [ ] 2.3.1 Create `backend/app/services/access_audit_logger.py`
- [ ] 2.3.2 Implement `log_access_granted()` method
- [ ] 2.3.3 Implement `log_access_denied()` method
- [ ] 2.3.4 Implement `log_emergency_override()` method
- [ ] 2.3.5 Make audit logging async (fire-and-forget)
- [ ] 2.3.6 Integrate audit logger in orchestrator
- [ ] 2.3.7 Test audit log writes

### 2.4 Testing Orchestrator Integration
- [ ] 2.4.1 Write integration tests for orchestrator access checks
- [ ] 2.4.2 Test access denied responses
- [ ] 2.4.3 Test audit logging for granted access
- [ ] 2.4.4 Test audit logging for denied access
- [ ] 2.4.5 Test emergency override handling
- [ ] 2.4.6 Test performance with access checks enabled

---

## Phase 3: Agent Updates (Week 3-4)

### 3.1 HR Agent Permission Enforcement
- [ ] 3.1.1 Update `_list_staff()` to accept user_role and user_dept parameters
- [ ] 3.1.2 Implement role-based filtering for Board (full access)
- [ ] 3.1.3 Implement role-based filtering for CMO (all staff, no salaries)
- [ ] 3.1.4 Implement role-based filtering for Dept Head (own department only)
- [ ] 3.1.5 Implement role-based filtering for Doctor (names, schedules, qualifications only)
- [ ] 3.1.6 Implement role-based filtering for Nurse (shift schedules in own department)
- [ ] 3.1.7 Implement role-based filtering for Admin (schedules, no salaries)
- [ ] 3.1.8 Update HR agent to pass user context to all methods
- [ ] 3.1.9 Test HR agent filtering with each role

### 3.2 Finance Agent Permission Enforcement
- [ ] 3.2.1 Update Finance agent to accept user_role parameter
- [ ] 3.2.2 Implement Board access (full financial data)
- [ ] 3.2.3 Implement CMO access (read-only budgets)
- [ ] 3.2.4 Implement Dept Head access (own department budget only)
- [ ] 3.2.5 Implement access denial for Doctor/Nurse/Admin
- [ ] 3.2.6 Test Finance agent filtering with each role

### 3.3 Pharmacy Agent Permission Enforcement
- [ ] 3.3.1 Update Pharmacy agent to accept user_role parameter
- [ ] 3.3.2 Implement prescribing permission check (Doctor only)
- [ ] 3.3.3 Implement controlled substance check (requires DEA flag)
- [ ] 3.3.4 Implement medication view filtering (assigned patients only for Nurse)
- [ ] 3.3.5 Implement inventory access control (Board, CMO, Pharmacy staff only)
- [ ] 3.3.6 Test Pharmacy agent with prescribing scenarios

### 3.4 Clinical Agents Permission Enforcement
- [ ] 3.4.1 Update ICU agent to filter patient data by assigned care team
- [ ] 3.4.2 Update ER agent to filter patient data by assigned care team
- [ ] 3.4.3 Update Surgery agent to filter patient data by assigned care team
- [ ] 3.4.4 Implement cross-department consultation access
- [ ] 3.4.5 Implement patient transfer access (48-hour read access)
- [ ] 3.4.6 Test clinical agents with patient assignment scenarios

### 3.5 Testing Agent Updates
- [ ] 3.5.1 Write integration tests for HR agent filtering
- [ ] 3.5.2 Write integration tests for Finance agent filtering
- [ ] 3.5.3 Write integration tests for Pharmacy agent permissions
- [ ] 3.5.4 Write integration tests for clinical agent filtering
- [ ] 3.5.5 Test cross-department access scenarios
- [ ] 3.5.6 Test access denial error messages

---

## Phase 4: Custom Role Creation (Week 4-5)

### 4.1 Config Agent Custom Role Wizard
- [ ] 4.1.1 Create or update `backend/app/agents/config_agent.py`
- [ ] 4.1.2 Implement custom role creation session management
- [ ] 4.1.3 Implement basic info collection stage (name, category, description)
- [ ] 4.1.4 Implement department access collection stage
- [ ] 4.1.5 Implement clinical data access collection stage
- [ ] 4.1.6 Implement HR access collection stage
- [ ] 4.1.7 Implement Finance access collection stage
- [ ] 4.1.8 Implement Pharmacy access collection stage
- [ ] 4.1.9 Implement Lab/Radiology access collection stage
- [ ] 4.1.10 Implement Compliance access collection stage
- [ ] 4.1.11 Implement Admin access collection stage
- [ ] 4.1.12 Implement special permissions collection stage
- [ ] 4.1.13 Implement data sensitivity level collection stage
- [ ] 4.1.14 Implement audit requirements collection stage
- [ ] 4.1.15 Implement access summary preview
- [ ] 4.1.16 Implement final confirmation and database storage

### 4.2 Custom Role Validation
- [ ] 4.2.1 Create `backend/app/core/access_control/validators.py`
- [ ] 4.2.2 Implement hierarchy consistency validation
- [ ] 4.2.3 Implement clinical safety validation (prescribing requires clinical category)
- [ ] 4.2.4 Implement separation of duties validation
- [ ] 4.2.5 Implement audit requirements validation
- [ ] 4.2.6 Implement department boundary validation
- [ ] 4.2.7 Implement HIPAA compliance validation
- [ ] 4.2.8 Test validation with valid and invalid role configurations

### 4.3 Custom Role API Endpoints
- [ ] 4.3.1 Create `backend/app/api/routes/custom_roles.py`
- [ ] 4.3.2 Implement POST /api/config/custom-roles endpoint
- [ ] 4.3.3 Implement GET /api/config/custom-roles endpoint
- [ ] 4.3.4 Implement GET /api/config/custom-roles/{id} endpoint
- [ ] 4.3.5 Implement PUT /api/config/custom-roles/{id} endpoint
- [ ] 4.3.6 Implement DELETE /api/config/custom-roles/{id} endpoint (deactivate)
- [ ] 4.3.7 Add permission checks (Board/CMO only)
- [ ] 4.3.8 Test API endpoints with Postman/curl

### 4.4 Testing Custom Role Creation
- [ ] 4.4.1 Write unit tests for Config Agent wizard flow
- [ ] 4.4.2 Write unit tests for custom role validation
- [ ] 4.4.3 Write integration tests for custom role API
- [ ] 4.4.4 Test custom role creation end-to-end
- [ ] 4.4.5 Test custom role modification
- [ ] 4.4.6 Test custom role deactivation

---

## Phase 5: HR Agent Integration (Week 5-6)

### 5.1 HR Agent Custom Role Assignment
- [ ] 5.1.1 Update HR agent to load custom roles from database
- [ ] 5.1.2 Display custom roles in role selection during onboarding
- [ ] 5.1.3 Show custom role access summary before assignment
- [ ] 5.1.4 Store custom_role_id and role_type in users table
- [ ] 5.1.5 Update JWT token generation to include custom role info
- [ ] 5.1.6 Test custom role assignment during onboarding

### 5.2 User Onboarding Updates
- [ ] 5.2.1 Update onboarding flow to handle custom roles
- [ ] 5.2.2 Add custom role access summary display
- [ ] 5.2.3 Update confirmation message to include custom role info
- [ ] 5.2.4 Test onboarding with standard roles
- [ ] 5.2.5 Test onboarding with custom roles

### 5.3 Testing HR Agent Integration
- [ ] 5.3.1 Write integration tests for custom role assignment
- [ ] 5.3.2 Test custom role display in onboarding
- [ ] 5.3.3 Test JWT token with custom role
- [ ] 5.3.4 Test access control with custom role users
- [ ] 5.3.5 Test role modification for existing users

---

## Phase 6: Emergency Overrides (Week 6)

### 6.1 Emergency Override Grant/Revoke
- [ ] 6.1.1 Create `backend/app/core/access_control/emergency.py`
- [ ] 6.1.2 Implement `grant_emergency_override()` method
- [ ] 6.1.3 Implement `revoke_emergency_override()` method
- [ ] 6.1.4 Implement `check_active_override()` method
- [ ] 6.1.5 Implement automatic expiration (24 hours)
- [ ] 6.1.6 Add permission checks (CMO or Dept Head only)
- [ ] 6.1.7 Require justification for all overrides

### 6.2 Emergency Override API
- [ ] 6.2.1 Create `backend/app/api/routes/emergency_overrides.py`
- [ ] 6.2.2 Implement POST /api/emergency-overrides endpoint (grant)
- [ ] 6.2.3 Implement DELETE /api/emergency-overrides/{id} endpoint (revoke)
- [ ] 6.2.4 Implement GET /api/emergency-overrides endpoint (list active)
- [ ] 6.2.5 Implement GET /api/emergency-overrides/pending-review endpoint
- [ ] 6.2.6 Test emergency override API

### 6.3 Post-Incident Review Workflow
- [ ] 6.3.1 Implement post-incident review flag in database
- [ ] 6.3.2 Create automated alerts for overrides requiring review
- [ ] 6.3.3 Implement review completion endpoint
- [ ] 6.3.4 Add review notes field
- [ ] 6.3.5 Test post-incident review workflow

### 6.4 Testing Emergency Overrides
- [ ] 6.4.1 Write unit tests for emergency override logic
- [ ] 6.4.2 Write integration tests for override API
- [ ] 6.4.3 Test automatic expiration
- [ ] 6.4.4 Test override revocation
- [ ] 6.4.5 Test post-incident review workflow
- [ ] 6.4.6 Test alerts for frequent override usage

---

## Phase 7: Testing & Documentation (Week 7-8)

### 7.1 End-to-End Testing
- [ ] 7.1.1 Test doctor querying nurse availability (should succeed with filtered data)
- [ ] 7.1.2 Test nurse querying staff salaries (should fail)
- [ ] 7.1.3 Test board viewing financial data (should succeed)
- [ ] 7.1.4 Test CMO accessing all clinical departments (should succeed)
- [ ] 7.1.5 Test custom role with mixed permissions
- [ ] 7.1.6 Test patient transfer access (48-hour window)
- [ ] 7.1.7 Test consultation request access
- [ ] 7.1.8 Test on-call coverage access
- [ ] 7.1.9 Test emergency override scenarios
- [ ] 7.1.10 Test access denial messages are clear and actionable

### 7.2 Performance Testing
- [ ] 7.2.1 Load test with 10,000 concurrent access checks
- [ ] 7.2.2 Stress test with 50 custom roles
- [ ] 7.2.3 Measure access check latency (target: p95 < 50ms)
- [ ] 7.2.4 Measure cache hit rate (target: > 90%)
- [ ] 7.2.5 Measure audit log write throughput
- [ ] 7.2.6 Test database query performance with indexes
- [ ] 7.2.7 Optimize slow queries

### 7.3 Security Testing
- [ ] 7.3.1 Attempt privilege escalation via custom roles
- [ ] 7.3.2 Attempt to bypass access checks
- [ ] 7.3.3 Attempt to modify audit logs
- [ ] 7.3.4 Attempt to extend emergency overrides
- [ ] 7.3.5 Test JWT token tampering
- [ ] 7.3.6 Test SQL injection in custom role queries
- [ ] 7.3.7 Conduct security audit with checklist

### 7.4 Documentation
- [ ] 7.4.1 Write user guide for standard roles
- [ ] 7.4.2 Write admin guide for custom role creation
- [ ] 7.4.3 Write developer guide for access control integration
- [ ] 7.4.4 Document access control API endpoints
- [ ] 7.4.5 Document emergency override procedures
- [ ] 7.4.6 Create troubleshooting guide for access denied errors
- [ ] 7.4.7 Document audit log query examples
- [ ] 7.4.8 Create compliance documentation for HIPAA

### 7.5 Deployment Preparation
- [ ] 7.5.1 Create deployment checklist
- [ ] 7.5.2 Prepare database migration scripts
- [ ] 7.5.3 Create rollback plan
- [ ] 7.5.4 Set up monitoring dashboards
- [ ] 7.5.5 Configure alerts for access metrics
- [ ] 7.5.6 Prepare gradual rollout plan
- [ ] 7.5.7 Train support team on access control system

---

## Success Criteria

### Functional Requirements Met
- [ ] All standard roles enforce correct access permissions
- [ ] Custom roles can be created and assigned
- [ ] Access denied messages are clear and helpful
- [ ] Emergency overrides work with proper safeguards
- [ ] Audit logs capture all access attempts

### Performance Requirements Met
- [ ] Access check latency p95 < 50ms
- [ ] Access check latency p99 < 100ms
- [ ] Cache hit rate > 90%
- [ ] System handles 50 custom roles without degradation

### Security Requirements Met
- [ ] All access checks are server-side
- [ ] Audit logs are immutable
- [ ] Emergency overrides require justification
- [ ] Custom roles validated for compliance
- [ ] No privilege escalation vulnerabilities

### Compliance Requirements Met
- [ ] HIPAA minimum necessary standard enforced
- [ ] Audit logs retained for 7 years
- [ ] Separation of duties enforced
- [ ] Emergency overrides require post-incident review

---

## Notes

- Tasks marked with `[ ]` are incomplete
- Tasks marked with `[x]` are complete
- Tasks marked with `[-]` are in progress
- Tasks marked with `[~]` are queued
- Optional tasks are marked with `*` after the checkbox (e.g., `[ ]*`)

## Dependencies

- Supabase PostgreSQL database must be accessible
- JWT authentication system must be functional
- All agents must be registered in orchestrator
- Frontend must handle 403 access denied responses

## Risks

- **Performance**: Access checks on every request may impact latency
  - Mitigation: Aggressive caching, database indexes
- **Complexity**: Custom role validation is complex
  - Mitigation: Comprehensive test coverage, validation rules
- **Migration**: Existing users need role migration
  - Mitigation: Backward compatibility, gradual rollout
