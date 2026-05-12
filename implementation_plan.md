# Implementation Plan: Three UI Features

## Feature 1: Resizable/Expandable Chat Window
**Priority: Quick win — do first**

Currently the chat is fixed at `w-[420px] h-[600px]`. Add:
- A maximize/minimize toggle button in the header
- Three modes: **compact** (current), **large** (50% of screen), **fullscreen** (covers the viewport)
- Drag-to-resize from corner

Files: `frontend/src/components/chat/chat-interface.tsx`

## Feature 2: Wizard → Chat vs Form Choice
**Priority: Medium — requires careful design**

When backend returns `status: "conversation"` with multiple fields to collect, show a modal:
> "Would you like to continue in Chat or fill a Form?"

- **Chat**: current behavior (step-by-step questions)
- **Form**: Render a Google-Forms-style modal with all required fields at once, then submit all answers in one shot back to the backend

Key agents returning conversation flows:
- `hr_agent.py` (add user wizard)
- `prescription_agent.py` (create prescription)
- `admission_agent.py` (admit patient)
- `encounter_agent.py` (create encounter)
- `config_agent.py` (system config)
- `db_agent.py` (data operations)

Backend change: Add a `wizard_fields` array to the `conversation` response so the frontend knows what fields to render in form mode.

Files:
- Backend: each agent that returns `status: conversation` → add `wizard_fields` metadata
- Frontend: `chat-interface.tsx` → detect wizard start, show modal, render form

## Feature 3: Enhanced Patients Page with Real DB Data
**Priority: High — biggest UX impact**

Currently uses hardcoded `mockPatients`. Replace with:

### Backend:
- New API route `/api/patients` — fetches from `patients` + `admissions` + `encounters` + `prescriptions` tables
- `/api/patients/{id}/history` — complete timeline (encounters, prescriptions, admissions)

### Frontend:
- **Patients list page**: 
  - Fetch from real DB via API
  - Filter dropdowns: status, department, attending doctor
  - Stats row: total patients, active, discharged, critical counts
  - Sorting by name, date, status
  
- **Patient detail page**:
  - Real data from DB
  - Tabs: Overview, Visit History, Prescriptions, Lab Results, Billing
  - Timeline with real encounter/admission data
  - Prescription history with PDF download links

---

## Execution Order
1. ✅ Chat resize (quick, self-contained)
2. ✅ Patients page overhaul (backend API + frontend)  
3. ✅ Wizard form mode (backend metadata + frontend modal)
