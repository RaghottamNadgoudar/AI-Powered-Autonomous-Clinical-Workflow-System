import { type ClassValue, clsx } from "clsx";
import { twMerge } from "tailwind-merge";
import type { HospitalRole, Priority } from "@/types";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export function getRoleColor(role: HospitalRole): string {
  const map: Record<HospitalRole, string> = {
    board: "bg-purple-100 text-purple-800",
    cmo: "bg-blue-100 text-blue-800",
    dept_head: "bg-teal-100 text-teal-800",
    doctor: "bg-green-100 text-green-800",
    nurse: "bg-yellow-100 text-yellow-800",
    admin: "bg-gray-100 text-gray-800",
  };
  return map[role] || "bg-gray-100 text-gray-700";
}

export function getRoleLabel(role: HospitalRole): string {
  const map: Record<HospitalRole, string> = {
    board: "Board Director",
    cmo: "Chief Medical Officer",
    dept_head: "Department Head",
    doctor: "Doctor",
    nurse: "Nurse",
    admin: "Admin Staff",
  };
  return map[role] || role;
}

export function getPriorityColor(priority: Priority): string {
  const map: Record<Priority, string> = {
    critical: "bg-red-100 text-red-800 border-red-200",
    high: "bg-orange-100 text-orange-800 border-orange-200",
    medium: "bg-yellow-100 text-yellow-800 border-yellow-200",
    low: "bg-green-100 text-green-800 border-green-200",
  };
  return map[priority] || "";
}

export function formatRelativeTime(iso: string): string {
  const diff = Date.now() - new Date(iso).getTime();
  const seconds = Math.floor(diff / 1000);
  if (seconds < 60) return `${seconds}s ago`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`;
  if (seconds < 86400) return `${Math.floor(seconds / 3600)}h ago`;
  return `${Math.floor(seconds / 86400)}d ago`;
}
