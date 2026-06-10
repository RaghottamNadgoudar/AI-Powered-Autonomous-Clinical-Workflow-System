# Clinical Workflow System: Notification Engine Documentation

This document outlines the architecture, database schema, APIs, frontend components, and clinical workflows of the notification system in the Agentic Clinical Workflow System.

---

## 1. Overview & Architecture
The notification system is designed to provide real-time updates across multiple departments and personas. It operates as a hybrid dual-channel notification manager:
1. **In-App Alerts**: Live notifications sent to user dashboard inboxes. Driven by **Supabase Realtime** broadcasts (`INSERT` listeners).
2. **Email Alerts**: Optional, immediate HTML email dispatches (using SMTP/Gmail via `email_service.py`) targeting the recipient’s personal email.

```mermaid
graph TD
    A[Clinical Event / Manual Send] --> B[Notification Service]
    B -->|DB Write| C[(Supabase/Postgres Notifications Table)]
    B -->|Optional SMTP Email| D[email_service.py]
    C -->|Realtime INSERT Broadcast| E[Supabase Publication]
    E -->|WS Connection| F[Frontend: useNotificationStore]
    F -->|State Update & Beep Sound| G[Frontend Panel & Badges]
    D -->|SMTP Dispatch| H[Personal Email Inbox]
```

---

## 2. Database Definition
Persistent storage for alerts is defined in [reset_db.sql](file:///c:/Users/rohan/Antigravity/2026-Agentic-AI-Orchestrated-Autonomous-Clinical-Workflow-System/backend/scripts/reset_db.sql).

### Table Schema: `public.notifications`
| Column Name | Data Type | Default / Constraints | Description |
|---|---|---|---|
| `id` | `UUID` | `gen_random_uuid()` PRIMARY KEY | Unique ID of the notification. |
| `recipient_id` | `UUID` | `NOT NULL` | Foreign key referencing the target user ID in `users`. |
| `sender_id` | `UUID` | `NULL` (System Generated if blank) | User ID of the sender (for peer-to-peer custom messages). |
| `severity` | `TEXT` | `NOT NULL` DEFAULT `'medium'` | Constraints: `low`, `medium`, `high`, `critical`. |
| `category` | `TEXT` | `NOT NULL` DEFAULT `'system'` | Constraints: `admission`, `billing`, `emergency`, `custom_message`, `system`, `pharmacy`. |
| `title` | `TEXT` | `NOT NULL` | Short title of the alert (max 120 chars). |
| `description` | `TEXT` | `NOT NULL` DEFAULT `''` | Full text body/description of the alert (max 2000 chars). |
| `department` | `TEXT` | `NULL` | Related clinical department (e.g. `icu`, `er`, `billing`). |
| `patient_id` | `TEXT` | `NULL` | Reference to the patient UUID. |
| `source_event_id` | `TEXT` | `NULL` | Dedup key (e.g., `ADM:<admission_id>:<doctor_id>`). |
| `acknowledged` | `BOOLEAN` | `NOT NULL` DEFAULT `FALSE` | Read / Unread status. |
| `email_sent` | `BOOLEAN` | `NOT NULL` DEFAULT `FALSE` | Logs whether an email companion dispatch succeeded. |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` DEFAULT `NOW()` | Timestamp when the notification was created. |

### Constraints & Indexes
- **Deduplication Key (`uq_notifications_dedup`)**: A unique constraint on `(recipient_id, source_event_id)` ensures that clinical event re-runs or retries do not trigger duplicate rows for the same recipient.
- **`idx_notifications_recipient`**: Composite index on `(recipient_id, created_at DESC)` for fast inbox fetching.
- **`idx_notifications_unread`**: Partial index on `(recipient_id, acknowledged)` WHERE `acknowledged = FALSE` to speed up unread count queries.
- **Realtime Enablement**: Added to the `supabase_realtime` publication to broadcast `INSERT` events.

---

## 3. Backend Service & APIs
The service operations are defined in [notification_service.py](file:///c:/Users/rohan/Antigravity/2026-Agentic-AI-Orchestrated-Autonomous-Clinical-Workflow-System/backend/app/services/notification_service.py), and route endpoints are configured in [notifications.py](file:///c:/Users/rohan/Antigravity/2026-Agentic-AI-Orchestrated-Autonomous-Clinical-Workflow-System/backend/app/api/routes/notifications.py).

### Core Service APIs
* [save_notification](file:///c:/Users/rohan/Antigravity/2026-Agentic-AI-Orchestrated-Autonomous-Clinical-Workflow-System/backend/app/services/notification_service.py#L166-L211): Writes a notification row to the DB. Gracefully ignores Postgres duplicate key errors (code `23505`) for silent deduplication.
* [notify_one](file:///c:/Users/rohan/Antigravity/2026-Agentic-AI-Orchestrated-Autonomous-Clinical-Workflow-System/backend/app/services/notification_service.py#L214-L271): Triggers in-app alerts and compiles customized HTML emails for single target users.
* [notify_department](file:///c:/Users/rohan/Antigravity/2026-Agentic-AI-Orchestrated-Autonomous-Clinical-Workflow-System/backend/app/services/notification_service.py#L273-L337): Broadcasts to all active staff in a specified department (optionally filtered by specific roles). Applies a customized per-recipient deduplication key.

### Router Endpoints
- **`GET /api/notifications`**: Pulls the current logged-in user's latest inbox notifications (limit 50, sorted newest first).
- **`GET /api/notifications/unread-count`**: Fetches the count of unacknowledged notifications to display on badge indicators.
- **`PATCH /api/notifications/{notification_id}/acknowledge`**: Marks a specific user notification read.
- **`POST /api/notifications/acknowledge-all`**: Marks all active user notifications read.
- **`GET /api/notifications/staff-list`**: Retrieves the directory list of active staff to populate the "Send To" target choices on the peer-to-peer message form.
- **`POST /api/notifications/send`**: Dispatches manual notifications (individually or department-wide) sent via the custom compose modal.

---

## 4. Frontend Integration & UI
The frontend system components manage live subscriptions, preferences, and feed UI rendering.

### State Management: [notification-store.ts](file:///c:/Users/rohan/Antigravity/2026-Agentic-AI-Orchestrated-Autonomous-Clinical-Workflow-System/frontend/src/store/notification-store.ts)
A Zustand-based store implements:
- **Optimistic Updates**: Locally updates notification arrays and unread counts immediately upon acknowledgment while performing background API syncs.
- **Realtime Listener**: Binds to Supabase WebSockets (`postgres_changes` on the `notifications` table) filtering by `recipient_id === userId`.
- **Sound Alerts**: Dispatches a synthesizer audio beep using the Web Audio API ([playEmailBeep](file:///c:/Users/rohan/Antigravity/2026-Agentic-AI-Orchestrated-Autonomous-Clinical-Workflow-System/frontend/src/store/notification-store.ts#L98-L115)) for new high or critical alerts if the sound setting is enabled.
- **Preferences Gating**: Restricts incoming alerts on the client-side based on user preferences.
- **Persisted Preferences**: Persists notification preference configurations to local storage (`notification-prefs`).

### Dashboard Integration Components
1. **[notification-panel.tsx](file:///c:/Users/rohan/Antigravity/2026-Agentic-AI-Orchestrated-Autonomous-Clinical-Workflow-System/frontend/src/components/layout/notification-panel.tsx)**:
   - Houses the bell icon. A dynamic wiggle animation is triggered on receipt of new unread alerts.
   - Hosts the dropdown list featuring category icons (such as doctor stethoscopes or billing dollar signs) and colored severity indicators (Red for critical, Orange for high, Yellow for medium, Blue for low).
   - Allows users to mark all as read, refresh feeds, and navigate directly to notification preferences.
2. **[send-notification-modal.tsx](file:///c:/Users/rohan/Antigravity/2026-Agentic-AI-Orchestrated-Autonomous-Clinical-Workflow-System/frontend/src/components/layout/send-notification-modal.tsx)**:
   - Form overlay displaying recipient mode selection ("Individual" or "Department").
   - Provides autocomplete search on staff directories with department filters.
   - Validates input boundaries (Title length <= 120, description body <= 2000 characters).
   - Allows choosing severity levels and enabling SMTP email alerts.

---

## 5. Automated Workflows & Triggers
Various clinical services programmatically trigger alerts throughout the system lifecycle:

### Patient Admissions
* Controlled by the [admission_agent.py](file:///c:/Users/rohan/Antigravity/2026-Agentic-AI-Orchestrated-Autonomous-Clinical-Workflow-System/backend/app/agents/admission_agent.py).
* When a patient is processed:
  - If the coordinator chooses "no email notification", `notify_department` sends a dashboard alert to all department staff (e.g. ICU or ER).
  - If the coordinator opts to email staff, they select specific doctors to receive secure email alerts along with individual in-app notifications.

### Billing & Finance
* Controlled by the [billing_agent.py](file:///c:/Users/rohan/Antigravity/2026-Agentic-AI-Orchestrated-Autonomous-Clinical-Workflow-System/backend/app/agents/billing_agent.py).
* Upon invoice generation:
  - Dispatches email alerts to all members with `billing_staff`, `billing_admin`, or `admin` roles.
  - Inserts in-app notifications targeting both the `billing` and `finance` departments.

### Emergency Overrides (Break-Glass Protocol)
* Configured in [emergency_overrides.py](file:///c:/Users/rohan/Antigravity/2026-Agentic-AI-Orchestrated-Autonomous-Clinical-Workflow-System/backend/app/api/routes/emergency_overrides.py).
* When compliance security is bypassed:
  - Mandatory, non-configurable email alerts are sent to the Board of Directors and Chief Medical Officer (`cmo`).
  - Critical in-app notifications are broadcasted to the `admin` and `compliance` departments (filtered to roles `cmo`, `board`, and `dept_head`).

---

## 6. HIPAA Compliance & Information Privacy
To safeguard Protected Health Information (PHI):
- **No PHI in Emails**: Outgoing email notifications omit patient names, full clinical records, and specific diagnosis metrics.
- **Indirect Identifiers**: Emails contain unique IDs (e.g., Admission UUID, Invoice ID, Override ID) instead of personal identifiers.
- **Secure Redirection**: Emails contain a call-to-action button linking back to the secure, authenticated dashboard layout. Users must authenticate to view full patient details.
