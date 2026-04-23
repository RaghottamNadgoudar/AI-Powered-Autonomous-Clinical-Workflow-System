# Design: Role-Based Access Control (RBAC) System

## Overview

This document describes the technical design for implementing a comprehensive RBAC system in the Clinical Workflow System. The design covers architecture, data models, API contracts, and implementation details for enforcing role-based access controls across all hospital departments and resources.

## Architecture

### High-Level Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                         Frontend (Next.js)                       │
│  - JWT Token in localStorage                                     │
│  - Role-based UI rendering (optional)                            │
└────────────────────────┬────────────────────────────────────────┘
                         │ HTTPS + JWT
                         ▼
┌─────────────────────────────────────────────────────────────────┐
│                    API Gateway (FastAPI)                         │
│  - JWT Validation                                                │
│  - Extract role, department, custom_role_id from token           │
└────────────────────────┬────────────────────────────────────────┘
                         │
                         ▼
┌─────────────────────────────────────────────────────────────────┐
│                    Orchestrator (Enhanced)                       │
│  ┌──────────────────────────────────────────────────────────┐   │
│  │  1. Receive request with user context (TokenPayload)     │   │
│  │  2. Call AccessControlEngine.check_access()              │   │
│  │  3. If denied → return 403 with clear message            │   │
│  │  4. If granted → dispatch to agent                       │   │
│  │  5. Log access attempt to audit table                    │   │
│  └──────────────────────────────────────────────────────────┘   │
└────────────────────────┬────────────────────────────────────────┘
                         │
                         ▼
┌─────────────────────────────────────────────────────────────────┐
│              Access Control Engine (New Component)               │
│  ┌──────────────────────────────────────────────────────────┐   │
│  │  - Load user role (standard or custom)                   │   │
│  │  - Load access rules from cache or database              │   │
│  │  - Evaluate department access                            │   │
│  │  - Evaluate resource-specific permissions                │   │
│  │  - Check emergency overrides                             │   │
│  │  - Return AccessDecision (granted/denied + reason)       │   │
│  └──────────────────────────────────────────────────────────┘   │
└────────────────────────┬────────────────────────────────────────┘
                         │
                         ▼
┌─────────────────────────────────────────────────────────────────┐
│                    Departmental Agents                           │
│  ┌──────────────────────────────────────────────────────────┐   │
│  │  HR Agent:                                                │   │
│  │    - Filter staff data by requester's permissions        │   │
│  │    - Hide salary info from non-Board users               │   │
│  │  ──────────────────────────────────────────────────────  │   │
│  │  Finance Agent:                                           │   │
│  │    - Restrict budget data by role hierarchy              │   │
│  │  ──────────────────────────────────────────────────────  │   │
│  │  Pharmacy Agent:                                          │   │
│  │    - Enforce prescribing permissions                     │   │
│  │    - Check controlled substance authorization            │   │
│  │  ──────────────────────────────────────────────────────  │   │
│  │  Clinical Agents (ICU/ER/Surgery):                        │   │
│  │    - Filter patient data to assigned care team           │   │
│  │    - Check cross-department consultation permissions     │   │
│  └──────────────────────────────────────────────────────────┘   │
└────────────────────────┬────────────────────────────────────────┘
                         │
                         ▼
┌─────────────────────────────────────────────────────────────────┐
│                  Supabase PostgreSQL Database                    │
│  - users table (with role and custom_role_id)                   │
│  - custom_roles table (role definitions + access_rules JSONB)   │
│  - access_audit_logs table (immutable audit trail)              │
│  - emergency_access_overrides table (temporary elevated access) │
│  - Row-Level Security (RLS) policies for additional protection  │
└─────────────────────────────────────────────────────────────────┘
```

### Component Responsibilities

#### 1. Access Control Engine
**Location**: `backend/app/core/access_control/engine.py`

**Responsibilities**:
- Load and cache access rules for standard and custom roles
- Evaluate access permissions based on role, department, and resource
- Handle emergency override checks
- Return structured access decisions with denial reasons
- Integrate with audit logging

**Key Methods**:
```python
class AccessControlEngine:
    def check_access(
        self, 
        user: TokenPayload, 
        target_department: str,
        action: str,
        resource_type: str = None
    ) -> AccessDecision
    
    def load_role_rules(self, role: str, custom_role_id: str = None) -> AccessRules
    
    def check_emergency_override(self, user_id: str, department: str) -> bool
    
    def evaluate_department_access(
        self, 
        user_role: str, 
        user_dept: str, 
        target_dept: str,
        access_rules: AccessRules
    ) -> bool
```

#### 2. Enhanced Orchestrator
**Location**: `backend/app/core/orchestrator/orchestrator.py`

**Changes**:
- Add access check before dispatching to agents
- Handle access denied responses
- Log all access attempts
- Support emergency override parameter

**Modified Flow**:
```python
async def process(self, query: str, user: TokenPayload, ...):
    # ... existing complexity classification ...
    
    # NEW: Access control check
    access_decision = access_engine.check_access(
        user=user,
        target_department=target_dept,
        action=action,
        resource_type="department_data"
    )
    
    if not access_decision.granted:
        await audit_logger.log_access_denied(user, target_dept, access_decision.reason)
        return {
            "path": "blocked",
            "error": access_decision.reason,
            "your_role": user.role.value,
            "your_department": user.department.value,
            "requested_department": target_dept,
        }
    
    # ... existing dispatch logic ...
```

#### 3. Enhanced Agents
**Location**: `backend/app/agents/*.py`

**Changes**: Each agent must implement resource-specific filtering

**Example - HR Agent**:
```python
def _list_staff(self, action: str, user_role: str, user_dept: str) -> dict:
    # Query staff from database
    query = sb.table("users").select("*")
    
    # Apply role-based filtering
    if user_role == "doctor":
        # Doctors can only see: names, schedules, qualifications
        query = query.select("id, full_name, role, department, employee_id")
        # Filter to own department only
        query = query.eq("department", user_dept)
    elif user_role == "board":
        # Board can see everything including salaries
        pass  # No filtering
    elif user_role == "cmo":
        # CMO can see all staff but not salaries
        query = query.select("id, full_name, role, department, employee_id, created_at")
    
    res = query.execute()
    return self._success({"staff": res.data, "count": len(res.data)})
```

#### 4. Config Agent (Custom Role Creation)
**Location**: `backend/app/agents/config_agent.py`

**New Functionality**: Custom role creation wizard

**Conversation Flow**:
```python
class ConfigAgent(BaseAgent):
    def handle_create_custom_role(self, context: dict, user_id: str) -> dict:
        session_id = context.get("session_id") or str(uuid.uuid4())
        
        if session_id not in _CONFIG_SESSIONS:
            return self._start_role_creation_wizard(session_id)
        
        session = _CONFIG_SESSIONS[session_id]
        stage = session["stage"]
        
        # Route to appropriate stage handler
        if stage == "collect_basic_info":
            return self._handle_basic_info(session_id, session, context["message"])
        elif stage == "collect_department_access":
            return self._handle_department_access(session_id, session, context["message"])
        # ... more stages ...
```

## Data Models

### 1. Custom Roles Table

**Table Name**: `custom_roles`

**Schema**:
```sql
CREATE TABLE custom_roles (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    role_name VARCHAR(100) NOT NULL UNIQUE,
    role_slug VARCHAR(100) NOT NULL UNIQUE,
    role_category VARCHAR(50) NOT NULL CHECK (role_category IN ('clinical', 'administrative', 'support')),
    description TEXT,
    is_active BOOLEAN DEFAULT TRUE,
    is_custom BOOLEAN DEFAULT TRUE,
    access_rules JSONB NOT NULL,
    created_by UUID NOT NULL REFERENCES users(id),
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW(),
    version INTEGER DEFAULT 1,
    
    CONSTRAINT valid_access_rules CHECK (jsonb_typeof(access_rules) = 'object')
);

CREATE INDEX idx_custom_roles_slug ON custom_roles(role_slug);
CREATE INDEX idx_custom_roles_active ON custom_roles(is_active);
CREATE INDEX idx_custom_roles_category ON custom_roles(role_category);
```

**Access Rules JSONB Structure**:
```json
{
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
```

### 2. Users Table Modifications

**Add Columns**:
```sql
ALTER TABLE users ADD COLUMN custom_role_id UUID REFERENCES custom_roles(id);
ALTER TABLE users ADD COLUMN role_type VARCHAR(20) DEFAULT 'standard' CHECK (role_type IN ('standard', 'custom'));

CREATE INDEX idx_users_custom_role ON users(custom_role_id);
CREATE INDEX idx_users_role_type ON users(role_type);
```

### 3. Access Audit Logs Table

**Table Name**: `access_audit_logs`

**Schema**:
```sql
CREATE TABLE access_audit_logs (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    user_id UUID NOT NULL REFERENCES users(id),
    user_role VARCHAR(100) NOT NULL,
    user_department VARCHAR(50) NOT NULL,
    action VARCHAR(50) NOT NULL CHECK (action IN ('access_granted', 'access_denied', 'emergency_override')),
    resource_type VARCHAR(100) NOT NULL,
    resource_id VARCHAR(255),
    target_department VARCHAR(50),
    access_level VARCHAR(20) CHECK (access_level IN ('read', 'write', 'admin')),
    granted BOOLEAN NOT NULL,
    denial_reason TEXT,
    ip_address INET,
    user_agent TEXT,
    timestamp TIMESTAMP DEFAULT NOW(),
    metadata JSONB,
    
    -- Immutable: prevent updates and deletes
    CONSTRAINT no_updates CHECK (false)
);

CREATE INDEX idx_audit_logs_user ON access_audit_logs(user_id, timestamp DESC);
CREATE INDEX idx_audit_logs_timestamp ON access_audit_logs(timestamp DESC);
CREATE INDEX idx_audit_logs_granted ON access_audit_logs(granted);
CREATE INDEX idx_audit_logs_resource ON access_audit_logs(resource_type, resource_id);

-- Prevent updates and deletes
CREATE RULE no_update_audit_logs AS ON UPDATE TO access_audit_logs DO INSTEAD NOTHING;
CREATE RULE no_delete_audit_logs AS ON DELETE TO access_audit_logs DO INSTEAD NOTHING;
```

### 4. Emergency Access Overrides Table

**Table Name**: `emergency_access_overrides`

**Schema**:
```sql
CREATE TABLE emergency_access_overrides (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    granted_to_user_id UUID NOT NULL REFERENCES users(id),
    granted_by_user_id UUID NOT NULL REFERENCES users(id),
    department VARCHAR(50) NOT NULL,
    access_level VARCHAR(20) NOT NULL CHECK (access_level IN ('read', 'write', 'admin')),
    justification TEXT NOT NULL,
    granted_at TIMESTAMP DEFAULT NOW(),
    expires_at TIMESTAMP NOT NULL,
    revoked_at TIMESTAMP,
    revoked_by UUID REFERENCES users(id),
    post_incident_review_completed BOOLEAN DEFAULT FALSE,
    review_notes TEXT,
    
    CONSTRAINT valid_expiry CHECK (expires_at > granted_at),
    CONSTRAINT valid_revocation CHECK (revoked_at IS NULL OR revoked_at >= granted_at)
);

CREATE INDEX idx_emergency_overrides_user ON emergency_access_overrides(granted_to_user_id);
CREATE INDEX idx_emergency_overrides_active ON emergency_access_overrides(granted_to_user_id, expires_at) 
    WHERE revoked_at IS NULL AND expires_at > NOW();
CREATE INDEX idx_emergency_overrides_review ON emergency_access_overrides(post_incident_review_completed) 
    WHERE post_incident_review_completed = FALSE;
```

## API Contracts

### 1. Access Control Engine API

**Module**: `backend/app/core/access_control/engine.py`

```python
from dataclasses import dataclass
from typing import Optional, Dict, List
from enum import Enum

class AccessLevel(Enum):
    NONE = "none"
    READ = "read"
    WRITE = "write"
    ADMIN = "admin"

@dataclass
class AccessDecision:
    granted: bool
    reason: Optional[str] = None
    access_level: AccessLevel = AccessLevel.NONE
    emergency_override: bool = False
    
@dataclass
class AccessRules:
    role_name: str
    role_type: str  # 'standard' or 'custom'
    departments: Dict[str, any]
    clinical_data: Dict[str, any]
    hr_access: Dict[str, any]
    finance_access: Dict[str, any]
    pharmacy_access: Dict[str, any]
    lab_radiology_access: Dict[str, any]
    compliance_access: Dict[str, any]
    admin_access: Dict[str, any]
    special_permissions: Dict[str, any]
    data_sensitivity_max: int
    audit_requirements: Dict[str, any]

class AccessControlEngine:
    def __init__(self):
        self._cache: Dict[str, AccessRules] = {}
        self._cache_ttl = 300  # 5 minutes
        
    def check_access(
        self,
        user: TokenPayload,
        target_department: str,
        action: str,
        resource_type: str = "department_data",
        resource_id: str = None
    ) -> AccessDecision:
        """
        Check if user has access to perform action on resource.
        
        Args:
            user: JWT token payload with role and department
            target_department: Department being accessed
            action: Action being performed (view, modify, prescribe, etc.)
            resource_type: Type of resource (patient_record, staff_data, etc.)
            resource_id: Specific resource ID (optional)
            
        Returns:
            AccessDecision with granted status and reason
        """
        pass
        
    def load_role_rules(self, role: str, custom_role_id: str = None) -> AccessRules:
        """Load access rules for a role from cache or database."""
        pass
        
    def check_emergency_override(self, user_id: str, department: str) -> bool:
        """Check if user has active emergency override for department."""
        pass
```

### 2. Config Agent Custom Role API

**Endpoint**: `/api/config/custom-roles`

**Create Custom Role**:
```python
POST /api/config/custom-roles
Authorization: Bearer <jwt_token>

Request Body:
{
  "role_name": "Physician Assistant",
  "role_category": "clinical",
  "description": "Assist physicians with patient care...",
  "access_rules": {
    // ... complete access rules JSON ...
  }
}

Response (201 Created):
{
  "status": "success",
  "role_id": "uuid",
  "role_slug": "physician_assistant",
  "message": "Custom role created successfully"
}

Response (403 Forbidden):
{
  "status": "error",
  "message": "Only Board or CMO can create custom roles"
}

Response (400 Bad Request):
{
  "status": "error",
  "message": "Invalid access rules",
  "validation_errors": [
    "Clinical role cannot have finance approval permissions",
    "Prescribing requires clinical category"
  ]
}
```

**List Custom Roles**:
```python
GET /api/config/custom-roles
Authorization: Bearer <jwt_token>

Response (200 OK):
{
  "status": "success",
  "roles": [
    {
      "id": "uuid",
      "role_name": "Physician Assistant",
      "role_slug": "physician_assistant",
      "role_category": "clinical",
      "description": "...",
      "is_active": true,
      "created_at": "2026-04-23T10:00:00Z",
      "assigned_users_count": 5
    }
  ]
}
```

### 3. Enhanced Orchestrator Response

**Access Denied Response**:
```python
{
  "path": "blocked",
  "status": "access_denied",
  "error": "Access denied: Doctor role cannot access HR department for staff salary information",
  "your_role": "doctor",
  "your_department": "icu",
  "requested_department": "hr",
  "requested_action": "view_staff_salaries",
  "required_role": "board",
  "help": "Contact your department head or CMO if you need access to this information",
  "timestamp": "2026-04-23T10:00:00Z"
}
```

## Implementation Plan

### Phase 1: Core Infrastructure (Week 1-2)
1. Create database tables (custom_roles, access_audit_logs, emergency_access_overrides)
2. Implement AccessControlEngine class
3. Add role caching mechanism
4. Create access rule evaluation logic
5. Write unit tests for access engine

### Phase 2: Orchestrator Integration (Week 2-3)
1. Modify orchestrator to call access engine before dispatch
2. Handle access denied responses
3. Integrate audit logging
4. Update JWT token to include custom_role_id
5. Test orchestrator access checks

### Phase 3: Agent Updates (Week 3-4)
1. Update HR Agent with role-based filtering
2. Update Finance Agent with role-based filtering
3. Update Pharmacy Agent with prescribing checks
4. Update Clinical Agents with patient assignment checks
5. Test each agent's permission enforcement

### Phase 4: Custom Role Creation (Week 4-5)
1. Implement Config Agent custom role wizard
2. Create role validation logic
3. Build role creation API endpoints
4. Test custom role creation flow
5. Document custom role configuration

### Phase 5: HR Agent Integration (Week 5-6)
1. Update HR Agent to support custom role assignment
2. Display custom role access summary during onboarding
3. Test custom role assignment flow
4. Update user onboarding documentation

### Phase 6: Emergency Overrides (Week 6)
1. Implement emergency override grant/revoke logic
2. Add post-incident review workflow
3. Create automated alerts for override usage
4. Test emergency override scenarios

### Phase 7: Testing & Documentation (Week 7-8)
1. End-to-end testing of all access scenarios
2. Performance testing with 50 custom roles
3. Security audit of access control logic
4. Write user documentation
5. Create admin guide for custom roles

## Security Considerations

### 1. Defense in Depth
- **Layer 1**: JWT validation at API gateway
- **Layer 2**: Access checks in orchestrator
- **Layer 3**: Resource filtering in agents
- **Layer 4**: Row-Level Security in database

### 2. Principle of Least Privilege
- Default deny all access
- Explicit grants only
- Regular access reviews
- Automatic expiration of temporary access

### 3. Audit Trail
- All access attempts logged (granted and denied)
- Immutable audit logs
- 7-year retention for HIPAA compliance
- Automated anomaly detection

### 4. Emergency Override Safeguards
- Mandatory justification required
- Automatic expiration after 24 hours
- Post-incident review required
- Alerts for frequent override usage

### 5. Custom Role Validation
- Prevent privilege escalation
- Enforce separation of duties
- Validate against compliance rules
- Board/CMO approval required

## Performance Optimization

### 1. Caching Strategy
```python
# Cache access rules in memory
_ROLE_CACHE: Dict[str, AccessRules] = {}
_CACHE_TTL = 300  # 5 minutes

def load_role_rules(role: str, custom_role_id: str = None) -> AccessRules:
    cache_key = f"{role}:{custom_role_id or 'standard'}"
    
    if cache_key in _ROLE_CACHE:
        cached_rules, cached_at = _ROLE_CACHE[cache_key]
        if time.time() - cached_at < _CACHE_TTL:
            return cached_rules
    
    # Load from database
    rules = _load_from_db(role, custom_role_id)
    _ROLE_CACHE[cache_key] = (rules, time.time())
    return rules
```

### 2. Database Indexes
- Index on `users.custom_role_id` for fast role lookup
- Index on `access_audit_logs.timestamp` for audit queries
- Index on `emergency_access_overrides.granted_to_user_id` for override checks
- Composite index on `(user_id, timestamp)` for user audit history

### 3. Async Audit Logging
```python
# Don't block request processing for audit logging
async def log_access_attempt(user, department, decision):
    # Fire and forget
    asyncio.create_task(_write_audit_log(user, department, decision))
```

### 4. Query Optimization
- Use `SELECT` with specific columns instead of `SELECT *`
- Batch load custom roles on startup
- Use connection pooling for database access

## Testing Strategy

### 1. Unit Tests
- Test access engine with all role combinations
- Test custom role validation logic
- Test emergency override expiration
- Test audit log immutability

### 2. Integration Tests
- Test orchestrator access checks
- Test agent filtering logic
- Test custom role creation flow
- Test HR agent role assignment

### 3. End-to-End Tests
- Test doctor querying nurse availability (should succeed)
- Test nurse querying staff salaries (should fail)
- Test board viewing financial data (should succeed)
- Test custom role with mixed permissions

### 4. Performance Tests
- Load test with 10,000 concurrent access checks
- Stress test with 50 custom roles
- Measure cache hit rate
- Measure audit log write throughput

### 5. Security Tests
- Attempt privilege escalation via custom roles
- Attempt to bypass access checks
- Attempt to modify audit logs
- Attempt to extend emergency overrides

## Rollout Plan

### Phase 1: Development Environment
- Deploy to dev environment
- Test with synthetic data
- Validate all access scenarios
- Fix bugs and performance issues

### Phase 2: Staging Environment
- Deploy to staging with production-like data
- Conduct security audit
- Performance testing with realistic load
- User acceptance testing

### Phase 3: Production Rollout (Gradual)
- **Week 1**: Enable for Board and CMO only
- **Week 2**: Enable for Department Heads
- **Week 3**: Enable for Doctors and Nurses
- **Week 4**: Enable for all users
- **Week 5**: Enable custom role creation

### Phase 4: Monitoring & Optimization
- Monitor access denial rates
- Monitor performance metrics
- Collect user feedback
- Optimize based on usage patterns

## Monitoring & Alerting

### Metrics to Track
- Access check latency (p50, p95, p99)
- Access denial rate by role
- Custom role creation rate
- Emergency override usage frequency
- Audit log write throughput

### Alerts
- Access check latency > 100ms
- Access denial rate > 10% for any role
- Emergency override granted (immediate notification)
- Failed access attempts > 5 in 1 minute (potential attack)
- Audit log write failures

## Conclusion

This design provides a comprehensive, secure, and performant RBAC system that:
- Enforces role-based access at multiple layers
- Supports hospital-specific custom roles
- Maintains complete audit trail for compliance
- Handles emergency scenarios with safeguards
- Scales to thousands of users and 50+ custom roles

The implementation follows security best practices, HIPAA compliance requirements, and provides a foundation for future enhancements like attribute-based access control (ABAC) and dynamic policy evaluation.
