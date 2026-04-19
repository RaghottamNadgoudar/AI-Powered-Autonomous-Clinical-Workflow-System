import axios from "axios";
import type {
  AuthResponse,
  OrchestrateRequest,
  OrchestrateResponse,
  AuditLog,
  HealthResponse,
} from "@/types";

const BASE_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export const api = axios.create({
  baseURL: `${BASE_URL}/api`,
  headers: { "Content-Type": "application/json" },
  timeout: 30000,
});

// Attach JWT token to every request
api.interceptors.request.use((config) => {
  if (typeof window !== "undefined") {
    const token = localStorage.getItem("cwf_token");
    if (token) config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

// Redirect to login on 401
api.interceptors.response.use(
  (res) => res,
  (err) => {
    if (err.response?.status === 401 && typeof window !== "undefined") {
      localStorage.removeItem("cwf_token");
      localStorage.removeItem("cwf_user");
      window.location.href = "/login";
    }
    return Promise.reject(err);
  }
);

// ── Auth ────────────────────────────────────────────────────────────────────
export const authAPI = {
  login: (email: string, password: string) =>
    api.post<AuthResponse>("/auth/login", { email, password }),

  me: () => api.get("/auth/me"),

  verify: () => api.get("/auth/verify"),
};

// ── Health ──────────────────────────────────────────────────────────────────
export const healthAPI = {
  check: () => api.get<HealthResponse>("/health"),
};

// ── ICU ─────────────────────────────────────────────────────────────────────
export const icuAPI = {
  getStatus: () =>
    api.post("/orchestrate", {
      query: "get icu status capacity overview",
      force_complex: false,
    }),

  allocateBed: (patientId: string, acuityScore: number) =>
    api.post("/orchestrate", {
      query: `allocate icu bed for patient ${patientId} with acuity score ${acuityScore}`,
      force_complex: false,
    }),

  allocateVentilator: (patientId: string) =>
    api.post("/orchestrate", {
      query: `assign ventilator to patient ${patientId}`,
      force_complex: false,
    }),

  triggerEscalation: () =>
    api.post("/orchestrate", {
      query: "icu critical escalation alert notify CMO immediately",
      force_complex: true,
    }),
};

// ── Orchestrator ─────────────────────────────────────────────────────────────
export const orchestrateAPI = {
  process: (request: OrchestrateRequest) =>
    api.post<OrchestrateResponse>("/orchestrate", request),
};

// ── Audit ────────────────────────────────────────────────────────────────────
export const auditAPI = {
  getLogs: (limit = 50) =>
    api.get<{ count: number; logs: AuditLog[] }>(`/audit/logs?limit=${limit}`),
};
