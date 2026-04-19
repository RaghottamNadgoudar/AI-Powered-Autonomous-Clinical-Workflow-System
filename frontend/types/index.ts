// Shared TypeScript types for the Clinical Workflow System

export type HospitalRole = "board" | "cmo" | "dept_head" | "doctor" | "nurse" | "admin";
export type Department = "icu" | "er" | "surgery" | "pharmacy" | "radiology" | "lab" | "hr" | "finance" | "compliance" | "admin" | "general";
export type ModelTier = "high_reasoning" | "low_reasoning";
export type Priority = "low" | "medium" | "high" | "critical";
export type BedStatus = "available" | "occupied" | "maintenance";
export type VentStatus = "available" | "in_use" | "maintenance";

// Auth
export interface User {
  id: string;
  email: string;
  full_name: string;
  role: HospitalRole;
  department: Department;
  is_active: boolean;
}

export interface AuthResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: User;
}

// ICU
export interface Bed {
  id: string;
  status: BedStatus;
  patient_id: string | null;
  acuity_score: number | null;
  hours_admitted: number | null;
}

export interface Ventilator {
  id: string;
  status: VentStatus;
  patient_id: string | null;
}

export interface ICUStatus {
  timestamp: string;
  beds: {
    total: number;
    occupied: number;
    available: number;
    maintenance: number;
    utilization_pct: number;
  };
  ventilators: {
    total: number;
    in_use: number;
    available: number;
  };
  critical_threshold_reached: boolean;
}

export interface AgentResult {
  status: "success" | "alert" | "error";
  department: string;
  message: string;
  result: Record<string, unknown>;
  alerts: string[];
}

// Orchestrator
export interface OrchestrateRequest {
  query: string;
  force_complex?: boolean;
}

export interface OrchestrateResponse {
  path: "simple" | "complex" | "blocked";
  model_used: string;
  tier: ModelTier;
  complexity_score: number;
  response?: string;
  plan?: {
    department: string;
    action: string;
    priority: Priority;
    requires_escalation: boolean;
    escalation_reason: string | null;
    context: Record<string, string>;
    plan_summary: string;
  };
  department_dispatched: string | null;
  agent_result: AgentResult | null;
  escalated: boolean;
  timestamp: string;
  latency_ms?: number;
  requested_by: { user_id: string; role: string; department: string };
}

// Audit
export interface AuditLog {
  id: string;
  timestamp: string;
  event_type: string;
  actor_id: string | null;
  actor_role: string | null;
  action: string;
  resource_type: string | null;
  resource_id: string | null;
  department: string | null;
  model_used: string | null;
  model_tier: string | null;
  latency_ms: number | null;
  details: Record<string, unknown>;
  entry_hash: string;
}

// Health
export interface HealthResponse {
  status: string;
  timestamp: string;
  service: string;
  models: { high_reasoning: string; low_reasoning: string };
  supabase_configured: boolean;
}
