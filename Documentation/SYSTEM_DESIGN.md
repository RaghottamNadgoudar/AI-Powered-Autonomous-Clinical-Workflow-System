# 🏥 Agentic AI-Orchestrated Autonomous Clinical Workflow System
## System Design & Tech Stack

---

## 1. Executive Summary

A **modular, AI-first hospital operating system** that replaces fragmented, siloed workflows with a centralized agentic intelligence layer. Hospitals can deploy one module and scale incrementally — from a 20-bed clinic to a 2,000-bed multi-campus network — while AI agents autonomously manage clinical operations, resource allocation, compliance, and staff workflows.

---

## 2. Core Design Principles

| Principle | Implementation |
|---|---|
| **AI Cost Optimization** | Dual-model routing: cheap fast model for triage, expensive model only for complex reasoning |
| **Modular Deployment** | Each module is a standalone service — hospitals pay only for what they install |
| **Zero-Trust Security** | Every request is authenticated, scoped, and audit-logged regardless of source |
| **Full Automation** | AI agents replace manual coordination loops (bed allocation, scheduling, escalations) |
| **Explainability** | Every AI decision is stored in an immutable audit trail with reasoning chains |

---

## 3. Dual-Tier Query Architecture (Cost & Latency Optimization Core)

This is the central optimization mechanism for data queries. **95%+ of hospital queries are simple** and should be resolved with ultra-low latency, while complex reporting requires high-reasoning models.

```
┌─────────────────────────────────────────────────────────────┐
│                    INCOMING REQUEST                          │
└──────────────────────┬──────────────────────────────────────┘
                       │
                       ▼
         ┌─────────────────────────┐
         │       Query Agent       │
         └──────────┬──────────────┘
                    │
         ┌──────────┴──────────────────────────────────┐
         │                                             │
         ▼                                             ▼
  ┌─────────────┐                           ┌──────────────────────┐
  │   TIER 1    │                           │       TIER 2         │
  │ (Fast MCP)  │                           │  (SQL Fallback)      │
  │             │                           │                      │
  │ - Status Q  │                           │ - Complex joins      │
  │ - Metrics   │                           │ - Multi-dept coord   │
  │ - Lookups   │                           │ - Analytical reports │
  └──────┬──────┘                           └──────────┬───────────┘
         │                                             │
         ▼                                             ▼
  ┌─────────────┐                           ┌──────────────────────┐
  │Supabase Edge│                           │   DeepSeek-R1 LLM    │
  │  Function   │                           │  + Supabase SDK      │
  └─────────────┘                           └──────────────────────┘
```

### Architectural Tiers

| Tier | Engine/Model | Use Cases | Latency Profile |
|---|---|---|---|
| **Tier 1 (MCP)** | Supabase Edge Function via MCP | Immediate metric lookups, simple table filters | Ultra-fast (< 500ms) |
| **Tier 2 (Fallback)** | DeepSeek-R1 / Gemini Flash | Complex SQL generation, multi-table joins | Slower (2-10s) |
| **Formatting** | Gemini Flash Lite | Deterministic JSON formatting of final results | Extremely fast |

### Optimization Tactics

1. **Schema Introspection** — The system actively pulls table definitions, enums, and nullability to provide precise context to the LLM, reducing hallucinations.
2. **Zero-Trust RBAC Enforcement** — Access rules are enforced at the agent level (`_get_accessible_tables`); the LLM never sees tables the user is not authorized to query.
3. **Double-LLM Avoidance** — If an MCP execution fails, the SQL query generated during Tier 1 is reused in Tier 2 to prevent redundant reasoning overhead.
4. **Result Grounding** — Result arrays and `COUNT(*)` boolean derivatives are structurally validated before being returned to the user.
5. **Thread-Safe Dispatch** — Agents operate within a synchronous FASTAPI thread pool using `run_in_executor` to decouple from the async I/O loop.

---

## 4. Full System Architecture

```
╔══════════════════════════════════════════════════════════════════════════╗
║                          CLIENT LAYER                                     ║
║  Web Portal  │  Mobile App  │  Nurse Station  │  EHR Native Plugin       ║
╚══════════════════════════════════════════════════════════════════════════╝
                              │  HTTPS / WebSocket
╔══════════════════════════════════════════════════════════════════════════╗
║                        API GATEWAY LAYER                                  ║
║   Kong / AWS API Gateway   │  Rate Limiting  │  JWT Validation            ║
║   GraphQL Federated Schema │  CORS / DDoS Shield │ Load Balancer          ║
╚══════════════════════════════════════════════════════════════════════════╝
                              │
╔══════════════════════════════════════════════════════════════════════════╗
║                    CORE ORCHESTRATION ENGINE                               ║
║                                                                           ║
║  ┌─────────────────┐    ┌──────────────────┐    ┌─────────────────────┐  ║
║  │  Lightweight    │───▶│  Intent Router   │───▶│  Main Orchestrator  │  ║
║  │  Auth Service   │    │  (LLM Tier 1)    │    │  (LLM Tier 2/3)     │  ║
║  └─────────────────┘    └──────────────────┘    └─────────────────────┘  ║
║                                  │                         │              ║
║                    ┌─────────────┘                         │              ║
║                    ▼                                        ▼              ║
║          ┌──────────────────┐                  ┌────────────────────────┐ ║
║          │  Rule Engine /   │                  │  Agent Dispatcher      │ ║
║          │  Cached Queries  │                  │  (selects dept agent)  │ ║
║          └──────────────────┘                  └────────────────────────┘ ║
╚══════════════════════════════════════════════════════════════════════════╝
                              │
╔══════════════════════════════════════════════════════════════════════════╗
║                    DEPARTMENTAL AGENT LAYER (Modules)                     ║
║                                                                           ║
║  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────────┐  ║
║  │ Dynamic  │ │ Dynamic  │ │ Dynamic  │ │ Dynamic  │ │ Dynamic      │  ║
║  │ Dept     │ │ Dept     │ │ Dept     │ │ Dept     │ │ Dept         │  ║
║  │ Agent    │ │ Agent    │ │ Agent    │ │ Agent    │ │ Agent        │  ║
║  └──────────┘ └──────────┘ └──────────┘ └──────────┘ └──────────────┘  ║
║  All departments (ICU, ER, Pharmacy, etc.) are loaded dynamically from    ║
║  the database at startup. There are NO hardcoded department agents.       ║
╚══════════════════════════════════════════════════════════════════════════╝
                              │
╔══════════════════════════════════════════════════════════════════════════╗
║                      INTELLIGENCE SERVICES LAYER                          ║
║                                                                           ║
║  ┌────────────────────┐  ┌──────────────────────┐  ┌──────────────────┐ ║
║  │  Clinical KPI &    │  │  Semantic Cache       │  │  Predictive Risk │ ║
║  │  Analytics Engine  │  │  (Redis + Embeddings) │  │  Scoring Engine  │ ║
║  └────────────────────┘  └──────────────────────┘  └──────────────────┘ ║
║  ┌────────────────────┐  ┌──────────────────────┐  ┌──────────────────┐ ║
║  │  Staff Credential  │  │  Resource Allocation  │  │  NLP Document    │ ║
║  │  & Portfolio Mgr   │  │  Optimizer (LP/ML)    │  │  Processing      │ ║
║  └────────────────────┘  └──────────────────────┘  └──────────────────┘ ║
╚══════════════════════════════════════════════════════════════════════════╝
                              │
╔══════════════════════════════════════════════════════════════════════════╗
║                      DATA & SECURITY LAYER                                ║
║                                                                           ║
║  ┌──────────────────┐  ┌──────────────────┐  ┌────────────────────────┐ ║
║  │  Scoped Clinical │  │  Immutable Audit │  │  Identity & RBAC       │ ║
║  │  Data Access     │  │  Log (append-    │  │  (Keycloak / Auth0)    │ ║
║  │  Middleware      │  │  only ledger)    │  │  Hierarchical Perms    │ ║
║  └──────────────────┘  └──────────────────┘  └────────────────────────┘ ║
║                                                                           ║
║  ┌──────────────────────────────────────────────────────────────────┐    ║
║  │                  EHR INTEGRATION ADAPTERS                         │    ║
║  │   Epic FHIR  │  Cerner FHIR  │  HL7 v2  │  Custom CSV Import    │    ║
║  └──────────────────────────────────────────────────────────────────┘    ║
╚══════════════════════════════════════════════════════════════════════════╝
                              │
╔══════════════════════════════════════════════════════════════════════════╗
║                       PERSISTENCE LAYER                                   ║
║                                                                           ║
║  PostgreSQL (primary)  │  MongoDB (docs/notes)  │  Redis (cache/KPI)    ║
║  MinIO (DICOM/files)   │  TimescaleDB (metrics) │  Weaviate (vectors)   ║
╚══════════════════════════════════════════════════════════════════════════╝
```

---

## 4.1 Fully Dynamic Architecture

The system operates on a **100% dynamic architecture** with no hardcoded departments. This ensures true multi-tenancy and simplified maintenance.

### System Agents (Always Present)
1. **db** - Database agent creation wizard
2. **config** - System configuration wizard
3. **query** - Universal data query agent (handles ALL department data with dynamic RBAC)
4. **hr** - Staff creation wizard (conversational flow)

### Dynamic Department Agents (Loaded from DB)
- All hospital departments (ICU, ER, Pharmacy, Surgery, Finance, Custom) are loaded from the `departments` table at startup.
- A single `DynamicDeptAgent` class handles department-specific logic for any department.
- The `QueryAgent` routes and handles all data queries seamlessly, using schema introspection and database-driven RBAC to ensure users only see data they are authorized to access.

---

## 5. Module Catalog (Modular Deployment Design)

Each module is an **independently deployable microservice** with its own database schema, API contract, and agent. Hospitals choose what they need.

### Module 1 — Core Platform (Required)
- Identity & Auth (Keycloak / Auth0)
- Hierarchical Governance Graph
- Lightweight Router LLM
- API Gateway
- Audit Logger (immutable)
- Base Web Portal

### Module 2 — Clinical Operations
- ICU Agent (bed management, ventilator allocation, escalation alerts)
- ER Triage Agent (patient prioritization using NEWS2 score + AI)
- Surgery Scheduler Agent (OR time optimization, equipment prep)
- Clinical Risk Scoring (SEPSIS alert, fall risk, readmission prediction)

### Module 3 — Patient Management
- EHR Integration (Epic / Cerner FHIR adapters)
- Patient Timeline & History
- Scoped Clinical Data Access Layer
- Discharge Planning Automator

### Module 4 — Pharmacy & Supply Chain
- Medication Order Validation Agent
- Drug Interaction Checker (rule-based + LLM)
- Inventory Optimizer (reorder point automation)
- Cold Chain Monitoring

### Module 5 — Radiology & Diagnostics
- DICOM Viewer Integration
- AI-Assisted Radiology Triage (routing urgent scans)
- Lab Result Interpreter Agent
- PACS Integration Adapter

### Module 6 — HR & Staff Management
- Staff Credential & Portfolio Engine
- Shift Scheduling Optimizer
- License Expiry Alerts
- Automated Resume/CV Export
- Competency Tracker

### Module 7 — Finance & Admin
- Billing Cycle Automation
- Insurance Claim Processing Agent
- Operating Cost Analytics
- Budget Variance Alerts

### Module 8 — Compliance & Reporting
- HIPAA / NABH / JCI Compliance Monitor
- Regulatory Report Generator (AI-drafted)
- Incident Classification & Root Cause Analysis
- Quality Metrics Tracker (mortality rate, infection rates)

### Module 9 — Multi-Hospital Management (Enterprise)
- Cross-facility Resource Sharing Agent
- Centralized Command Dashboard
- Inter-hospital Patient Transfer Coordination
- Benchmarking & Comparative Analytics

---

## 6. Tech Stack

### Backend Services

| Layer | Technology | Rationale |
|---|---|---|
| **Primary API** | FastAPI (Python) | Async support, OpenAPI docs auto-generated, great AI/ML library ecosystem |
| **Agent Microservices** | Node.js (Express) or FastAPI | Stateless, horizontally scalable |
| **Workflow Orchestration** | Temporal.io | Durable, retry-safe workflow execution for multi-step clinical processes |
| **Message Bus** | Apache Kafka | High-throughput event streaming (vitals, alerts, audit logs) |
| **GraphQL Federation** | Apollo Federation 2 | Unified schema across all microservices |
| **Background Jobs** | Celery + Redis | Batch LLM calls, report generation, nightly KPI computation |

### AI / LLM Stack

| Component | Technology | Notes |
|---|---|---|
| **LLM Abstraction** | LiteLLM or LangChain | Swap models without code changes; unified interface |
| **Intent Routing** | Custom classifier + Gemini Flash 2.0 | Fine-tuned on hospital domain intents |
| **Orchestrator LLM** | Claude Sonnet 4.x / GPT-4o | Operational complexity tasks |
| **Reasoning LLM** | Claude Opus / GPT-o1 / Gemini Ultra | Complex clinical reasoning, triggered by guardrails |
| **Local (PHI-safe)** | Llama 3.1 8B via Ollama (self-hosted) | On-prem alternative for sensitive data |
| **Embeddings** | text-embedding-3-small (OpenAI) or Nomic | Semantic cache, document search |
| **Vector Store** | Weaviate | Clinical knowledge retrieval, similar case lookup |
| **Semantic Cache** | Redis + Weaviate | Deduplication of repeat queries, massive cost savings |
| **Agent Framework** | LangGraph or CrewAI | Stateful multi-agent coordination |

### Frontend

| Component | Technology | Notes |
|---|---|---|
| **Web Portal** | Next.js 14 (App Router) | SEO, SSR for dashboards, real-time via Server Actions |
| **UI Components** | shadcn/ui + Radix | Accessible, headless components |
| **Charts / Analytics** | Recharts + D3.js | Clinical KPI dashboards |
| **Real-time** | Socket.io / Server-Sent Events | Live alerts, bed status, vital sign monitoring |
| **State Mgmt** | Zustand + React Query | Lightweight, fast |
| **Mobile** | React Native (Expo) | Nurse/doctor mobile app |

### Data Storage

| Database | Use Case | Why |
|---|---|---|
| **PostgreSQL** | Core relational data (patients, staff, schedules) | ACID compliance, HIPAA-friendly |
| **MongoDB** | Clinical notes, unstructured documents | Flexible schema |
| **Redis** | KPI cache, session store, job queue | Sub-millisecond reads |
| **TimescaleDB** | Time-series vitals, monitoring metrics | Efficient temporal queries |
| **Weaviate** | Vector embeddings for semantic search | Clinical similarity search |
| **MinIO** | DICOM images, PDF reports, file attachments | S3-compatible, on-prem capable |

### Infrastructure & Security

| Component | Technology | Notes |
|---|---|---|
| **Container** | Docker + Kubernetes (K8s) | Per-module pod isolation |
| **Service Mesh** | Istio | mTLS between services, traffic policies |
| **API Gateway** | Kong Gateway | Rate limiting, auth enforcement, plugin ecosystem |
| **CI/CD** | GitHub Actions + ArgoCD | GitOps-based deployments |
| **Observability** | Grafana + Prometheus + Loki | Metrics, logs, tracing (OpenTelemetry) |
| **Secrets Mgmt** | HashiCorp Vault | Encrypted secrets, dynamic DB credentials |
| **Encryption** | AES-256 at rest, TLS 1.3 in transit | PHI compliance |
| **Identity** | Keycloak (self-hosted) / Auth0 | SAML, OIDC, RBAC, MFA |
| **Cloud** | AWS / Azure / GCP (multi-cloud) | Region-local nodes for latency + compliance |
| **On-Prem Option** | K3s (lightweight K8s) + Ollama | Air-gapped hospital deployment |

---

## 7. Data Security Architecture

### Zero-Trust Model

```
Every Request Path:
  1. mTLS between all services (Istio)
  2. JWT validation at Gateway + re-validation at each service
  3. RBAC scope check in Scoped Clinical Data Access Layer
  4. PHI anonymization before LLM context injection
  5. Action logged to immutable audit ledger (append-only, tamper-proof)
  6. Encryption at field-level for high-sensitivity data (SSN, diagnosis)
```

### Hierarchical Access Control

```
Board / CMO       → View aggregate metrics only (anonymized)
              │
Department Head   → View dept-level data (department-scoped)
              │
Doctor            → View own patients' full records
              │
Nurse             → View assigned patients (vitals, orders only)
              │
Admin Staff       → View scheduling, billing (no clinical data)
```

### HIPAA / NABH Compliance Controls

- **PHI Field Encryption**: Diagnosis, SSN, contact info encrypted at column level (PostgreSQL pgcrypto)
- **De-identification Pipeline**: Before any LLM call, patient data goes through a de-identification step (remove names, DOB, MRN, addresses)
- **Data Residency**: All PHI stays within hospital's jurisdiction; only de-identified data may cross boundaries
- **Audit Log**: Apache Kafka → immutable ledger (QLDB / Kafka Log Compaction off) with cryptographic hash chaining
- **Consent Management**: Explicit patient consent tracked per data-use policy
- **Breach Detection**: ML anomaly detection on access patterns (UEBA)

---

## 8. Clinical Automation Flows

### 8.1 — ER Triage Automation

```
Patient arrives → Vitals captured (IoT sensor / manual entry)
      ↓
Lightweight LLM computes NEWS2 score + chief complaint intent
      ↓
If HIGH acuity → Escalate to ER Agent (Operational LLM)
If LOW acuity  → Route to waiting queue + nurse notification
      ↓
ER Agent assigns bed, notifies doctor, prepares intake forms
      ↓
Orchestrator alerts ICU if deterioration predicted
```

### 8.2 — OR Scheduling Automation

```
Surgery request received (doctor)
      ↓
Surgery Agent checks: OR availability, surgeon schedule,
equipment status, anesthesiologist, blood bank reserve
      ↓
Constraint Satisfaction Solver (+ LLM for preference reasoning)
generates optimal scheduled slot
      ↓
Notifications sent to all stakeholders
      ↓
Day-before checklist auto-generated and dispatched
```

### 8.3 — Medication Safety Automation

```
Doctor writes order (NLP parsed from text or EHR input)
      ↓
Pharmacy Agent checks:
  - Drug-drug interactions (rule database)
  - Allergy history (patient record)
  - Dosage appropriateness for weight/age (Lightweight LLM)
      ↓
If CONFLICT → Block order, alert doctor, suggest alternative
If SAFE     → Route to pharmacy queue, auto-deduct inventory
      ↓
Administration confirmation tracked, vitals monitored post-dose
```

### 8.4 — Resource Allocation Automation (Beds, ICU, Ventilators)

```
Every 15 minutes → KPI Engine recomputes bed.utilization[]
      ↓
If ICU utilization > 85% → Reasoning LLM activated
      ↓
Agent evaluates: patient acuity scores, discharge predictions,
transfer candidates, elective surgery deferral options
      ↓
Action plan generated → CMO notified → Auto-execute approved actions
```

---

## 9. Hierarchical Governance Graph

The hospital hierarchy is modeled as a **directed acyclic graph** (DAG) in the system:

```
       [Board]
          │
        [CMO]
       /  │  \
   [ICU] [Surgery] [Admin]
   Head   Head     Head
   /  \      \
[ICU] [ICU]  [OR]
 Doc   Nurse  Team
```

- **Vertical Visibility**: A node can see all data in its subtree (aggregated)
- **Horizontal Isolation**: Dept A cannot read Dept B's patient-level data
- **Delegation**: Department heads can grant temporary access across branches
- **Alerts propagate upward**: If ICU occupancy > threshold → alert travels up to CMO

---

## 10. Modular Deployment Configurations

### Small Clinic (20-100 beds)
**Modules**: Core + Patient Management + Clinical Operations (lite)
**Infrastructure**: Single server, Docker Compose (no K8s overhead)
**AI Tier**: Local Llama 3.1 8B (on-prem, zero cloud cost) + GPT-4o-mini for non-PHI routing
**Cost**: ~$200-800/month infrastructure

### Mid-Size Hospital (100-500 beds)
**Modules**: Core + Clinical + Pharmacy + Staff + Finance
**Infrastructure**: Small K8s cluster (3-5 nodes), managed DB (RDS)
**AI Tier**: Gemini Flash (routing) + Claude Sonnet (operations) + GPT-o1 (reasoning, capped budget)
**Cost**: ~$3,000-8,000/month infrastructure + AI

### Large Hospital (500+ beds)
**All modules** including Radiology, Compliance, Multi-facility
**Infrastructure**: Full K8s on AWS/Azure, TimescaleDB, Weaviate cluster
**AI Tier**: Full multi-model stack with semantic cache saving ~60% LLM cost
**Cost**: ~$15,000-40,000/month (mostly infrastructure, AI amortized by cache)

### Multi-Hospital Network (Enterprise)
**Module 9 (Enterprise) + all others**
**Infrastructure**: Multi-region K8s federation, global load balancer
**AI**: Dedicated fine-tuned models on hospital domain, RAG over institutional knowledge

---

## 11. Implementation Phases

### Phase 1 — POC (Weeks 1-6)
- [ ] Core orchestrator + Lightweight LLM router
- [ ] Basic auth (Keycloak), RBAC framework
- [ ] 1-2 departmental agents (ICU + Admin)
- [ ] KPI Engine with mocked data
- [ ] Basic audit logger
- [ ] Simple web dashboard (Next.js)

### Phase 2 — MVP (Weeks 7-16)
- [ ] Full multi-agent dispatcher with 5+ agents
- [ ] EHR integration (FHIR Epic sandbox)
- [ ] Scoped Clinical Data Access Middleware
- [ ] Semantic cache (Redis + embeddings)
- [ ] Immutable audit log (Kafka-backed)
- [ ] Dual-model AI cost routing (live)
- [ ] Staff & credential management module
- [ ] Mobile app (React Native)

### Phase 3 — Beta / Production (Weeks 17-28)
- [ ] Full module catalog deployed
- [ ] HIPAA compliance audit + penetration test
- [ ] Resource allocation optimizer (LP solver)
- [ ] Multi-hospital governance module
- [ ] Disaster recovery + HA setup
- [ ] Fine-tuning routing classifier on hospital domain
- [ ] Performance benchmarking (target: <200ms P95 latency)

---

## 12. Key Non-Functional Requirements

| Metric | Target |
|---|---|
| API Response Time (P95) | < 200ms (non-LLM) |
| LLM Response (streaming start) | < 500ms |
| System Uptime | 99.9% (clinical systems) |
| Data Recovery Point Objective | < 15 minutes |
| Concurrent Users | 10,000+ (enterprise tier) |
| Audit Log Retention | 7 years (HIPAA) |
| Model Inference Cost | 60-80% reduction vs. naive LLM-for-everything |

---

