"use client";

import { useState, useEffect, useCallback } from "react";
import { PageHeader } from "@/components/shared/page-header";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { cn } from "@/lib/utils";
import {
  Search, UserCog, Users, Clock, Phone, RefreshCw, Loader2,
  AlertTriangle, Bot, MessageSquare, UserPlus,
} from "lucide-react";
import apiClient from "@/lib/api-client";
import { useAuthStore } from "@/store/auth-store";

interface StaffMember {
  staff_id?: string;
  id?: string;
  full_name?: string;
  name?: string;
  role?: string;
  department?: string;
  specialization?: string;
  email?: string;
  phone?: string;
  status?: string;
  shift?: string;
  is_active?: boolean;
}

const statusBadge = (status: string | undefined) => {
  if (!status) return "secondary";
  const s = status.toLowerCase();
  if (s === "on-duty" || s === "active") return "default";
  return "secondary";
};

const statusClass = (status: string | undefined) => {
  const s = (status || "").toLowerCase();
  if (s === "on-duty" || s === "active") return "bg-emerald-500/15 text-emerald-400 border-emerald-500/30";
  if (s === "on-call") return "bg-yellow-500/15 text-yellow-400 border-yellow-500/30";
  return "bg-gray-500/15 text-gray-400 border-gray-500/30";
};

const AI_QUERIES = [
  "Add new doctor",
  "List all nurses on duty",
  "Who is the attending physician for ICU?",
  "Staff count by department",
  "Add new staff member",
];

export default function StaffPage() {
  const [staff, setStaff] = useState<StaffMember[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const user = useAuthStore((s) => s.user);

  const fetchStaff = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const { data } = await apiClient.get("/hr/staff");
      // HR route returns { staff: [...] } or an array
      const list = Array.isArray(data) ? data : (data.staff || data.result || []);
      setStaff(list);
    } catch (e: any) {
      const status = e?.response?.status;
      if (status === 403) {
        setError("Staff directory requires Board or CMO access. Use AI assistant to query staff information.");
      } else {
        setError(e?.response?.data?.detail || e?.message || "Failed to load staff data");
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { fetchStaff(); }, [fetchStaff]);

  const getName = (s: StaffMember) => s.full_name || s.name || "Unknown";
  const getId = (s: StaffMember) => s.staff_id || s.id || "";
  const getStatus = (s: StaffMember) => s.status || (s.is_active ? "active" : "inactive");

  const filtered = staff.filter((s) =>
    getName(s).toLowerCase().includes(search.toLowerCase()) ||
    (s.department || "").toLowerCase().includes(search.toLowerCase()) ||
    (s.role || "").toLowerCase().includes(search.toLowerCase())
  );

  const onDuty = staff.filter((s) => {
    const st = getStatus(s).toLowerCase();
    return st === "on-duty" || st === "active";
  }).length;
  const onCall = staff.filter((s) => getStatus(s).toLowerCase() === "on-call").length;
  const offDuty = staff.filter((s) => {
    const st = getStatus(s).toLowerCase();
    return st === "off-duty" || st === "inactive";
  }).length;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Staff Management"
        description="Live staff directory, roles, departments, and shift status"
      >
        <Button variant="outline" size="sm" className="gap-2" onClick={fetchStaff} disabled={loading}>
          {loading ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="h-3.5 w-3.5" />}
          Refresh
        </Button>
      </PageHeader>

      {/* Stats */}
      {!error && !loading && staff.length > 0 && (
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
          {[
            { label: "Total Staff", value: staff.length, icon: Users, color: "text-primary", bg: "bg-primary/10" },
            { label: "On Duty", value: onDuty, icon: UserCog, color: "text-emerald-400", bg: "bg-emerald-500/10" },
            { label: "On Call", value: onCall, icon: Phone, color: "text-yellow-400", bg: "bg-yellow-500/10" },
            { label: "Off Duty", value: offDuty, icon: Clock, color: "text-muted-foreground", bg: "bg-gray-500/10" },
          ].map((s) => (
            <Card key={s.label} className="hover:shadow-md transition-all border-border/60">
              <CardContent className="p-4 flex items-center gap-3">
                <div className={`h-10 w-10 rounded-xl flex items-center justify-center ${s.bg}`}>
                  <s.icon className={`h-5 w-5 ${s.color}`} />
                </div>
                <div>
                  <p className="text-xs text-muted-foreground">{s.label}</p>
                  <p className="text-2xl font-bold">{s.value}</p>
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      )}

      {loading ? (
        <div className="flex items-center justify-center py-20">
          <Loader2 className="h-8 w-8 animate-spin text-primary" />
          <span className="ml-3 text-muted-foreground text-sm">Loading staff directory...</span>
        </div>
      ) : error ? (
        <Card className="border-amber-500/30 bg-amber-500/5">
          <CardContent className="p-4 text-sm text-amber-600 dark:text-amber-400 flex items-start gap-2">
            <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />
            <span>{error}</span>
          </CardContent>
        </Card>
      ) : staff.length > 0 ? (
        <>
          {/* Search */}
          <div className="relative w-full sm:w-80">
            <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" />
            <Input
              placeholder="Search by name, role, department..."
              className="pl-9"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </div>

          {/* Staff Cards */}
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
            {filtered.map((s) => (
              <Card key={getId(s)} className="hover:shadow-md transition-all border-border/60">
                <CardContent className="p-4">
                  <div className="flex items-start gap-3">
                    <Avatar className="h-10 w-10 shrink-0">
                      <AvatarFallback className="bg-primary/10 text-primary text-xs">
                        {getName(s).split(" ").map((w) => w[0]).join("").slice(0, 2).toUpperCase()}
                      </AvatarFallback>
                    </Avatar>
                    <div className="flex-1 min-w-0">
                      <p className="text-sm font-medium truncate">{getName(s)}</p>
                      {s.role && <p className="text-xs text-muted-foreground">{s.role}</p>}
                      {s.specialization && <p className="text-xs text-muted-foreground">{s.specialization}</p>}
                      <div className="flex flex-wrap items-center gap-2 mt-2">
                        {s.department && (
                          <Badge variant="outline" className="text-[10px]">
                            {s.department.toUpperCase()}
                          </Badge>
                        )}
                        <Badge
                          variant="outline"
                          className={cn("text-[10px]", statusClass(getStatus(s)))}
                        >
                          {getStatus(s)}
                        </Badge>
                        {s.shift && (
                          <span className="text-[10px] text-muted-foreground">{s.shift}</span>
                        )}
                      </div>
                      {s.email && (
                        <p className="text-[11px] text-muted-foreground mt-1 truncate">{s.email}</p>
                      )}
                    </div>
                  </div>
                </CardContent>
              </Card>
            ))}
          </div>

          {filtered.length === 0 && (
            <div className="flex flex-col items-center justify-center py-12 text-center gap-2">
              <Users className="h-10 w-10 text-muted-foreground/30" />
              <p className="text-sm text-muted-foreground">No staff members match your search</p>
            </div>
          )}
        </>
      ) : (
        <Card className="border-border/50 bg-muted/20">
          <CardContent className="py-12 text-center">
            <Users className="h-12 w-12 text-muted-foreground/30 mx-auto mb-3" />
            <p className="text-sm text-muted-foreground">No staff records found.</p>
            <p className="text-xs text-muted-foreground mt-1">Use the AI assistant to add staff or query the directory.</p>
          </CardContent>
        </Card>
      )}

      {/* AI Query Panel */}
      <Card className="border-primary/20 bg-gradient-to-br from-primary/5 to-transparent">
        <CardHeader className="pb-2">
          <CardTitle className="text-base flex items-center gap-2">
            <Bot className="h-4 w-4 text-primary" />
            Ask Clinical AI — Staff Queries
            <Badge variant="outline" className="text-[10px] bg-primary/10 text-primary border-primary/30 ml-1">Live</Badge>
          </CardTitle>
          <p className="text-xs text-muted-foreground">
            Add new staff, query departments, or check schedules via the AI orchestrator
          </p>
        </CardHeader>
        <CardContent>
          <div className="flex flex-wrap gap-2">
            {AI_QUERIES.map((q) => (
              <button key={q}
                onClick={() => window.dispatchEvent(new CustomEvent("open-chat-with-query", { detail: q }))}
                className="flex items-center gap-1.5 text-xs px-3 py-1.5 rounded-full border border-primary/20 bg-primary/5 hover:bg-primary/15 text-primary transition-colors cursor-pointer"
              >
                <MessageSquare className="h-3 w-3" />{q}
              </button>
            ))}
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
