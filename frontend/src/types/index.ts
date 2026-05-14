// ─── Enums ──────────────────────────────────────────────────────────────────

export enum HospitalRole {
  BOARD = "board",
  CMO = "cmo",
  DEPT_HEAD = "dept_head",
  DOCTOR = "doctor",
  NURSE = "nurse",
  ADMIN = "admin",
  RECEPTIONIST = "receptionist",
}

export enum Department {
  ICU = "icu",
  ER = "er",
  SURGERY = "surgery",
  PHARMACY = "pharmacy",
  RADIOLOGY = "radiology",
  LAB = "lab",
  HR = "hr",
  FINANCE = "finance",
  COMPLIANCE = "compliance",
  ADMIN = "admin",
  GENERAL = "general",
}

// ─── Auth ────────────────────────────────────────────────────────────────────

export interface LoginCredentials {
  email: string;
  password: string;
}

export interface UserPublic {
  id: string;
  email: string;
  full_name: string;
  role: HospitalRole;
  department: Department;
  is_active: boolean;
  must_change_password?: boolean;
}

export interface AuthResponse {
  access_token: string;
  token_type: string;
  user: UserPublic;
}

// ─── Alerts ──────────────────────────────────────────────────────────────────

export interface AlertItem {
  id: string;
  severity: "critical" | "high" | "medium" | "low";
  title: string;
  description: string;
  department: string;
  timestamp: string;
  acknowledged: boolean;
}

// ─── Dashboard / KPI ─────────────────────────────────────────────────────────

export interface KPIStat {
  label: string;
  value: string | number;
  change: number;
  changeLabel: string;
  trend: "up" | "down" | "neutral";
}

// ─── Departments ─────────────────────────────────────────────────────────────

export interface DepartmentStatus {
  id: string;
  name: string;
  department: Department;
  status: "normal" | "warning" | "critical";
  load: number;
  activeCases: number;
  alerts: number;
}

// ─── Patients ────────────────────────────────────────────────────────────────

export interface Patient {
  id: string;
  name: string;
  age: number;
  gender: "M" | "F" | "Other";
  mrn: string;
  status: "critical" | "stable" | "admitted" | "observation" | "discharged";
  department: Department;
  admissionDate: string;
  attendingDoctor: string;
  diagnosis: string;
  room: string;
  bed: string;
}

// ─── Beds ────────────────────────────────────────────────────────────────────

export interface BedInfo {
  id: string;
  number: string;
  ward: string;
  department: Department;
  status: "available" | "occupied" | "cleaning" | "reserved" | "maintenance";
  patient?: string;
  patientId?: string;
}

// ─── Equipment ───────────────────────────────────────────────────────────────

export interface Equipment {
  id: string;
  name: string;
  type: string;
  department: Department;
  status: "available" | "in-use" | "maintenance";
  lastServiced: string;
}

// ─── Staff ───────────────────────────────────────────────────────────────────

export interface StaffMember {
  id: string;
  name: string;
  role: HospitalRole;
  department: Department;
  specialization?: string;
  email: string;
  phone: string;
  status: "on-duty" | "off-duty" | "on-call";
  shift?: string;
}

// ─── Chat ────────────────────────────────────────────────────────────────────

export interface ConversationMessage {
  user_message: string;
  assistant_message: string;
  routed_to?: string;
  timestamp: string;
}

export interface ChatRequest {
  message: string;
  force_tier?: string;
  session_id?: string;
  conversation_history?: ConversationMessage[];
  user_role?: string;
  user_department?: string;
  user_id?: string;
}

export interface ChatResponse {
  response: string;
  model_used: string;
  tier: string;
  complexity_score: number;
  latency_ms: number;
  usage: Record<string, unknown>;
  timestamp: string;
}

// ─── Orchestrator ────────────────────────────────────────────────────────────

export interface OrchestrateRequest {
  query: string;
  force_complex?: boolean;
  first_session?: boolean;
  session_id?: string;        // For multi-turn HR / DB agent conversations
  conversation_history?: ConversationMessage[];  // For conversation context
}

export interface OrchestrateResponse {
  // Standard orchestrator fields
  path?: "simple" | "complex" | "blocked" | "early_route" | "mcp" | "sql_fallback";
  model_used?: string;
  tier?: string;
  complexity_score?: number;
  response?: string;
  latency_ms?: number;
  plan?: { plan_summary?: string; department?: string; action?: string; priority?: string };
  department_dispatched?: string;
  agent_result?: Record<string, unknown>;
  escalated?: boolean;
  escalation_reason?: string;
  greeting?: string;
  timestamp?: string;
  requested_by?: { user_id: string; role: string; department: string; full_name: string };

  // Conversational flow fields (HR Agent / DB Agent)
  status?: "success" | "conversation" | "alert" | "error" | "blocked" | "access_denied";
  session_id?: string;
  stage?: string;
  message?: string;
  result?: Record<string, unknown>;
  alerts?: string[];

  // Access denial fields
  error?: string;
  your_role?: string;
  your_department?: string;
  requested_department?: string;
  requested_action?: string;
  help?: string;
  // Wizard form fields (injected on first conversation turn for wizard agents)
  wizard_fields?: {
    title: string;
    description: string;
    icon: string;
    fields: Array<{
      key: string;
      label: string;
      type: string;
      options?: string[];
      required?: boolean;
      placeholder?: string;
      group?: string;
    }>;
  };
  department?: string;
}

// ─── Health ──────────────────────────────────────────────────────────────────

export interface HealthStatus {
  status: "healthy" | "degraded" | "unhealthy";
  version: string;
  environment: string;
  agents_registered: string[];
  uptime_seconds?: number;
}

// ─── Audit ───────────────────────────────────────────────────────────────────

export interface AuditLogEntry {
  id: string;
  timestamp: string;
  user_id: string;
  user_name?: string;
  action: string;
  resource: string;
  resource_id?: string;
  details?: Record<string, unknown>;
  ip_address?: string;
  status: "success" | "failure";
}
