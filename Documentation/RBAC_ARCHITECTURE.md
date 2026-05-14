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
