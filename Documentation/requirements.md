# Requirements: Role-Based Access Control (RBAC) System

## Feature Overview

Implement a comprehensive Role-Based Access Control (RBAC) system that enforces granular access permissions across all hospital departments and resources. The system must support both predefined roles (Board, CMO, Dept Head, Doctor, Nurse, Admin) and hospital-defined custom roles with configurable access rules.

## Business Requirements

### BR-1: Role-Based Access Enforcement
**Priority**: Critical  
**Description**: The system must enforce access controls based on user roles, ensuring users can only access resources appropriate for their position.

**Acceptance Criteria**:
- Users with Doctor role can query staff availability in their department
- Users with Nurse role can view medication schedules for assigned patients only
- Users with Board role can access HR and Finance data
- Users with CMO role can access all clinical departments but not HR hiring/firing
- Access denied responses must be clear and informative

**User Stories**:
- As a Doctor, I want to see how many nurses are available in my department so I can coordinate patient care
- As a Nurse, I want to view medication schedules for my assigned patients so I can administer medications on time
- As a Board Member, I want to view payroll costs so I can make budget decisions
- As a CMO, I want to see all critical patients across departments so I can ensure quality of care

### BR-2: Custom Role Creation
**Priority**: High  
**Description**: Hospital administrators (Board/CMO) must be able to create custom roles with granular access permissions tailored to their organizational structure.

**Acceptance Criteria**:
- Config Agent guides users through custom role creation with structured questionnaire
- Custom roles can define access for each department and resource type
- Custom roles are validated for compliance and security before activation
- Custom roles can be assigned during staff onboarding via HR Agent
- Custom roles can be modified or deactivated by Board/CMO

**User Stories**:
- As a Board Member, I want to create a "Physician Assistant" role with supervised prescribing privileges
- As a CMO, I want to create a "Medical Technician" role with lab equipment access but no patient record access
- As a Board Member, I want to modify an existing custom role's access rules when responsibilities change

### BR-3: Department-Based Access Control
**Priority**: Critical  
**Description**: Access to department-specific data must be controlled based on user's primary department and cross-department permissions.

**Acceptance Criteria**:
- Users can access their primary department's data by default
- Cross-department access requires explicit permission
- CMO and Board have cross-department visibility
- Department Heads can view limited data from other departments for coordination
- Patient transfers grant temporary cross-department access to treating physicians

**User Stories**:
- As an ICU Doctor, I want to see bed availability in Surgery department so I can coordinate patient transfers
- As an ER Dept Head, I want to view on-call staff in ICU so I can request consultations
- As a CMO, I want to see all department metrics so I can identify resource allocation issues

### BR-4: Resource-Specific Permissions
**Priority**: High  
**Description**: Fine-grained permissions must be enforced for specific resources (patient records, staff data, financial data, medications, etc.).

**Acceptance Criteria**:
- Patient medical records accessible only to assigned care team
- Staff salary information accessible only to Board and HR
- Medication prescribing restricted to licensed physicians
- Financial approval requires Board authorization
- Audit logs accessible only to Board and Compliance staff

**User Stories**:
- As a Doctor, I want to prescribe medications for my patients but not see pharmacy inventory costs
- As a Nurse, I want to view medication orders for my patients but not prescribe new medications
- As an Admin, I want to view staff schedules but not salary information

### BR-5: Emergency Access Override
**Priority**: High  
**Description**: In critical situations, authorized users must be able to grant temporary elevated access with full audit trail.

**Acceptance Criteria**:
- CMO can grant emergency access to any clinical staff
- Dept Head can grant emergency access within own department
- All emergency overrides are logged with justification
- Emergency access expires after 24 hours or manual revocation
- Post-incident review required for all emergency overrides

**User Stories**:
- As a CMO, I want to grant an ER doctor temporary ICU access during a mass casualty event
- As an ICU Dept Head, I want to grant a covering physician access to all ICU patients during night shift
- As a Compliance Officer, I want to review all emergency access grants to ensure appropriate use

### BR-6: Audit Trail and Compliance
**Priority**: Critical  
**Description**: All access attempts, grants, and denials must be logged for compliance and security auditing.

**Acceptance Criteria**:
- All access to sensitive data is logged with timestamp, user, resource, and action
- Failed access attempts are logged and monitored
- Audit logs are immutable and retained for 7 years (HIPAA compliance)
- Board and Compliance staff can query audit logs
- Automated alerts for suspicious access patterns

**User Stories**:
- As a Compliance Officer, I want to see all access attempts to patient records so I can identify unauthorized access
- As a Board Member, I want to review who accessed financial data so I can ensure data security
- As a Security Admin, I want to be alerted when multiple failed access attempts occur

## Functional Requirements

### FR-1: Orchestrator Access Checks
**Description**: The orchestrator must validate user permissions before routing requests to agents.

**Requirements**:
- Check user role and department from JWT token
- Validate access to target department before dispatching
- Apply custom role access rules if user has custom role
- Return clear error message for access denied scenarios
- Log all access checks for audit trail

### FR-2: Agent-Level Permission Enforcement
**Description**: Each agent must enforce resource-specific permissions within its domain.

**Requirements**:
- HR Agent: Filter staff data based on requester's role and department
- Finance Agent: Restrict financial data based on role hierarchy
- Pharmacy Agent: Enforce prescribing permissions and controlled substance rules
- ICU/ER/Surgery Agents: Restrict patient data to assigned care team
- Lab/Radiology Agents: Enforce test ordering and result viewing permissions

### FR-3: Custom Role Storage and Retrieval
**Description**: Custom roles must be stored in database with complete access rule definitions.

**Requirements**:
- Store custom role metadata (name, description, category)
- Store granular access rules for each department and resource
- Support role activation/deactivation
- Support role modification with version history
- Retrieve custom role rules efficiently during access checks

### FR-4: Config Agent Role Creation Wizard
**Description**: Config Agent must guide users through custom role creation with validation.

**Requirements**:
- Present structured questionnaire for role definition
- Validate role configuration for compliance and security
- Provide smart defaults based on role category
- Show access summary before final confirmation
- Store custom role in database upon approval

### FR-5: HR Agent Custom Role Assignment
**Description**: HR Agent must support assigning custom roles during staff onboarding.

**Requirements**:
- Display available custom roles during role selection
- Show custom role access summary before assignment
- Store custom role assignment in user record
- Apply custom role permissions immediately upon assignment

### FR-6: Access Rule Evaluation Engine
**Description**: Centralized engine to evaluate access permissions based on role and context.

**Requirements**:
- Evaluate standard role permissions
- Evaluate custom role permissions
- Handle multi-department access rules
- Support emergency override checks
- Cache frequently accessed rules for performance

## Non-Functional Requirements

### NFR-1: Performance
- Access checks must complete in <50ms
- Custom role retrieval must be cached
- Database queries must use indexes on role and department fields
- Access rule evaluation must not block request processing

### NFR-2: Security
- All access checks must be server-side (never trust client)
- JWT tokens must include role and department claims
- Custom role definitions must be validated before storage
- Audit logs must be write-only (no deletion or modification)

### NFR-3: Scalability
- System must support up to 50 custom roles per hospital
- Access rule evaluation must scale to 10,000+ users
- Audit log storage must handle 1M+ entries per month

### NFR-4: Usability
- Access denied messages must be clear and actionable
- Custom role creation wizard must be intuitive
- Role assignment during onboarding must be seamless

### NFR-5: Compliance
- HIPAA minimum necessary standard must be enforced
- Audit logs must meet HIPAA retention requirements (7 years)
- Access controls must support separation of duties
- Emergency overrides must require post-incident review

## Data Requirements

### DR-1: Custom Roles Table
**Table**: `custom_roles`

**Columns**:
- `id` (UUID, primary key)
- `role_name` (string, unique)
- `role_slug` (string, unique, indexed)
- `role_category` (enum: clinical, administrative, support)
- `description` (text)
- `is_active` (boolean, default true)
- `is_custom` (boolean, default true)
- `access_rules` (JSONB, contains granular permissions)
- `created_by` (UUID, foreign key to users)
- `created_at` (timestamp)
- `updated_at` (timestamp)
- `version` (integer, for tracking modifications)

### DR-2: User Role Assignment
**Modification to `users` table**:
- `role` field must support both standard and custom role slugs
- Add `custom_role_id` (UUID, nullable, foreign key to custom_roles)
- Add `role_type` (enum: standard, custom)

### DR-3: Access Audit Logs
**Table**: `access_audit_logs`

**Columns**:
- `id` (UUID, primary key)
- `user_id` (UUID, foreign key to users)
- `user_role` (string)
- `action` (string: access_granted, access_denied, emergency_override)
- `resource_type` (string: department, patient_record, staff_data, etc.)
- `resource_id` (string, nullable)
- `department` (string)
- `access_level` (string: read, write, admin)
- `granted` (boolean)
- `denial_reason` (string, nullable)
- `ip_address` (string)
- `timestamp` (timestamp, indexed)
- `metadata` (JSONB, additional context)

### DR-4: Emergency Access Overrides
**Table**: `emergency_access_overrides`

**Columns**:
- `id` (UUID, primary key)
- `granted_to_user_id` (UUID, foreign key to users)
- `granted_by_user_id` (UUID, foreign key to users)
- `department` (string)
- `access_level` (string)
- `justification` (text, required)
- `granted_at` (timestamp)
- `expires_at` (timestamp)
- `revoked_at` (timestamp, nullable)
- `revoked_by` (UUID, nullable)
- `post_incident_review_completed` (boolean, default false)

## Integration Requirements

### IR-1: JWT Token Enhancement
- JWT tokens must include `role_type` (standard/custom)
- JWT tokens must include `custom_role_id` if applicable
- JWT tokens must include `allowed_departments` array
- JWT tokens must include `restricted_departments` array

### IR-2: Orchestrator Integration
- Orchestrator must call access evaluation engine before dispatching
- Orchestrator must handle access denied responses gracefully
- Orchestrator must log all access checks to audit table

### IR-3: Agent Integration
- All agents must implement resource-specific permission checks
- Agents must filter response data based on requester's permissions
- Agents must return standardized access denied responses

### IR-4: Config Agent Integration
- Config Agent must implement custom role creation wizard
- Config Agent must validate custom role definitions
- Config Agent must store custom roles in database

### IR-5: HR Agent Integration
- HR Agent must support custom role assignment
- HR Agent must display custom role access summary
- HR Agent must validate role assignment permissions

## Success Metrics

### SM-1: Access Control Effectiveness
- 100% of access attempts are validated before processing
- 0 unauthorized access incidents per month
- <1% false positive access denials (legitimate requests blocked)

### SM-2: Custom Role Adoption
- 80% of hospitals create at least 1 custom role within 3 months
- Average of 3-5 custom roles per hospital
- 90% of custom role creation attempts succeed without errors

### SM-3: Performance
- 95th percentile access check latency <50ms
- 99th percentile access check latency <100ms
- No performance degradation with 50 custom roles

### SM-4: Compliance
- 100% of access attempts logged to audit table
- 0 audit log gaps or missing entries
- 100% of emergency overrides have post-incident review within 48 hours

## Out of Scope

The following are explicitly out of scope for this feature:

1. **Attribute-Based Access Control (ABAC)**: Dynamic access based on attributes like time of day, location, or patient condition
2. **Multi-Factor Authentication (MFA)**: Additional authentication beyond JWT tokens
3. **Role Hierarchy**: Automatic inheritance of permissions from parent roles
4. **Temporary Role Assignment**: Time-limited role changes (except emergency overrides)
5. **External Identity Providers**: Integration with LDAP, Active Directory, or SAML
6. **Fine-Grained Field-Level Permissions**: Hiding specific fields within records (row-level only)
7. **Delegation**: Users granting their permissions to other users
8. **Role-Based UI Customization**: Showing/hiding UI elements based on role

## Dependencies

### External Dependencies
- Supabase PostgreSQL database for role and audit storage
- JWT library for token validation and claims extraction
- Existing user authentication system

### Internal Dependencies
- Orchestrator must be updated to support access checks
- All agents must be updated to enforce permissions
- Config Agent must be implemented or enhanced
- HR Agent must support custom role assignment
- Database schema must be migrated to add new tables

## Risks and Mitigations

### Risk 1: Performance Impact
**Risk**: Access checks on every request may slow down system  
**Mitigation**: Cache custom role rules in memory, use database indexes, optimize query patterns

### Risk 2: Complex Custom Roles
**Risk**: Users may create overly complex or conflicting custom roles  
**Mitigation**: Validation rules in Config Agent, smart defaults, access summary preview

### Risk 3: Migration Complexity
**Risk**: Existing users need to be migrated to new role system  
**Mitigation**: Backward compatibility with standard roles, gradual rollout, migration scripts

### Risk 4: Audit Log Volume
**Risk**: High-traffic systems may generate millions of audit logs  
**Mitigation**: Efficient database schema, log rotation, archival strategy

### Risk 5: Emergency Override Abuse
**Risk**: Users may abuse emergency override for convenience  
**Mitigation**: Mandatory justification, post-incident review, automated alerts for frequent use

## Assumptions

1. All users have a single primary role (no multi-role assignment)
2. Custom roles are hospital-wide (not department-specific)
3. Access rules are evaluated synchronously (no async approval workflows)
4. Emergency overrides are granted manually (no automated triggers)
5. Audit logs are stored in same database as application data
6. JWT tokens are refreshed when role changes occur
7. Custom role modifications affect all users with that role immediately

## Glossary

- **RBAC**: Role-Based Access Control - access control based on user roles
- **ABAC**: Attribute-Based Access Control - access control based on dynamic attributes
- **JWT**: JSON Web Token - authentication token containing user claims
- **RLS**: Row-Level Security - database-level access control
- **HIPAA**: Health Insurance Portability and Accountability Act - US healthcare privacy law
- **Emergency Override**: Temporary elevated access granted in critical situations
- **Custom Role**: Hospital-defined role with configurable access permissions
- **Standard Role**: Predefined system role (Board, CMO, Dept Head, Doctor, Nurse, Admin)
- **Access Rule**: Permission definition for a specific resource or action
- **Audit Trail**: Immutable log of all access attempts and grants
