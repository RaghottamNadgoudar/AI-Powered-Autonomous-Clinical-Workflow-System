import {
  LayoutDashboard,
  Users,
  Bed,
  Syringe,
  FlaskConical,
  Scan,
  Stethoscope,
  HeartPulse,
  ShieldCheck,
  BarChart3,
  Settings,
  UserCog,
  DollarSign,
  Pill,
  BookOpen,
  FileText,
  DatabaseZap,
} from "lucide-react";
import { HospitalRole } from "@/types";

export interface NavItem {
  label: string;
  href: string;
  icon: React.ElementType;
  roles?: HospitalRole[];
  badge?: string;
}

export const NAV_ITEMS: NavItem[] = [
  {
    label: "Dashboard",
    href: "/dashboard",
    icon: LayoutDashboard,
  },
  {
    label: "ICU",
    href: "/icu",
    icon: HeartPulse,
    roles: [HospitalRole.CMO, HospitalRole.DEPT_HEAD, HospitalRole.DOCTOR, HospitalRole.NURSE, HospitalRole.RECEPTIONIST],
  },
  {
    label: "Patients",
    href: "/patients",
    icon: Users,
    roles: [HospitalRole.CMO, HospitalRole.DEPT_HEAD, HospitalRole.DOCTOR, HospitalRole.NURSE, HospitalRole.RECEPTIONIST],
  },
  {
    label: "Emergency Room",
    href: "/er",
    icon: Stethoscope,
    roles: [HospitalRole.CMO, HospitalRole.DEPT_HEAD, HospitalRole.DOCTOR, HospitalRole.NURSE, HospitalRole.RECEPTIONIST],
  },
  {
    label: "Surgery",
    href: "/surgery",
    icon: Syringe,
    roles: [HospitalRole.CMO, HospitalRole.DEPT_HEAD, HospitalRole.DOCTOR],
  },
  {
    label: "Pharmacy",
    href: "/pharmacy",
    icon: Pill,
    roles: [HospitalRole.CMO, HospitalRole.DEPT_HEAD, HospitalRole.DOCTOR, HospitalRole.NURSE, HospitalRole.ADMIN, HospitalRole.RECEPTIONIST],
  },
  {
    label: "Laboratory",
    href: "/lab",
    icon: FlaskConical,
    roles: [HospitalRole.CMO, HospitalRole.DEPT_HEAD, HospitalRole.DOCTOR, HospitalRole.NURSE, HospitalRole.RECEPTIONIST],
  },
  {
    label: "Radiology",
    href: "/radiology",
    icon: Scan,
    roles: [HospitalRole.CMO, HospitalRole.DEPT_HEAD, HospitalRole.DOCTOR],
  },
  {
    label: "Resources",
    href: "/resources",
    icon: Bed,
    roles: [HospitalRole.CMO, HospitalRole.DEPT_HEAD, HospitalRole.ADMIN],
  },
  {
    label: "Staff",
    href: "/staff",
    icon: UserCog,
    roles: [HospitalRole.CMO, HospitalRole.DEPT_HEAD, HospitalRole.ADMIN],
  },
  {
    label: "Departments",
    href: "/departments",
    icon: LayoutDashboard,
    roles: [HospitalRole.CMO, HospitalRole.BOARD],
  },
  {
    label: "Data Management",
    href: "/data-management",
    icon: DatabaseZap,
    roles: [HospitalRole.BOARD],
  },
  {
    label: "Analytics",
    href: "/analytics",
    icon: BarChart3,
    roles: [HospitalRole.CMO, HospitalRole.BOARD, HospitalRole.DEPT_HEAD],
  },
  {
    label: "Finance",
    href: "/finance",
    icon: DollarSign,
    roles: [HospitalRole.CMO, HospitalRole.BOARD, HospitalRole.ADMIN],
  },
  {
    label: "Compliance",
    href: "/compliance",
    icon: ShieldCheck,
    roles: [HospitalRole.CMO, HospitalRole.BOARD, HospitalRole.ADMIN],
  },
  {
    label: "Prescriptions",
    href: "/prescriptions",
    icon: FileText,
    roles: [HospitalRole.BOARD, HospitalRole.CMO],
  },
  {
    label: "Guide",
    href: "/guide",
    icon: BookOpen,
  },
  {
    label: "Settings",
    href: "/settings",
    icon: Settings,
  },
];
