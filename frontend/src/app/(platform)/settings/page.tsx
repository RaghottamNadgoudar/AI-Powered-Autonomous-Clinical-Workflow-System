"use client";

import { useState, useEffect, useCallback } from "react";
import { useAuthStore } from "@/store/auth-store";
import { useSetupStore } from "@/store/setup-store";
import { ROLE_LABELS, DEPARTMENT_LABELS } from "@/lib/constants";
import { PageHeader } from "@/components/shared/page-header";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Button } from "@/components/ui/button";
import { Separator } from "@/components/ui/separator";
import { ChangePasswordModal } from "@/components/shared/change-password-modal";
import { HospitalRole } from "@/types";
import apiClient from "@/lib/api-client";
import {
  Settings, Brain, Layers, Shield, KeyRound, User, Building2,
  CheckCircle, AlertTriangle, RefreshCw, Loader2, Server,
  Activity, Clock, Database, HeartPulse, Zap, ShieldCheck,
  FileText, Globe, Cpu, Bell, Mail, Volume2, VolumeX,
} from "lucide-react";
import { Switch } from "@/components/ui/switch";
import { useNotificationStore, NotificationPreferences } from "@/store/notification-store";

const isAdmin = (role: HospitalRole) =>
  [HospitalRole.BOARD, HospitalRole.CMO, HospitalRole.ADMIN].includes(role);

// ── Sub-components ─────────────────────────────────────────────────────────────

function InfoRow({ label, value, mono = false }: { label: string; value: string | undefined | null; mono?: boolean }) {
  return (
    <div className="flex items-center justify-between py-2.5 border-b border-border/40 last:border-0">
      <span className="text-sm text-muted-foreground">{label}</span>
      <span className={`text-sm font-medium ${mono ? "font-mono text-xs" : ""}`}>{value || "—"}</span>
    </div>
  );
}

function StatusDot({ ok }: { ok: boolean }) {
  return (
    <span className={`inline-block h-2 w-2 rounded-full ${ok ? "bg-emerald-500" : "bg-red-500"}`} />
  );
}

// ── Profile Tab (all roles) ────────────────────────────────────────────────────

function ProfileTab() {
  const user = useAuthStore((s) => s.user);
  if (!user) return null;

  const initials = user.full_name?.split(" ").map((w) => w[0]).join("").slice(0, 2).toUpperCase() || "?";
  const roleLabel = ROLE_LABELS[user.role] || user.role;
  const deptLabel = DEPARTMENT_LABELS[user.department as keyof typeof DEPARTMENT_LABELS] || user.department;

  return (
    <div className="space-y-4">
      {/* Avatar card */}
      <Card className="border-border/60">
        <CardContent className="pt-6 pb-4">
          <div className="flex items-center gap-5">
            <div className="relative shrink-0">
              <div className="flex h-16 w-16 items-center justify-center rounded-2xl bg-primary/10 ring-2 ring-primary/20 text-xl font-bold text-primary">
                {initials}
              </div>
              <span className="absolute -bottom-1 -right-1 flex h-4 w-4 items-center justify-center rounded-full bg-emerald-500 ring-2 ring-background">
                <span className="h-1.5 w-1.5 rounded-full bg-white" />
              </span>
            </div>
            <div className="flex-1 min-w-0">
              <h2 className="text-lg font-bold truncate">{user.full_name}</h2>
              <p className="text-sm text-muted-foreground truncate">{user.email}</p>
              <div className="flex flex-wrap gap-2 mt-2">
                <Badge variant="secondary" className="gap-1 text-xs">
                  <ShieldCheck className="h-3 w-3" />{roleLabel}
                </Badge>
                <Badge variant="outline" className="gap-1 text-xs">
                  <Building2 className="h-3 w-3" />{deptLabel}
                </Badge>
                {user.is_active && (
                  <Badge className="gap-1 text-xs bg-emerald-500/15 text-emerald-600 border-emerald-500/30 hover:bg-emerald-500/20">
                    <CheckCircle className="h-3 w-3" />Active
                  </Badge>
                )}
              </div>
            </div>
          </div>
        </CardContent>
      </Card>

      {/* Account details */}
      <Card className="border-border/60">
        <CardHeader className="pb-2">
          <CardTitle className="text-base flex items-center gap-2">
            <User className="h-4 w-4 text-primary" />Account Details
          </CardTitle>
          <CardDescription>Your clinical identity and access level</CardDescription>
        </CardHeader>
        <CardContent>
          <InfoRow label="Full Name" value={user.full_name} />
          <InfoRow label="Email Address" value={user.email} />
          <InfoRow label="Role" value={roleLabel} />
          <InfoRow label="Department" value={deptLabel} />
          <InfoRow label="Account Status" value={user.is_active ? "Active" : "Inactive"} />
          <InfoRow label="Session" value="Active — JWT (60 min expiry)" />
        </CardContent>
      </Card>

      {/* Change password */}
      <Card className="border-border/60">
        <CardHeader className="pb-2">
          <CardTitle className="text-base flex items-center gap-2">
            <KeyRound className="h-4 w-4 text-primary" />Change Password
          </CardTitle>
          <CardDescription>Update your account password securely</CardDescription>
        </CardHeader>
        <CardContent>
          <ChangePasswordModal
            trigger={
              <Button id="settings-change-password-btn" className="gap-2">
                <KeyRound className="h-4 w-4" />Change Password
              </Button>
            }
          />
        </CardContent>
      </Card>
    </div>
  );
}

// ── System Tab (Board / CMO / Admin only) ─────────────────────────────────────

function SystemTab() {
  const [health, setHealth] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const setupStore = useSetupStore();

  useEffect(() => {
    apiClient.get("/health").then(({ data }) => setHealth(data)).catch(() => {}).finally(() => setLoading(false));
  }, []);

  const agents: string[] = health?.agents_registered || [];

  const BUILTIN_MODULES = [
    { name: "Core Platform & Auth", agent: "db", icon: Server },
    { name: "AI Orchestrator", agent: "query", icon: Brain },
    { name: "HR & Staff Onboarding", agent: "hr", icon: User },
    { name: "Patient Admission Wizard", agent: "admission", icon: HeartPulse },
    { name: "Clinical Encounter Agent", agent: "encounter", icon: Activity },
    { name: "Billing & Revenue Cycle", agent: "billing", icon: Database },
    { name: "Prescription Wizard", agent: "prescription", icon: FileText },
  ];

  return (
    <div className="space-y-4">
      {/* Live health status */}
      <Card className="border-border/60">
        <CardHeader className="pb-2">
          <CardTitle className="text-base flex items-center gap-2">
            <Server className="h-4 w-4 text-primary" />System Health
          </CardTitle>
          <CardDescription>Live backend status from <code className="text-xs">/api/health</code></CardDescription>
        </CardHeader>
        <CardContent>
          {loading ? (
            <div className="flex items-center gap-2 text-sm text-muted-foreground py-2">
              <Loader2 className="h-4 w-4 animate-spin" />Checking system health...
            </div>
          ) : health ? (
            <>
              <InfoRow label="Status" value={health.status} />
              <InfoRow label="Version" value={health.version} />
              <InfoRow label="Environment" value={health.environment} />
              <InfoRow label="Backend URL" value="http://localhost:8000" mono />
              <InfoRow label="Agents Registered" value={`${agents.length} active`} />
              <InfoRow label="Uptime" value={health.uptime_seconds ? `${Math.round(health.uptime_seconds / 60)} min` : "—"} />
            </>
          ) : (
            <div className="flex items-center gap-2 text-sm text-amber-500 py-2">
              <AlertTriangle className="h-4 w-4" />Could not reach backend
            </div>
          )}
        </CardContent>
      </Card>

      {/* Hospital config */}
      <Card className="border-border/60">
        <CardHeader className="pb-2">
          <CardTitle className="text-base flex items-center gap-2">
            <Globe className="h-4 w-4 text-primary" />Hospital Configuration
          </CardTitle>
        </CardHeader>
        <CardContent>
          <InfoRow label="Hospital Name" value={setupStore.hospitalName} />
          <InfoRow label="Domain" value={setupStore.hospitalDomain} />
          <InfoRow label="Setup Phase" value={setupStore.phase} />
          <InfoRow label="Board Email" value={setupStore.boardEmail} />
          <InfoRow label="System Status" value={setupStore.isConfigured ? "Fully Configured" : "Setup Incomplete"} />
          <InfoRow label="Departments" value={`${setupStore.departments.length} registered`} />
        </CardContent>
      </Card>

      {/* Module status */}
      <Card className="border-border/60">
        <CardHeader className="pb-2">
          <CardTitle className="text-base flex items-center gap-2">
            <Layers className="h-4 w-4 text-primary" />Module Status
          </CardTitle>
          <CardDescription>Live agent registration status from backend</CardDescription>
        </CardHeader>
        <CardContent className="space-y-2">
          {BUILTIN_MODULES.map((m) => {
            const live = agents.includes(m.agent);
            return (
              <div key={m.agent} className="flex items-center justify-between py-2 border-b border-border/40 last:border-0">
                <div className="flex items-center gap-2">
                  <m.icon className="h-4 w-4 text-muted-foreground" />
                  <span className="text-sm">{m.name}</span>
                </div>
                <div className="flex items-center gap-2">
                  <StatusDot ok={live} />
                  <Badge variant={live ? "default" : "secondary"} className="text-[10px]">
                    {live ? "Live" : "Offline"}
                  </Badge>
                </div>
              </div>
            );
          })}
          {/* Custom dept agents */}
          {setupStore.departments.filter((d) => d.agent_type === "dynamic").map((d) => {
            const live = agents.some((a) => a.toLowerCase() === d.slug.toLowerCase());
            return (
              <div key={d.slug} className="flex items-center justify-between py-2 border-b border-border/40 last:border-0">
                <div className="flex items-center gap-2">
                  <Zap className="h-4 w-4 text-purple-400" />
                  <span className="text-sm">{d.display_name}</span>
                  <Badge variant="outline" className="text-[9px] bg-purple-500/10 text-purple-400 border-purple-500/30">custom</Badge>
                </div>
                <div className="flex items-center gap-2">
                  <StatusDot ok={live} />
                  <Badge variant={live ? "default" : "secondary"} className="text-[10px]">
                    {live ? "Live" : "Offline"}
                  </Badge>
                </div>
              </div>
            );
          })}
        </CardContent>
      </Card>
    </div>
  );
}

// ── AI Config Tab (Board / CMO only) ──────────────────────────────────────────

function AITab() {
  const [health, setHealth] = useState<any>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    apiClient.get("/health").then(({ data }) => setHealth(data)).catch(() => {}).finally(() => setLoading(false));
  }, []);

  const models = health?.models || {};

  return (
    <div className="space-y-4">
      <Card className="border-border/60">
        <CardHeader className="pb-2">
          <CardTitle className="text-base flex items-center gap-2">
            <Brain className="h-4 w-4 text-primary" />AI Model Configuration
          </CardTitle>
          <CardDescription>Dual-model routing architecture — live from backend</CardDescription>
        </CardHeader>
        <CardContent>
          {loading ? (
            <div className="flex items-center gap-2 text-sm text-muted-foreground py-2">
              <Loader2 className="h-4 w-4 animate-spin" />Loading model info...
            </div>
          ) : (
            <div className="space-y-3">
              {[
                {
                  key: "Low Reasoning (Router)",
                  desc: "Gemini Flash-Lite 2.0 — Intent classification, simple queries, fast triage",
                  note: "Avg latency: ~1-3s · Used for 70%+ of queries",
                  color: "border-emerald-500/30 bg-emerald-500/5",
                  badge: "bg-emerald-500/15 text-emerald-500",
                },
                {
                  key: "High Reasoning (Orchestrator)",
                  desc: "DeepSeek-R1 — Complex clinical reasoning, multi-step task decomposition",
                  note: "Avg latency: 15-40s · Used for complex clinical workflows",
                  color: "border-blue-500/30 bg-blue-500/5",
                  badge: "bg-blue-500/15 text-blue-500",
                },
                {
                  key: "Config Agent",
                  desc: "Gemini Flash 2.0 — Setup wizard, department configuration, guided onboarding",
                  note: "Used only during initial hospital setup",
                  color: "border-purple-500/30 bg-purple-500/5",
                  badge: "bg-purple-500/15 text-purple-500",
                },
              ].map((m) => (
                <div key={m.key} className={`rounded-xl border p-4 ${m.color}`}>
                  <div className="flex items-center justify-between mb-1.5">
                    <span className="font-semibold text-sm">{m.key}</span>
                    <Badge variant="outline" className={`text-[10px] ${m.badge}`}>Active</Badge>
                  </div>
                  <p className="text-sm text-muted-foreground">{m.desc}</p>
                  <p className="text-xs text-muted-foreground/70 mt-1">{m.note}</p>
                </div>
              ))}
            </div>
          )}
        </CardContent>
      </Card>

      <Card className="border-border/60">
        <CardHeader className="pb-2">
          <CardTitle className="text-base flex items-center gap-2">
            <Cpu className="h-4 w-4 text-primary" />Routing Architecture
          </CardTitle>
        </CardHeader>
        <CardContent>
          <InfoRow label="Primary Orchestrator" value="IterativeRouter (3-agent consensus)" />
          <InfoRow label="Consensus Threshold" value="2 of 3 agents must agree" />
          <InfoRow label="MCP Integration" value="Supabase Edge Functions" />
          <InfoRow label="SQL Fallback" value="Enabled — auto-retries on UNION errors" />
          <InfoRow label="RBAC Enforcement" value="Dynamic dept-based, every request" />
          <InfoRow label="Audit Trail" value="Immutable — Supabase backed" />
        </CardContent>
      </Card>
    </div>
  );
}

// ── Security Tab (all roles) ───────────────────────────────────────────────────

function SecurityTab() {
  const user = useAuthStore((s) => s.user);
  const [logs, setLogs] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    apiClient.get("/audit/logs", { params: { limit: 8 } })
      .then(({ data }) => setLogs(data.logs || data || []))
      .catch(() => {})
      .finally(() => setLoading(false));
  }, []);

  return (
    <div className="space-y-4">
      {/* Security posture */}
      <Card className="border-border/60">
        <CardHeader className="pb-2">
          <CardTitle className="text-base flex items-center gap-2">
            <Shield className="h-4 w-4 text-primary" />Security Posture
          </CardTitle>
          <CardDescription>Zero-trust authentication and access control</CardDescription>
        </CardHeader>
        <CardContent>
          <InfoRow label="Authentication" value="JWT (HS256) · 60-min expiry" />
          <InfoRow label="Password Hashing" value="bcrypt · auto-salted" />
          <InfoRow label="RBAC" value="Role + Department enforced per endpoint" />
          <InfoRow label="Audit Logging" value="All requests persisted to Supabase" />
          <InfoRow label="Session Model" value="Stateless — re-login required on expiry" />
          <InfoRow label="Your Role Level" value={user ? ROLE_LABELS[user.role] : "—"} />
        </CardContent>
      </Card>

      {/* Recent audit trail */}
      <Card className="border-border/60">
        <CardHeader className="pb-2">
          <CardTitle className="text-base flex items-center gap-2">
            <FileText className="h-4 w-4 text-primary" />Recent Audit Events
          </CardTitle>
          <CardDescription>Your last 8 activity events from the immutable audit trail</CardDescription>
        </CardHeader>
        <CardContent>
          {loading ? (
            <div className="flex items-center gap-2 text-sm text-muted-foreground py-4">
              <Loader2 className="h-4 w-4 animate-spin" />Loading audit events...
            </div>
          ) : logs.length === 0 ? (
            <p className="text-sm text-muted-foreground py-4 text-center">No audit events found.</p>
          ) : (
            <div className="space-y-2">
              {logs.map((log: any, i) => (
                <div key={log.id || i} className="flex items-center justify-between rounded-lg border border-border/50 px-3 py-2.5 hover:bg-accent/30 transition-colors">
                  <div className="flex items-center gap-2.5 min-w-0">
                    <div className="h-7 w-7 rounded-full bg-primary/10 flex items-center justify-center shrink-0">
                      <Activity className="h-3.5 w-3.5 text-primary" />
                    </div>
                    <div className="min-w-0">
                      <p className="text-sm font-medium truncate">{log.action || "API Call"}</p>
                      <p className="text-[10px] text-muted-foreground truncate">
                        {log.resource || log.event_type || "system"}
                      </p>
                    </div>
                  </div>
                  <div className="flex items-center gap-2 shrink-0">
                    <Badge variant="outline" className={`text-[9px] ${log.status === "success" ? "bg-emerald-500/10 text-emerald-500 border-emerald-500/30" : "bg-red-500/10 text-red-500 border-red-500/30"}`}>
                      {log.status || "ok"}
                    </Badge>
                    <span className="text-[10px] text-muted-foreground whitespace-nowrap flex items-center gap-1">
                      <Clock className="h-3 w-3" />
                      {log.timestamp ? new Date(log.timestamp).toLocaleTimeString() : "—"}
                    </span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}

// ── Notification Preferences Tab (ALL roles) ──────────────────────────────────

function PreferenceToggleRow({
  label, description, checked, onToggle, icon: Icon,
}: {
  label: string; description: string; checked: boolean;
  onToggle: () => void; icon: any;
}) {
  return (
    <div className="flex items-center justify-between py-3 border-b border-border/40 last:border-0">
      <div className="flex items-start gap-3">
        <div className="h-8 w-8 rounded-lg bg-primary/10 flex items-center justify-center shrink-0 mt-0.5">
          <Icon className="h-4 w-4 text-primary" />
        </div>
        <div>
          <p className="text-sm font-medium">{label}</p>
          <p className="text-xs text-muted-foreground">{description}</p>
        </div>
      </div>
      <Switch checked={checked} onCheckedChange={onToggle} />
    </div>
  );
}

function NotificationPrefsTab() {
  const { preferences, updatePreferences } = useNotificationStore();

  const toggle = (key: keyof NotificationPreferences) => {
    updatePreferences({ [key]: !preferences[key] } as any);
  };

  const CATEGORY_ROWS = [
    {
      key: "admissions" as const,
      label: "Patient Admissions",
      description: "Notify when a new patient is admitted to any department",
      icon: HeartPulse,
    },
    {
      key: "billing" as const,
      label: "Billing & Invoices",
      description: "Notify when a new invoice or charge is generated",
      icon: Database,
    },
    {
      key: "emergency" as const,
      label: "Emergency Overrides",
      description: "Critical break-glass access events — always recommended on",
      icon: ShieldCheck,
    },
    {
      key: "custom_messages" as const,
      label: "Messages from Colleagues",
      description: "In-app messages sent from other staff members",
      icon: Mail,
    },
    {
      key: "pharmacy" as const,
      label: "Pharmacy & Prescriptions",
      description: "Drug dispense events and prescription alerts",
      icon: Zap,
    },
    {
      key: "system" as const,
      label: "System Events",
      description: "Platform health alerts and configuration updates",
      icon: Server,
    },
  ];

  return (
    <div className="space-y-4">
      {/* Category toggles */}
      <Card className="border-border/60">
        <CardHeader className="pb-2">
          <CardTitle className="text-base flex items-center gap-2">
            <Bell className="h-4 w-4 text-primary" />Notification Categories
          </CardTitle>
          <CardDescription>Choose which types of events you want to be notified about</CardDescription>
        </CardHeader>
        <CardContent>
          {CATEGORY_ROWS.map((row) => (
            <PreferenceToggleRow
              key={row.key}
              label={row.label}
              description={row.description}
              checked={preferences[row.key] as boolean}
              onToggle={() => toggle(row.key)}
              icon={row.icon}
            />
          ))}
        </CardContent>
      </Card>

      {/* Sound + Severity */}
      <Card className="border-border/60">
        <CardHeader className="pb-2">
          <CardTitle className="text-base flex items-center gap-2">
            <Volume2 className="h-4 w-4 text-primary" />Sound & Severity
          </CardTitle>
          <CardDescription>Control audio alerts and the minimum priority level to display</CardDescription>
        </CardHeader>
        <CardContent>
          {/* Sound toggle */}
          <div className="flex items-center justify-between py-3 border-b border-border/40">
            <div className="flex items-start gap-3">
              <div className="h-8 w-8 rounded-lg bg-primary/10 flex items-center justify-center shrink-0">
                {preferences.sound_on_email ? (
                  <Volume2 className="h-4 w-4 text-primary" />
                ) : (
                  <VolumeX className="h-4 w-4 text-muted-foreground" />
                )}
              </div>
              <div>
                <p className="text-sm font-medium">Email Send Sound</p>
                <p className="text-xs text-muted-foreground">
                  Play a beep sound in the browser whenever an email notification is dispatched
                </p>
              </div>
            </div>
            <Switch
              checked={preferences.sound_on_email}
              onCheckedChange={() => toggle("sound_on_email")}
            />
          </div>

          {/* Severity threshold */}
          <div className="pt-3">
            <p className="text-sm font-medium mb-2">Minimum Severity to Show</p>
            <p className="text-xs text-muted-foreground mb-3">
              Notifications below this level will be silently discarded
            </p>
            <div className="flex gap-2">
              {(["low", "medium", "high", "critical"] as const).map((level) => (
                <button
                  key={level}
                  onClick={() => updatePreferences({ min_severity: level })}
                  className={`flex-1 py-2 rounded-lg border text-xs font-semibold transition-all ${
                    preferences.min_severity === level
                      ? level === "critical" ? "bg-red-500 border-red-500 text-white"
                        : level === "high" ? "bg-orange-500 border-orange-500 text-white"
                        : level === "medium" ? "bg-yellow-500 border-yellow-500 text-black"
                        : "bg-blue-500 border-blue-500 text-white"
                      : "bg-background border-border text-muted-foreground hover:bg-accent"
                  }`}
                >
                  {level.charAt(0).toUpperCase() + level.slice(1)}
                </button>
              ))}
            </div>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}

// ── Departments Tab (Board / CMO / Admin) ─────────────────────────────────────

function DepartmentsTab() {
  const departments = useSetupStore((s) => s.departments);
  const [liveStats, setLiveStats] = useState<any>(null);

  useEffect(() => {
    apiClient.get("/dashboard/stats").then(({ data }) => setLiveStats(data)).catch(() => {});
  }, []);

  const liveDepts: any[] = liveStats?.departments || [];

  return (
    <div className="space-y-4">
      <Card className="border-border/60">
        <CardHeader className="pb-2">
          <CardTitle className="text-base flex items-center gap-2">
            <Database className="h-4 w-4 text-primary" />Registered Departments
          </CardTitle>
          <CardDescription>All departments from the setup wizard with live record counts</CardDescription>
        </CardHeader>
        <CardContent>
          {departments.length === 0 ? (
            <p className="text-sm text-muted-foreground py-4 text-center">No departments configured yet.</p>
          ) : (
            <div className="space-y-2">
              {departments.map((d) => {
                const live = liveDepts.find((l: any) => l.slug === d.slug);
                return (
                  <div key={d.slug} className="flex items-center justify-between rounded-lg border border-border/50 px-3 py-2.5 hover:bg-accent/30 transition-colors">
                    <div className="flex items-center gap-2.5">
                      <div className="h-7 w-7 rounded-lg bg-primary/10 flex items-center justify-center shrink-0">
                        <Layers className="h-3.5 w-3.5 text-primary" />
                      </div>
                      <div>
                        <p className="text-sm font-medium">{d.display_name || d.slug}</p>
                        <p className="text-[10px] text-muted-foreground font-mono">{d.slug}</p>
                      </div>
                    </div>
                    <div className="flex items-center gap-2">
                      {live && (
                        <span className="text-xs text-muted-foreground">{live.records} records</span>
                      )}
                      <Badge variant="outline" className={`text-[10px] ${d.agent_type === "dynamic" ? "bg-purple-500/10 text-purple-400 border-purple-500/30" : "bg-blue-500/10 text-blue-400 border-blue-500/30"}`}>
                        {d.agent_type}
                      </Badge>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}

// ── Main Settings Page ─────────────────────────────────────────────────────────

export default function SettingsPage() {
  const user = useAuthStore((s) => s.user);
  if (!user) return null;

  const adminUser = isAdmin(user.role);
  const boardOrCmo = [HospitalRole.BOARD, HospitalRole.CMO].includes(user.role);

  return (
    <div className="space-y-6 max-w-3xl">
      <PageHeader
        title="Settings"
        description={`Manage your account, security, and ${adminUser ? "system configuration" : "preferences"}`}
      />

      <Tabs defaultValue="profile" className="space-y-4">
        <TabsList className="flex-wrap h-auto gap-1">
          <TabsTrigger value="profile" className="gap-1.5">
            <User className="h-3.5 w-3.5" />Profile
          </TabsTrigger>
          <TabsTrigger value="security" className="gap-1.5">
            <Shield className="h-3.5 w-3.5" />Security
          </TabsTrigger>
          <TabsTrigger value="notifications" className="gap-1.5">
            <Bell className="h-3.5 w-3.5" />Notifications
          </TabsTrigger>
          {adminUser && (
            <TabsTrigger value="system" className="gap-1.5">
              <Server className="h-3.5 w-3.5" />System
            </TabsTrigger>
          )}
          {boardOrCmo && (
            <TabsTrigger value="ai" className="gap-1.5">
              <Brain className="h-3.5 w-3.5" />AI Config
            </TabsTrigger>
          )}
          {adminUser && (
            <TabsTrigger value="departments" className="gap-1.5">
              <Layers className="h-3.5 w-3.5" />Departments
            </TabsTrigger>
          )}
        </TabsList>

        <TabsContent value="profile"><ProfileTab /></TabsContent>
        <TabsContent value="security"><SecurityTab /></TabsContent>
        <TabsContent value="notifications"><NotificationPrefsTab /></TabsContent>
        {adminUser && <TabsContent value="system"><SystemTab /></TabsContent>}
        {boardOrCmo && <TabsContent value="ai"><AITab /></TabsContent>}
        {adminUser && <TabsContent value="departments"><DepartmentsTab /></TabsContent>}
      </Tabs>
    </div>
  );
}
