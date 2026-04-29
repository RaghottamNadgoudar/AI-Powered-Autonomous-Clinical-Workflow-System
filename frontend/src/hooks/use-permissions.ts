"use client";

import { useAuthStore } from "@/store/auth-store";
import { HospitalRole } from "@/types";

export function usePermissions() {
  const user = useAuthStore((s) => s.user);

  const hasRole = (...roles: HospitalRole[]) => {
    if (!user) return false;
    return roles.includes(user.role);
  };

  const canAccessDepartment = (targetDept: string) => {
    if (!user) return false;
    if (user.role === HospitalRole.CMO || user.role === HospitalRole.BOARD) return true;
    return user.department === targetDept;
  };

  const isAtLeast = (minRole: HospitalRole) => {
    const levels: Record<HospitalRole, number> = {
      [HospitalRole.BOARD]: 100,
      [HospitalRole.CMO]: 90,
      [HospitalRole.DEPT_HEAD]: 70,
      [HospitalRole.DOCTOR]: 50,
      [HospitalRole.NURSE]: 30,
      [HospitalRole.ADMIN]: 20,
    };
    if (!user) return false;
    return (levels[user.role] || 0) >= (levels[minRole] || 0);
  };

  return { hasRole, canAccessDepartment, isAtLeast, user };
}
