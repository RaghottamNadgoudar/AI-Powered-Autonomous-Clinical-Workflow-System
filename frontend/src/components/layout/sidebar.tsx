"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { cn } from "@/lib/utils";
import { useAuthStore } from "@/store/auth-store";
import { useUIStore } from "@/store/ui-store";
import { useSetupStore } from "@/store/setup-store";
import { NAV_ITEMS } from "@/config/routes";
import { ROLE_LABELS } from "@/lib/constants";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Separator } from "@/components/ui/separator";
import { HeartPulse, ChevronLeft, LogOut, Layers } from "lucide-react";
import { Button } from "@/components/ui/button";
import { HospitalRole } from "@/types";

// All departments are fully dynamic — every dept routes to /dept/[slug]
const BUILTIN_DEPT_SLUGS = new Set<string>([]);

export function AppSidebar() {
  const pathname = usePathname();
  const user = useAuthStore((s) => s.user);
  const logout = useAuthStore((s) => s.logout);
  const { sidebarCollapsed, toggleSidebar } = useUIStore();
  const hospitalName = useSetupStore((s) => s.hospitalName);
  const departments = useSetupStore((s) => s.departments);
  const sidebarTitle = hospitalName || "Agentic Clinical";

  // Standard nav items filtered by role + department scope
  const visibleItems = NAV_ITEMS.filter((item) => {
    // Role check
    if (item.roles && (!user || !item.roles.includes(user.role))) return false;

    // Department check — only applied for lower roles
    if (item.departments && user) {
      const seniorRoles = [HospitalRole.BOARD, HospitalRole.CMO, HospitalRole.ADMIN, HospitalRole.DEPT_HEAD];
      if (!seniorRoles.includes(user.role)) {
        // Doctor/Nurse/Receptionist — only show if their department matches
        if (!item.departments.includes(user.department?.toLowerCase())) return false;
      }
    }

    return true;
  });

  // All registered departments get dynamic sidebar links → /dept/[slug]
  const customDeptItems = departments
    .filter((d) => !BUILTIN_DEPT_SLUGS.has(d.slug))
    .map((d) => ({
      label: d.display_name || d.slug.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase()),
      href: `/dept/${d.slug}`,
      icon: Layers,
      slug: d.slug,
      isCustom: true,
    }))
    .filter((d) => {
      // Board/CMO/Admin see all custom depts; others only see their own
      if (!user) return false;
      if ([HospitalRole.BOARD, HospitalRole.CMO, HospitalRole.ADMIN, HospitalRole.DEPT_HEAD].includes(user.role)) {
        return true;
      }
      // For doctors/nurses/receptionist — show only if their department matches
      return user.department.toLowerCase() === d.slug.toLowerCase();
    });

  const initials = user?.full_name
    ?.split(" ")
    .map((w) => w[0])
    .join("")
    .slice(0, 2)
    .toUpperCase() || "U";

  return (
    <aside
      className={cn(
        "hidden md:flex flex-col border-r border-sidebar-border bg-sidebar transition-all duration-300 h-screen sticky top-0",
        sidebarCollapsed ? "w-[68px]" : "w-[260px]"
      )}
    >
      {/* Header */}
      <div className={cn(
        "flex items-center border-b border-sidebar-border",
        sidebarCollapsed ? "justify-center px-0 py-3" : "gap-3 px-4 py-4"
      )}>
        {sidebarCollapsed ? (
          <Button
            variant="ghost"
            size="icon"
            className="h-8 w-8"
            onClick={toggleSidebar}
            title="Expand sidebar"
          >
            <ChevronLeft className="h-4 w-4 rotate-180" />
          </Button>
        ) : (
          <>
            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-primary/10">
              <HeartPulse className="h-5 w-5 text-primary" />
            </div>
            <div className="flex flex-col overflow-hidden">
              <span className="text-sm font-bold tracking-tight truncate">{sidebarTitle}</span>
              <span className="text-[10px] text-muted-foreground">AI Hospital OS</span>
            </div>
            <Button
              variant="ghost"
              size="icon"
              className="ml-auto h-7 w-7 shrink-0"
              onClick={toggleSidebar}
              title="Collapse sidebar"
            >
              <ChevronLeft className="h-4 w-4" />
            </Button>
          </>
        )}
      </div>

      {/* Nav Items */}
      <ScrollArea className="flex-1 py-2">
        <nav className="flex flex-col gap-0.5 px-2">
          {/* Standard nav items */}
          {visibleItems.map((item) => {
            const Icon = item.icon;
            const isActive = pathname === item.href || pathname.startsWith(item.href + "/");
            return (
              <Link
                key={item.href}
                href={item.href}
                className={cn(
                  "flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition-all hover:bg-sidebar-accent",
                  isActive
                    ? "bg-sidebar-accent text-sidebar-primary shadow-sm"
                    : "text-sidebar-foreground/70 hover:text-sidebar-foreground"
                )}
              >
                <Icon className={cn("h-4.5 w-4.5 shrink-0", isActive && "text-primary")} />
                {!sidebarCollapsed && <span className="truncate">{item.label}</span>}
              </Link>
            );
          })}

          {/* Custom department divider + items */}
          {customDeptItems.length > 0 && (
            <>
              {!sidebarCollapsed && (
                <p className="px-3 pt-3 pb-1 text-[10px] font-semibold text-muted-foreground uppercase tracking-widest">
                  Custom Depts
                </p>
              )}
              {sidebarCollapsed && <div className="my-1 border-t border-sidebar-border/50" />}
              {customDeptItems.map((item) => {
                const isActive = pathname === item.href || pathname.startsWith(item.href + "/");
                return (
                  <Link
                    key={item.href}
                    href={item.href}
                    title={sidebarCollapsed ? item.label : undefined}
                    className={cn(
                      "flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition-all hover:bg-sidebar-accent",
                      isActive
                        ? "bg-sidebar-accent text-sidebar-primary shadow-sm"
                        : "text-sidebar-foreground/70 hover:text-sidebar-foreground"
                    )}
                  >
                    <Layers className={cn("h-4.5 w-4.5 shrink-0", isActive && "text-primary")} />
                    {!sidebarCollapsed && (
                      <span className="truncate">{item.label}</span>
                    )}
                  </Link>
                );
              })}
            </>
          )}
        </nav>
      </ScrollArea>

      {/* User Profile */}
      <Separator />
      <div className={cn("p-3", sidebarCollapsed ? "flex justify-center" : "")}>
        {sidebarCollapsed ? (
          <Avatar className="h-9 w-9">
            <AvatarFallback className="bg-primary/10 text-primary text-xs">{initials}</AvatarFallback>
          </Avatar>
        ) : (
          <div className="flex items-center gap-3">
            <Avatar className="h-9 w-9 shrink-0">
              <AvatarFallback className="bg-primary/10 text-primary text-xs">{initials}</AvatarFallback>
            </Avatar>
            <div className="flex-1 overflow-hidden">
              <p className="text-sm font-medium truncate">{user?.full_name}</p>
              <p className="text-[11px] text-muted-foreground truncate">
                {user?.role ? ROLE_LABELS[user.role] : ""}
              </p>
            </div>
            <Button variant="ghost" size="icon" className="h-8 w-8 shrink-0" onClick={logout}>
              <LogOut className="h-4 w-4" />
            </Button>
          </div>
        )}
      </div>
    </aside>
  );
}
