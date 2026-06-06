"use client";

import { useTheme } from "next-themes";
import { usePathname, useRouter } from "next/navigation";
import { useAuthStore } from "@/store/auth-store";
import { useUIStore } from "@/store/ui-store";
import { useSetupStore } from "@/store/setup-store";
import { ROLE_LABELS, DEPARTMENT_LABELS } from "@/lib/constants";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuItem,
  DropdownMenuSeparator, DropdownMenuTrigger
} from "@/components/ui/dropdown-menu";
import { Moon, Sun, Menu, LogOut, User, Bot, HeartPulse } from "lucide-react";
import { Sheet, SheetContent, SheetTrigger } from "@/components/ui/sheet";
import { MobileNav } from "./mobile-nav";
import { NotificationPanel } from "./notification-panel";

export function AppHeader() {
  const { theme, setTheme } = useTheme();
  const pathname = usePathname();
  const router = useRouter();
  const user = useAuthStore((s) => s.user);
  const logout = useAuthStore((s) => s.logout);
  const { setMobileNavOpen } = useUIStore();
  const hospitalName = useSetupStore((s) => s.hospitalName);

  const handleLogout = () => {
    logout();
    router.replace("/login");
  };

  const initials =
    user?.full_name
      ?.split(" ")
      .map((w) => w[0])
      .join("")
      .slice(0, 2)
      .toUpperCase() || "U";

  const pageTitle = (() => {
    const seg = pathname.split("/").filter(Boolean);
    if (seg.length === 0) return "Dashboard";
    return seg[seg.length - 1]
      .replace(/-/g, " ")
      .replace(/\b\w/g, (c) => c.toUpperCase());
  })();

  return (
    <header className="sticky top-0 z-30 flex h-14 items-center gap-4 border-b border-border bg-background/80 backdrop-blur-md px-4 md:px-6">
      {/* Mobile menu */}
      <Sheet>
        <SheetTrigger className="md:hidden inline-flex items-center justify-center rounded-md h-9 w-9 hover:bg-accent transition-colors">
          <Menu className="h-5 w-5" />
        </SheetTrigger>
        <SheetContent side="left" className="w-[280px] p-0">
          <MobileNav />
        </SheetContent>
      </Sheet>

      {/* Page title */}
      <div className="flex-1 flex items-center gap-3">
        <h1 className="text-lg font-semibold tracking-tight">{pageTitle}</h1>
        {hospitalName && (
          <Badge variant="secondary" className="hidden sm:inline-flex text-[10px] gap-1 font-semibold">
            <HeartPulse className="h-3 w-3 text-primary" />
            {hospitalName}
          </Badge>
        )}
        <Badge variant="secondary" className="hidden sm:inline-flex text-[10px] gap-1">
          <Bot className="h-3 w-3" /> AI-Powered
        </Badge>
      </div>

      {/* Right actions */}
      <div className="flex items-center gap-2">
        {/* System health */}
        <div className="hidden sm:flex items-center gap-2 mr-2">
          <span className="status-dot status-dot-healthy" />
          <span className="text-xs text-muted-foreground">System Online</span>
        </div>

        {/* Theme toggle */}
        <Button
          variant="ghost"
          size="icon"
          className="h-9 w-9"
          onClick={() => setTheme(theme === "dark" ? "light" : "dark")}
        >
          <Sun className="h-4 w-4 rotate-0 scale-100 transition-all dark:-rotate-90 dark:scale-0" />
          <Moon className="absolute h-4 w-4 rotate-90 scale-0 transition-all dark:rotate-0 dark:scale-100" />
        </Button>

        {/* 🔔 Notification Bell — available to ALL personas */}
        <NotificationPanel />

        {/* User avatar / menu */}
        <DropdownMenu>
          <DropdownMenuTrigger className="flex items-center gap-2 h-9 pl-2 pr-3 rounded-md hover:bg-accent transition-colors">
            <Avatar className="h-7 w-7">
              <AvatarFallback className="bg-primary/10 text-primary text-[10px]">
                {initials}
              </AvatarFallback>
            </Avatar>
            <span className="hidden sm:inline text-sm font-medium">
              {user?.full_name?.split(" ")[0]}
            </span>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" className="w-56">
            <div className="px-2 py-1.5 flex flex-col gap-1">
              <p className="text-sm font-medium">{user?.full_name}</p>
              <p className="text-xs text-muted-foreground">{user?.email}</p>
              <div className="flex gap-1 mt-1">
                <Badge variant="secondary" className="text-[10px]">
                  {user?.role ? ROLE_LABELS[user.role] : ""}
                </Badge>
                <Badge variant="outline" className="text-[10px]">
                  {user?.department ? DEPARTMENT_LABELS[user.department] : ""}
                </Badge>
              </div>
            </div>
            <DropdownMenuSeparator />
            <DropdownMenuItem onClick={() => router.push("/settings/profile")}>
              <User className="mr-2 h-4 w-4" />Profile
            </DropdownMenuItem>
            <DropdownMenuItem onClick={() => router.push("/settings?tab=notifications")}>
              🔔 Notification Preferences
            </DropdownMenuItem>
            <DropdownMenuSeparator />
            <DropdownMenuItem className="text-destructive" onClick={handleLogout}>
              <LogOut className="mr-2 h-4 w-4" />Sign Out
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </div>
    </header>
  );
}
