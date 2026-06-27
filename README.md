# 🏥 AI-Powered Autonomous Clinical Workflow System (ACWS)

<div align="center">

![ACWS Banner](https://img.shields.io/badge/ACWS-2026-blue?style=for-the-badge&logo=hospital&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.13-3776AB?style=for-the-badge&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688?style=for-the-badge&logo=fastapi&logoColor=white)
![Next.js](https://img.shields.io/badge/Next.js-14-black?style=for-the-badge&logo=next.js&logoColor=white)
![Supabase](https://img.shields.io/badge/Supabase-PostgreSQL-3ECF8E?style=for-the-badge&logo=supabase&logoColor=white)
![License](https://img.shields.io/badge/License-MIT-green?style=for-the-badge)

**An Agentic AI system that turns natural language into hospital operations — routing clinical requests, enforcing HIPAA-compliant RBAC, and autonomously executing across departments.**

[Architecture](#-architecture) • [Quick Start](#-quick-start) • [Agents](#-agent-roster) • [Benchmarks](#-benchmark-results) • [Configuration](#️-configuration) • [Documentation](#-documentation)

</div>

---

## 📌 Overview

Traditional Hospital Information Systems suffer from rigid UIs, siloed data, and steep learning curves. **ACWS** replaces them with a conversational AI interface where clinical and administrative staff interact via natural language.

The system acts as a **"smart operating system" for the hospital**:
- 🔀 **Autonomously routes** requests to the correct department agent
- 🔐 **Enforces RBAC** with zero unauthorized access (HIPAA-compliant)
- 🛡️ **Prevents hallucinations** — critical medical data bypasses LLM prose generation
- 🏗️ **Executes real operations** — admissions, prescriptions, billing, claims, HR onboarding
- 📊 **Dual-model consensus** — Groq (speed) + DeepSeek-R1 (reasoning) working in tandem

---

## 🏗️ Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                        FRONTEND (Next.js 14)                     │
│  Chat Interface  │  WizardFormModal  │  Role-Based Dashboards   │
└──────────────────────────────┬──────────────────────────────────┘
                               │ HTTP / WebSocket
┌──────────────────────────────▼──────────────────────────────────┐
│                      BACKEND (FastAPI + Python)                   │
│                                                                   │
│  ┌─────────────────────────────────────────────────────────┐    │
│  │                  Clinical Orchestrator                    │    │
│  │  1. Regex Fast-Path  →  Follow-up Detection              │    │
│  │  2. Dual-Model Consensus Router (Groq + DeepSeek-R1)    │    │
│  │  3. Access Control Engine (RBAC + Emergency Override)    │    │
│  │  4. Agent Dispatcher                                      │    │
│  └──────┬──────────────────────────────────────────────────┘    │
│         │                                                         │
│  ┌──────▼──────────────────────────────────────────────────┐    │
│  │                     Agent Registry                        │    │
│  │  query │ admission │ encounter │ billing │ prescription   │    │
│  │  hr    │ config    │ db        │ + dynamic dept agents   │    │
│  └──────┬──────────────────────────────────────────────────┘    │
│         │                                                         │
│  ┌──────▼──────────────────────────────────────────────────┐    │
│  │               Audit & Security Layers                     │    │
│  │  AccessAuditLogger  │  ActionAuditLogger  │  MLflow      │    │
│  └─────────────────────────────────────────────────────────┘    │
└──────────────────────────────┬──────────────────────────────────┘
                               │
┌──────────────────────────────▼──────────────────────────────────┐
│               DATABASE LAYER (Supabase / PostgreSQL)             │
│  Row Level Security  │  Auth  │  MCP Server (Edge Function)     │
└─────────────────────────────────────────────────────────────────┘
```

### Tech Stack

| Layer | Technology |
|-------|-----------|
| **Frontend** | Next.js 14 (App Router), React 18, TypeScript, Tailwind CSS |
| **Backend** | FastAPI (Python 3.13), Uvicorn, Async I/O |
| **AI — High Reasoning** | DeepSeek-R1 (via OpenRouter) / Local LM Studio |
| **AI — Low Reasoning** | Groq llama-3.3-70b / Gemini Flash-Lite |
| **Database** | Supabase (PostgreSQL), Row Level Security |
| **Data Protocol** | MCP (Model Context Protocol) — Supabase Edge Function |
| **Auth** | JWT + Supabase Auth, bcrypt |
| **State Management** | Zustand |
| **Experiment Tracking** | MLflow 3.x |
| **Testing** | pytest, DeepEval 4.0.5 |

---

## ⚡ Quick Start

### Prerequisites

- Python 3.13+
- Node.js 20+
- A [Supabase](https://supabase.com) project
- API keys: [OpenRouter](https://openrouter.ai) and/or [Groq](https://console.groq.com)

### 1. Clone the Repository

```bash
git clone git@github.com:RaghottamNadgoudar/AI-Powered-Autonomous-Clinical-Workflow-System.git
cd AI-Powered-Autonomous-Clinical-Workflow-System
```

### 2. Configure Environment

```bash
cp .env.example .env
# Edit .env with your API keys and Supabase credentials
```

Key variables to set:

```env
# AI Models
HIGH_REASONING_API_KEY=your-openrouter-key    # DeepSeek-R1
LOW_REASONING_API_KEY=your-openrouter-key     # Gemini Flash-Lite
GROQ_API_KEY=your-groq-key                    # Groq llama-3.3-70b

# Supabase
SUPABASE_URL=https://your-project.supabase.co
SUPABASE_ANON_KEY=your-anon-key
SUPABASE_SERVICE_ROLE_KEY=your-service-role-key
SUPABASE_PROJECT_ID=your-project-id

# App
JWT_SECRET_KEY=change-this-in-production
FRONTEND_URL=http://localhost:3000
```

### 3. Start the Backend

```bash
cd backend
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

The FastAPI docs will be live at `http://localhost:8000/docs`

### 4. Start the Frontend

```bash
cd frontend
npm install
npm run dev
```

The app will be live at `http://localhost:3000`

### 5. First-Run Setup (Board Bootstrap)

On first launch, the system auto-detects it is unconfigured and runs **Phase 0 Bootstrap** to create the initial Board administrator account. Follow the setup wizard in the UI.

> **Tip:** For local LLM inference without API costs, see [LM Studio Setup](./Documentation/LM_STUDIO_SETUP.md).

---

## 🤖 Agent Roster

The Orchestrator dispatches every user request to one of these specialized agents:

| Agent | File | Responsibility |
|-------|------|---------------|
| **Query Agent** | `query_agent.py` | READ-ONLY database operations via MCP + DeepSeek SQL fallback |
| **Admission Agent** | `admission_agent.py` | Patient admissions, bed allocation, discharges, ward transfers |
| **Encounter Agent** | `encounter_agent.py` | Clinical visit lifecycle, ICD-10 codes, encounter closure |
| **Prescription Agent** | `prescription_agent.py` | Doctor-prescribed medications (`RX-XXXX`), cancellations |
| **Billing Agent** | `billing_agent.py` | Invoices (`INV-XXXX`), insurance claims (`CLM-XXXX`), CMS-1500/UB-04 |
| **HR Agent** | `hr_agent.py` | Staff onboarding wizard, account provisioning |
| **Config Agent** | `config_agent.py` | Custom role creation, permission matrix, system bootstrap |
| **DB Agent** | `db_agent.py` | External database connections, dynamic agent creation |
| **Pharmacy Agent** | `pharmacy_agent.py` | Medication administration, inventory, reorder alerts |
| **Dynamic Dept. Agents** | `dynamic_dept_agent.py` | ICU, ER, Surgery, Finance — loaded from `departments` table |

### Dual-Model Consensus Router

```
User Request
    │
    ├── Regex Fast-Path (ENC-*, P-*, follow-ups) ──────────► Direct Route
    │
    └── Parallel LLM Vote
          ├── Groq llama-3.3-70b  → vote: "billing"
          └── DeepSeek-R1         → vote: "billing"
                │
                ├── AGREE  ──────────────────────────────► Route to Agent
                └── DISAGREE → Tiebreaker (DeepSeek-R1) ► Final Decision
```

---

## 🔐 RBAC & Security

The **AccessControlEngine** enforces granular role-based access with **100% accuracy (25/25 test cases)**:

| Role | Can Access | Blocked |
|------|-----------|---------|
| **Board / CMO** | ALL agents | — |
| **Doctor** | admission, encounter, prescription, query | hr, config, db |
| **Nurse** | admission, encounter, query | prescription (write), billing (write), hr |
| **Receptionist** | admission, encounter, query, billing_charges | prescription, hr, config |
| **Billing Staff** | billing, query | prescription, hr, admission (write) |

### Emergency Override ("Break-Glass")
- Users can invoke a break-glass override for emergency elevated access
- All override sessions are **flagged and logged**
- Mandatory CMO/Board review is triggered automatically

### Zero-Hallucination Guarantee
- **Critical medical queries** (patient IDs, medications, attending physicians) bypass LLM prose generation entirely — raw JSON is returned
- Standard queries are validated: LLM-formatted responses are cross-checked against raw DB output before delivery

---

## 📊 Benchmark Results

Full benchmark suite: [`acws_benchmark/BENCHMARK.md`](./acws_benchmark/BENCHMARK.md)

| # | Benchmark | Key Result | Status |
|---|-----------|-----------|--------|
| B1 | Routing Accuracy | **Groq 92%** vs DeepSeek 68% — Groq routes better AND faster | ✅ |
| B2 | Latency | **Groq 718ms** vs DeepSeek 33,946ms — **47× speed difference** | ✅ |
| B3 | Cost | **Groq-only saves 50.8%** vs DeepSeek-only per 1K requests | ✅ |
| B4 | DB Access | **75% DB load reduction** via centralised Query Agent cache | ✅ |
| B5 | Workflow | **100% routing accuracy** on completed multi-step workflows | ✅ |
| B6 | RBAC | **100% accuracy (25/25)** — zero unauthorized access granted | ✅ |
| B7 | Fallback | **87% baseline success** — Groq fallback activates automatically | ✅ |
| B9 | DeepEval | **100% hallucination detection** — fabrications always caught | ✅ |

### Cost Analysis (per 1,000 requests)

| Architecture | Cost | Savings |
|--------------|------|---------|
| DeepSeek R1 Only | $0.1507 | baseline |
| Tiered 80/20 (Groq + DeepSeek) | $0.1130 | **25.0%** |
| **Groq Only** | **$0.0741** | **50.8%** |

---

## 🗂️ Project Structure

```
ACWS/
├── backend/                        # FastAPI Python backend
│   ├── app/
│   │   ├── agents/                 # All specialized agents
│   │   │   ├── query_agent.py      # MCP + SQL fallback data retrieval
│   │   │   ├── admission_agent.py  # Patient admissions
│   │   │   ├── billing_agent.py    # Billing, claims, CMS-1500/UB-04
│   │   │   ├── encounter_agent.py  # Clinical encounters
│   │   │   ├── prescription_agent.py
│   │   │   ├── hr_agent.py
│   │   │   ├── config_agent.py
│   │   │   └── dynamic_dept_agent.py
│   │   ├── api/
│   │   │   ├── routes/             # FastAPI route handlers
│   │   │   └── middleware/         # Audit middleware
│   │   ├── core/
│   │   │   ├── orchestrator/       # Dispatcher + consensus router
│   │   │   └── engine.py           # AccessControlEngine
│   │   ├── services/               # Supabase client, MCP client, notifications
│   │   ├── models/                 # Pydantic data models
│   │   ├── config.py               # Model config (local vs cloud)
│   │   └── main.py                 # App entry point
│   └── requirements.txt
│
├── frontend/                       # Next.js 14 frontend
│   └── src/
│       ├── app/                    # App Router pages
│       ├── components/             # React components
│       ├── services/               # API service layer
│       ├── store/                  # Zustand state stores
│       └── types/                  # TypeScript types
│
├── acws_benchmark/                 # Comprehensive benchmark suite
│   ├── BENCHMARK.md                # Full benchmark report
│   ├── routing/                    # B1: Routing accuracy
│   ├── latency/                    # B2: Latency P50/P95/P99
│   ├── cost/                       # B3: Cost analysis
│   ├── db/                         # B4: DB access patterns
│   ├── workflow/                   # B5: Multi-agent workflows
│   ├── rbac/                       # B6: RBAC accuracy
│   ├── fallback/                   # B7: Fallback reliability
│   ├── consensus/                  # B8: Consensus statistics
│   └── deepeval_suite/             # B9: DeepEval LLM quality
│
├── Documentation/                  # In-depth technical docs
│   ├── SYSTEM_DESIGN.md
│   ├── RBAC_ARCHITECTURE.md
│   ├── PRODUCTION_WORKFLOW_GUIDE.md
│   ├── LOCAL_MODELS_SETUP.md
│   ├── QUERY_PIPELINE_ARCHITECTURE.md
│   └── ...
│
├── supabase/                       # Supabase config & edge functions
├── .env.example                    # Environment variable template
└── system_architecture_and_workflows.md
```

---

## ⚙️ Configuration

### Cloud Models (Default)

| Model | Provider | Use Case |
|-------|---------|---------|
| `deepseek/deepseek-r1` | OpenRouter | High-reasoning: task decomposition, SQL |
| `google/gemini-2.0-flash-lite-001` | OpenRouter | Low-reasoning: fast routing |
| `llama-3.3-70b-versatile` | Groq | Primary routing (92% accuracy, 718ms) |
| `llama-3.1-8b-instant` | Groq | Fallback model |

### Local Models (LM Studio)

Run inference locally without API costs:

```env
LOCAL_HIGH_REASONING_API_KEY="lm-studio"
LOCAL_HIGH_REASONING_BASE_URL="http://localhost:1234/v1"
LOCAL_HIGH_REASONING_MODEL="qwen2.5-14b-instruct"

LOCAL_LOW_REASONING_API_KEY="lm-studio"
LOCAL_LOW_REASONING_BASE_URL="http://localhost:1234/v1"
LOCAL_LOW_REASONING_MODEL="qwen2.5-7b-instruct"
```

See [Local Models Setup](./Documentation/LOCAL_MODELS_SETUP.md) for full instructions and VRAM requirements.

### MCP HTTP Transport

The Query Agent uses a Supabase Edge Function as a Model Context Protocol server for safe, read-only database access:

```env
MCP_EDGE_FUNCTION_URL=https://[project-ref].supabase.co/functions/v1/mcp
MCP_SECRET=your-mcp-secret
```

---

## 🔄 Key Workflows

### Patient Admission Flow
```
Doctor: "Admit patient John Doe to ICU"
  → Orchestrator routes to admission_agent
  → RBAC check: Doctor ✅ has admission access
  → Check real-time bed capacity
  → Allocate bed, update ward records
  → Notify attending physician via notification service
  → Return: "Patient admitted to ICU Bed 4A"
```

### Query Flow (Zero-Hallucination)
```
Nurse: "What medications is patient P-1042 on?"
  → Orchestrator routes to query_agent
  → RBAC check: Nurse ✅ has query access
  → MCP tool call: execute_sql with role-filtered schema
  → Critical medical query → bypass LLM formatting
  → Return: raw JSON patient medication array
```

### Billing & Insurance Claims
```
Admin: "Submit insurance claim for encounter ENC-2847"
  → Orchestrator routes to billing_agent
  → Generate CMS-1500 form PDF
  → Submit claim CLM-XXXX to payer
  → Log to audit trail
  → Notify billing staff
```

---

## 📋 API Reference

The FastAPI backend exposes a self-documenting OpenAPI interface at `http://localhost:8000/docs`.

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/chat` | POST | Main conversational AI endpoint |
| `/api/auth/login` | POST | Authenticate and receive JWT |
| `/api/auth/register` | POST | Register new staff member |
| `/api/orchestrate` | POST | Direct orchestrator invocation |
| `/api/dashboard` | GET | Role-specific dashboard metrics |
| `/api/prescriptions` | GET/POST | Prescription management |
| `/api/patients` | GET/POST | Patient records |
| `/api/wizard/submit` | POST | Direct form wizard submission |
| `/api/pharmacy` | GET/POST | Pharmacy inventory & administration |
| `/api/audit` | GET | Audit log viewer |
| `/health` | GET | System health check |

---

## 🧪 Running Benchmarks

```bash
cd acws_benchmark

# Run all benchmarks
python run_all.py

# Run fast subset (no rate-limited tests)
python run_fast.py

# Visualize results
python visualize.py

# Compile results into report
python compile_results.py
```

Individual benchmarks:
```bash
python routing/routing_bench.py     # B1: Routing accuracy
python latency/latency_bench.py     # B2: Latency
python cost/cost_bench.py           # B3: Cost
python db/db_bench.py               # B4: DB access
python rbac/rbac_bench.py           # B6: RBAC
python fallback/fallback_bench.py   # B7: Fallback
python deepeval_suite/test_hallucination.py  # B9: DeepEval
```

---

## 🔒 HIPAA Compliance

The system implements key HIPAA Administrative and Technical Safeguards:

- **45 CFR §164.312(a)(1)** — Role-based access control with 100% enforcement accuracy
- **45 CFR §164.312(b)** — Comprehensive audit controls logging every access grant/denial
- **45 CFR §164.312(c)(1)** — Integrity controls via validation pipeline on all AI outputs
- **Emergency Access Procedure** — Break-glass override with mandatory post-incident review
- **Data Isolation** — Row Level Security (RLS) at database level; agents only see schema permitted for the user's role

---

## 📚 Documentation

| Document | Description |
|----------|-------------|
| [System Architecture](./system_architecture_and_workflows.md) | End-to-end technical deep dive |
| [System Design](./Documentation/SYSTEM_DESIGN.md) | Architecture decisions and rationale |
| [RBAC Architecture](./Documentation/RBAC_ARCHITECTURE.md) | Full role-permission matrix |
| [RBAC User Guide](./Documentation/RBAC_USER_GUIDE.md) | Role management for admins |
| [Production Workflow Guide](./Documentation/PRODUCTION_WORKFLOW_GUIDE.md) | Clinical workflow walkthroughs |
| [Query Pipeline](./Documentation/QUERY_PIPELINE_ARCHITECTURE.md) | MCP + SQL fallback architecture |
| [Custom Roles Guide](./Documentation/CUSTOM_ROLES_GUIDE.md) | Creating dynamic hospital roles |
| [LM Studio Setup](./Documentation/LM_STUDIO_SETUP.md) | Local model inference setup |
| [Local Models Setup](./Documentation/LOCAL_MODELS_SETUP.md) | Full local AI configuration |
| [Notification System](./Documentation/NOTIFICATION_SYSTEM.md) | Real-time notification architecture |
| [Email Setup](./Documentation/EMAIL_CREDENTIALS_SETUP.md) | Gmail SMTP configuration |
| [Benchmark Report](./acws_benchmark/BENCHMARK.md) | Full benchmark results |
| [Testing Guide](./Documentation/TESTING_GUIDE.md) | Running tests and CI |

---

## 🌿 Branches

| Branch | Purpose |
|--------|---------|
| `phase2` | Main development branch (current) |
| `main` | Stable releases |
| `mcp-connected` | MCP HTTP transport integration |
| `mcp-groq` | Groq + MCP combined routing |
| `new-db` | Database schema experiments |
| `safe` | Known-good checkpoint |
| `temp` | Experimental scratch branch |
| `frontend` | Frontend-isolated work |

---

## 🛠️ Development

### Backend Tests

```bash
cd backend
pytest tests/ -v
pytest tests/ --cov=app --cov-report=html
```

### Linting

```bash
# Backend
cd backend && python -m flake8 app/

# Frontend
cd frontend && npm run lint
```

### Adding a New Agent

1. Create `backend/app/agents/your_agent.py` inheriting from `BaseAgent`
2. Register in `backend/app/main.py` lifespan:
   ```python
   register_agent("your_dept", your_agent)
   ```
3. Add RBAC rules in `core/engine.py`
4. Add routing examples to the consensus router prompt

---

## 🤝 Contributing

1. Fork the repository
2. Create a feature branch: `git checkout -b feat/your-feature`
3. Commit with conventional commits: `git commit -m "feat(agent): add surgery scheduling"`
4. Push and open a Pull Request against `phase2`

---

## 📄 License

MIT License — see [LICENSE](./LICENSE) for details.

---

<div align="center">

**Built with ❤️ for the future of clinical operations**

*ACWS — 2026 | Python 3.13 + Next.js 14 + Supabase + Groq + DeepSeek-R1*

</div>
