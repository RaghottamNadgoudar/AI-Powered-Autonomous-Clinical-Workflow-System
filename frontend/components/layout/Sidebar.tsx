"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useAuthStore } from "@/lib/store";
import { getRoleLabel, cn } from "@/lib/utils";
import type { HospitalRole } from "@/types";

interface NavItem {
  href: string;
  label: string;
  icon: string;
  roles?: HospitalRole[]; // undefined = all roles
}

const NAV_ITEMS: NavItem[] = [
  { href: "/dashboard",   label: "Command Center",   icon: "⊞",  },
  { href: "/icu",         label: "ICU Operations",   icon: "🏥", roles: ["cmo","dept_head","doctor","nurse"] },
  { href: "/orchestrate", label: "AI Orchestrator",  icon: "🤖", roles: ["cmo","dept_head","doctor"] },
  { href: "/agents",      label: "Agent Status",     icon: "⚡",  roles: ["cmo"] },
  { href: "/audit",       label: "Audit Trail",      icon: "📋", roles: ["cmo","admin"] },
];

export default function Sidebar() {
  const pathname = usePathname();
  const { user, logout } = useAuthStore();
  const role = user?.role as HospitalRole | undefined;

  const visibleItems = NAV_ITEMS.filter(
    (item) => !item.roles || (role && item.roles.includes(role))
  );

  return (
    <aside className="flex flex-col w-60 min-h-screen bg-navy-900 border-r border-white/10 px-3 py-4 shrink-0">
      {/* Logo */}
      <div className="flex items-center gap-3 px-3 mb-8">
        <div className="w-9 h-9 rounded-lg bg-blue-600 flex items-center justify-center text-white font-bold text-lg shrink-0">C</div>
        <div>
          <div className="text-white font-bold text-base leading-tight">ClinicalOS</div>
          <div className="text-slate-500 text-[10px] leading-tight">Agentic Workflow System</div>
        </div>
      </div>

      {/* Navigation */}
      <nav className="flex-1 flex flex-col gap-0.5">
        <p className="nav-section">Navigation</p>
        {visibleItems.map((item) => (
          <Link
            key={item.href}
            href={item.href}
            className={cn("nav-item", pathname === item.href && "active")}
          >
            <span className="text-base w-5 text-center shrink-0">{item.icon}</span>
            <span>{item.label}</span>
            {item.href === "/icu" && (
              <ICUAlertDot />
            )}
          </Link>
        ))}
      </nav>

      {/* System Status */}
      <div className="px-3 py-3 rounded-lg bg-white/5 mb-3">
        <div className="flex items-center justify-between mb-2">
          <span className="text-xs text-slate-400 font-medium">System Status</span>
          <span className="flex items-center gap-1 text-xs text-emerald-400">
            <span className="w-1.5 h-1.5 rounded-full bg-emerald-400"/>
            Online
          </span>
        </div>
        <div className="space-y-1.5">
          <StatusRow label="DeepSeek-R1" status="active" />
          <StatusRow label="Gemini Flash" status="active" />
          <StatusRow label="ICU Agent" status="active" />
          <StatusRow label="Supabase" status="active" />
        </div>
      </div>

      {/* User Info */}
      {user && (
        <div className="border-t border-white/10 pt-3">
          <div className="flex items-center gap-3 px-2">
            <div className="w-8 h-8 rounded-full bg-blue-600 flex items-center justify-center text-white text-sm font-semibold shrink-0">
              {user.full_name.charAt(0)}
            </div>
            <div className="flex-1 min-w-0">
              <div className="text-white text-xs font-medium truncate">{user.full_name}</div>
              <div className="text-slate-500 text-[10px] capitalize">{getRoleLabel(user.role)}</div>
            </div>
            <button
              onClick={logout}
              className="text-slate-500 hover:text-red-400 text-xs transition p-1"
              title="Sign out"
            >⎋</button>
          </div>
        </div>
      )}
    </aside>
  );
}

function StatusRow({ label, status }: { label: string; status: "active" | "error" | "idle" }) {
  const color = status === "active" ? "bg-emerald-400" : status === "error" ? "bg-red-400" : "bg-amber-400";
  return (
    <div className="flex items-center justify-between">
      <span className="text-slate-500 text-[11px]">{label}</span>
      <span className={`w-1.5 h-1.5 rounded-full ${color}`}/>
    </div>
  );
}

function ICUAlertDot() {
  // Placeholder — real implementation would check ICU status from store
  return null;
}
