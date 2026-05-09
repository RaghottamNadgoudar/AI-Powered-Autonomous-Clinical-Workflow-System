import { HospitalRole, Department } from "@/types";

export const APP_NAME = process.env.NEXT_PUBLIC_APP_NAME || "Agentic Clinical OS";
export const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api";

export const ROLE_LABELS: Record<HospitalRole, string> = {
  [HospitalRole.BOARD]: "Board Director",
  [HospitalRole.CMO]: "Chief Medical Officer",
  [HospitalRole.DEPT_HEAD]: "Department Head",
  [HospitalRole.DOCTOR]: "Doctor",
  [HospitalRole.NURSE]: "Nurse",
  [HospitalRole.ADMIN]: "Administrator",
  [HospitalRole.RECEPTIONIST]: "Receptionist",
};

export const DEPARTMENT_LABELS: Record<Department, string> = {
  [Department.ICU]: "Intensive Care Unit",
  [Department.ER]: "Emergency Room",
  [Department.SURGERY]: "Surgery",
  [Department.PHARMACY]: "Pharmacy",
  [Department.RADIOLOGY]: "Radiology",
  [Department.LAB]: "Laboratory",
  [Department.HR]: "Human Resources",
  [Department.FINANCE]: "Finance",
  [Department.COMPLIANCE]: "Compliance",
  [Department.ADMIN]: "Administration",
  [Department.GENERAL]: "General",
};

export const SEVERITY_COLORS = {
  critical: "bg-red-500/15 text-red-400 border-red-500/30",
  high: "bg-orange-500/15 text-orange-400 border-orange-500/30",
  medium: "bg-yellow-500/15 text-yellow-400 border-yellow-500/30",
  low: "bg-blue-500/15 text-blue-400 border-blue-500/30",
} as const;

export const STATUS_COLORS = {
  normal: "bg-emerald-500/15 text-emerald-400",
  warning: "bg-yellow-500/15 text-yellow-400",
  critical: "bg-red-500/15 text-red-400",
} as const;

export const BED_STATUS_COLORS = {
  available: "bg-emerald-500",
  occupied: "bg-blue-500",
  cleaning: "bg-yellow-500",
  reserved: "bg-purple-500",
  maintenance: "bg-gray-500",
} as const;

export const DEMO_ACCOUNTS = [
  { email: "cmo@hospital.com", password: "CMO@1234", role: "CMO", label: "Chief Medical Officer" },
  { email: "icu.head@hospital.com", password: "ICUHead@1234", role: "Dept Head", label: "ICU Head" },
  { email: "doctor@hospital.com", password: "Doctor@1234", role: "Doctor", label: "ICU Doctor" },
  { email: "nurse@hospital.com", password: "Nurse@1234", role: "Nurse", label: "ICU Nurse" },
  { email: "admin@hospital.com", password: "Admin@1234", role: "Admin", label: "Admin Staff" },
  { email: "board@hospital.com", password: "Board@1234", role: "Board", label: "Board Director" },
];
