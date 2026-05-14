"use client";

import { useEffect, useState, useCallback } from "react";
import { PageHeader } from "@/components/shared/page-header";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { useAuthStore } from "@/store/auth-store";
import { useSetupStore } from "@/store/setup-store";
import { ROLE_LABELS } from "@/lib/constants";
import { dashboardService, DashboardStats, DashboardKPI, DashboardAlert } from "@/services/dashboard.service";
import {
  BarChart, Bar, LineChart, Line, PieChart, Pie, Cell,
  XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, Legend,
} from "recharts";
import {
  Activity, BedDouble, Clock, Pill, AlertTriangle, TrendingUp,
  Heart, Stethoscope, ShieldAlert, RefreshCw, Loader2, Wind,
  LayoutGrid, Database
} from "lucide-react";

const ICON_MAP: Record<string, any> = {
  activity: Activity,
  bed: BedDouble,
  bed_available: BedDouble,
  clock: Clock,
  pill: Pill,
  alert: AlertTriangle,
  ventilator: Wind,
  default: Activity,
};

const CHART_COLORS = [
  "hsl(var(--chart-1))",
  "hsl(var(--chart-2))",
  "hsl(var(--chart-3))",
  "hsl(var(--chart-4))",
  "hsl(var(--chart-5))",
  "#8b5cf6",
];

const SEVERITY_STYLES: Record<string, string> = {
  critical: "border-red-500/50 bg-red-500/5",
  high: "border-orange-500/50 bg-orange-500/5",
  medium: "border-yellow-500/50 bg-yellow-500/5",
  low: "border-blue-500/50 bg-blue-500/5",
};

const SEVERITY_BADGE: Record<string, string> = {
  critical: "bg-red-500/10 text-red-500 border-red-500/30",
  high: "bg-orange-500/10 text-orange-500 border-orange-500/30",
  medium: "bg-yellow-500/10 text-yellow-500 border-yellow-500/30",
  low: "bg-blue-500/10 text-blue-500 border-blue-500/30",
};

function KPICard({ kpi, index }: { kpi: DashboardKPI; index: number }) {
  const IconComp = ICON_MAP[kpi.icon] || ICON_MAP.default;
  const statusColor =
    kpi.status === "critical"
      ? "text-red-500"
      : kpi.status === "warning"
      ? "text-amber-500"
      : "text-emerald-500";

  return (
    <Card
      className="relative overflow-hidden transition-all duration-300 hover:shadow-lg hover:scale-[1.02] border-border/60"
      style={{ animationDelay: `${index * 80}ms` }}
    >
      <CardContent className="p-5">
        <div className="flex items-start justify-between">
          <div className="space-y-1">
            <p className="text-xs font-medium text-muted-foreground uppercase tracking-wider">
              {kpi.label}
            </p>
            <p className={`text-2xl font-bold ${statusColor}`}>
              {kpi.value}
            </p>
          </div>
          <div
            className={`h-10 w-10 rounded-xl flex items-center justify-center ${
              kpi.status === "critical"
                ? "bg-red-500/10"
                : kpi.status === "warning"
                ? "bg-amber-500/10"
                : "bg-primary/10"
            }`}
          >
            <IconComp
              className={`h-5 w-5 ${
                kpi.status === "critical"
                  ? "text-red-500"
                  : kpi.status === "warning"
                  ? "text-amber-500"
                  : "text-primary"
              }`}
            />
          </div>
        </div>
        {kpi.status && kpi.status !== "normal" && (
          <div className="mt-2">
            <Badge variant="outline" className={`text-[10px] ${SEVERITY_BADGE[kpi.status] || ""}`}>
              {kpi.status === "critical" ? "⚠ Critical" : "⚡ Attention"}
            </Badge>
          </div>
        )}
      </CardContent>
      <div
        className={`absolute bottom-0 left-0 right-0 h-0.5 ${
          kpi.status === "critical"
            ? "bg-red-500"
            : kpi.status === "warning"
            ? "bg-amber-500"
            : "bg-primary/30"
        }`}
      />
    </Card>
  );
}

function AlertCard({ alert }: { alert: DashboardAlert }) {
  return (
    <div className={`p-3 rounded-lg border ${SEVERITY_STYLES[alert.severity] || ""} transition-all`}>
      <div className="flex items-start gap-2">
        <ShieldAlert className={`h-4 w-4 mt-0.5 shrink-0 ${
          alert.severity === "critical" ? "text-red-500" :
          alert.severity === "high" ? "text-orange-500" :
          alert.severity === "medium" ? "text-yellow-500" : "text-blue-500"
        }`} />
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <p className="text-sm font-medium">{alert.title}</p>
            <Badge variant="outline" className={`text-[9px] ${SEVERITY_BADGE[alert.severity] || ""}`}>
              {alert.severity}
            </Badge>
          </div>
          <p className="text-xs text-muted-foreground mt-0.5">{alert.description}</p>
        </div>
      </div>
    </div>
  );
}

const tooltipStyle = {
  background: "hsl(var(--card))",
  border: "1px solid hsl(var(--border))",
  borderRadius: "8px",
  fontSize: "12px",
};

export default function DashboardPage() {
  const user = useAuthStore((s) => s.user);
  const hospitalName = useSetupStore((s) => s.hospitalName);
  const [stats, setStats] = useState<DashboardStats | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const fetchStats = useCallback(async () => {
    try {
      setLoading(true);
      setError(null);
      const data = await dashboardService.getStats();
      setStats(data);
    } catch (err: any) {
      setError(err?.response?.data?.detail || err?.message || "Failed to load dashboard");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchStats();
    // Auto-refresh every 60 seconds
    const interval = setInterval(fetchStats, 60000);
    return () => clearInterval(interval);
  }, [fetchStats]);

  const roleSuffix = stats?.department
    ? ` · ${stats.department.toUpperCase()} Department`
    : "";

  return (
    <div className="space-y-6">
      {/* Hospital branding banner */}
      {hospitalName && (
        <div className="rounded-xl border border-primary/20 bg-gradient-to-r from-primary/8 via-primary/5 to-transparent p-4 flex items-center gap-3">
          <div className="h-9 w-9 rounded-xl bg-primary/15 flex items-center justify-center shrink-0">
            <TrendingUp className="h-5 w-5 text-primary" />
          </div>
          <div>
            <p className="text-sm font-bold text-foreground">{hospitalName} Clinical Intelligence Platform</p>
            <p className="text-xs text-muted-foreground">AI-Orchestrated Autonomous Clinical Workflow System · Live</p>
          </div>
          <Badge variant="secondary" className="ml-auto text-[10px] gap-1">
            <span className="h-1.5 w-1.5 rounded-full bg-emerald-500 inline-block" />
            System Online
          </Badge>
        </div>
      )}

      <div className="flex items-center justify-between">
        <PageHeader
          title={`Welcome back, ${user?.full_name?.split(" ")[0] || "User"}`}
          description={`${user?.role ? ROLE_LABELS[user.role] : ""}${roleSuffix} · Live Dashboard`}
        />
        <button
          onClick={fetchStats}
          disabled={loading}
          className="flex items-center gap-1.5 text-xs text-muted-foreground hover:text-foreground transition-colors px-3 py-1.5 rounded-md border border-border hover:bg-accent"
        >
          {loading ? (
            <Loader2 className="h-3.5 w-3.5 animate-spin" />
          ) : (
            <RefreshCw className="h-3.5 w-3.5" />
          )}
          Refresh
        </button>
      </div>

      {error && (
        <Card className="border-red-500/50 bg-red-500/5">
          <CardContent className="p-4 text-sm text-red-500">{error}</CardContent>
        </Card>
      )}

      {loading && !stats ? (
        <div className="flex items-center justify-center py-20">
          <div className="text-center space-y-3">
            <Loader2 className="h-8 w-8 animate-spin text-primary mx-auto" />
            <p className="text-sm text-muted-foreground">Loading live data...</p>
          </div>
        </div>
      ) : stats ? (
        <>
          {/* KPI Cards */}
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
            {stats.kpis.map((kpi, i) => (
              <KPICard key={kpi.label} kpi={kpi} index={i} />
            ))}
          </div>

          {/* Charts — dynamically rendered based on available chart data */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            {/* Triage Distribution (ER / Board) */}
            {stats.charts.triage_distribution && (
              <Card>
                <CardHeader className="pb-2">
                  <CardTitle className="text-base flex items-center gap-2">
                    <Stethoscope className="h-4 w-4 text-chart-1" />
                    Triage Level Distribution
                  </CardTitle>
                </CardHeader>
                <CardContent>
                  <ResponsiveContainer width="100%" height={260}>
                    <BarChart data={stats.charts.triage_distribution}>
                      <CartesianGrid strokeDasharray="3 3" stroke="hsl(var(--border))" />
                      <XAxis dataKey="level" tick={{ fontSize: 12 }} stroke="hsl(var(--muted-foreground))" />
                      <YAxis tick={{ fontSize: 12 }} stroke="hsl(var(--muted-foreground))" />
                      <Tooltip contentStyle={tooltipStyle} />
                      <Bar dataKey="count" radius={[6, 6, 0, 0]} name="Patients">
                        {stats.charts.triage_distribution.map((_, i) => (
                          <Cell key={i} fill={CHART_COLORS[i % CHART_COLORS.length]} />
                        ))}
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                </CardContent>
              </Card>
            )}

            {/* ICU Bed Status (Pie) */}
            {stats.charts.icu_bed_status && (
              <Card>
                <CardHeader className="pb-2">
                  <CardTitle className="text-base flex items-center gap-2">
                    <BedDouble className="h-4 w-4 text-chart-2" />
                    ICU Bed Status
                  </CardTitle>
                </CardHeader>
                <CardContent>
                  <ResponsiveContainer width="100%" height={260}>
                    <PieChart>
                      <Pie
                        data={stats.charts.icu_bed_status}
                        cx="50%"
                        cy="50%"
                        innerRadius={60}
                        outerRadius={100}
                        dataKey="count"
                        nameKey="status"
                        label={({ name, value }) => `${name}: ${value}`}
                        labelLine={false}
                      >
                        {stats.charts.icu_bed_status.map((_, i) => (
                          <Cell key={i} fill={CHART_COLORS[i % CHART_COLORS.length]} />
                        ))}
                      </Pie>
                      <Tooltip contentStyle={tooltipStyle} />
                      <Legend iconType="circle" wrapperStyle={{ fontSize: "12px" }} />
                    </PieChart>
                  </ResponsiveContainer>
                </CardContent>
              </Card>
            )}

            {/* Disposition Breakdown */}
            {stats.charts.disposition_breakdown && (
              <Card>
                <CardHeader className="pb-2">
                  <CardTitle className="text-base flex items-center gap-2">
                    <Activity className="h-4 w-4 text-chart-3" />
                    Patient Disposition
                  </CardTitle>
                </CardHeader>
                <CardContent>
                  <ResponsiveContainer width="100%" height={260}>
                    <BarChart data={stats.charts.disposition_breakdown} layout="vertical">
                      <CartesianGrid strokeDasharray="3 3" stroke="hsl(var(--border))" />
                      <XAxis type="number" tick={{ fontSize: 12 }} stroke="hsl(var(--muted-foreground))" />
                      <YAxis dataKey="disposition" type="category" tick={{ fontSize: 11 }} stroke="hsl(var(--muted-foreground))" width={100} />
                      <Tooltip contentStyle={tooltipStyle} />
                      <Bar dataKey="count" fill="hsl(var(--chart-2))" radius={[0, 6, 6, 0]} name="Patients" />
                    </BarChart>
                  </ResponsiveContainer>
                </CardContent>
              </Card>
            )}

            {/* Acuity Distribution (ICU view) */}
            {stats.charts.acuity_distribution && (
              <Card>
                <CardHeader className="pb-2">
                  <CardTitle className="text-base flex items-center gap-2">
                    <Heart className="h-4 w-4 text-red-500" />
                    Patient Acuity Distribution
                  </CardTitle>
                </CardHeader>
                <CardContent>
                  <ResponsiveContainer width="100%" height={260}>
                    <BarChart data={stats.charts.acuity_distribution}>
                      <CartesianGrid strokeDasharray="3 3" stroke="hsl(var(--border))" />
                      <XAxis dataKey="score" tick={{ fontSize: 12 }} stroke="hsl(var(--muted-foreground))" />
                      <YAxis tick={{ fontSize: 12 }} stroke="hsl(var(--muted-foreground))" />
                      <Tooltip contentStyle={tooltipStyle} />
                      <Bar dataKey="count" radius={[6, 6, 0, 0]} name="Patients">
                        {(stats.charts.acuity_distribution || []).map((_, i) => (
                          <Cell key={i} fill={CHART_COLORS[i % CHART_COLORS.length]} />
                        ))}
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                </CardContent>
              </Card>
            )}

            {/* Ventilator Usage */}
            {stats.charts.ventilator_usage && (
              <Card>
                <CardHeader className="pb-2">
                  <CardTitle className="text-base flex items-center gap-2">
                    <Wind className="h-4 w-4 text-chart-4" />
                    Ventilator Usage
                  </CardTitle>
                </CardHeader>
                <CardContent>
                  <ResponsiveContainer width="100%" height={260}>
                    <BarChart data={stats.charts.ventilator_usage}>
                      <CartesianGrid strokeDasharray="3 3" stroke="hsl(var(--border))" />
                      <XAxis dataKey="label" tick={{ fontSize: 12 }} stroke="hsl(var(--muted-foreground))" />
                      <YAxis tick={{ fontSize: 12 }} stroke="hsl(var(--muted-foreground))" />
                      <Tooltip contentStyle={tooltipStyle} />
                      <Bar dataKey="count" fill="hsl(var(--chart-4))" radius={[6, 6, 0, 0]} name="Count" />
                    </BarChart>
                  </ResponsiveContainer>
                </CardContent>
              </Card>
            )}

            {/* Dynamic Custom Charts (for unknown/custom departments) */}
            {Object.entries(stats.charts)
              .filter(([key]) => !["triage_distribution", "icu_bed_status", "disposition_breakdown", "acuity_distribution", "ventilator_usage", "drug_categories"].includes(key))
              .map(([key, data]) => (
                <Card key={key}>
                  <CardHeader className="pb-2">
                    <CardTitle className="text-base flex items-center gap-2 capitalize">
                      <Activity className="h-4 w-4 text-primary" />
                      {key.replace(/_/g, " ")}
                    </CardTitle>
                  </CardHeader>
                  <CardContent>
                    <ResponsiveContainer width="100%" height={260}>
                      <BarChart data={data}>
                        <CartesianGrid strokeDasharray="3 3" stroke="hsl(var(--border))" />
                        <XAxis dataKey="label" tick={{ fontSize: 12 }} stroke="hsl(var(--muted-foreground))" />
                        <YAxis tick={{ fontSize: 12 }} stroke="hsl(var(--muted-foreground))" />
                        <Tooltip contentStyle={tooltipStyle} />
                        <Bar dataKey="count" radius={[6, 6, 0, 0]} name="Count">
                          {data.map((_, i) => (
                            <Cell key={i} fill={CHART_COLORS[i % CHART_COLORS.length]} />
                          ))}
                        </Bar>
                      </BarChart>
                    </ResponsiveContainer>
                  </CardContent>
                </Card>
              ))}
          </div>

          {/* Department Overview Grid */}
          {stats.departments && stats.departments.length > 0 && (
            <div className="space-y-4 pt-4 border-t border-border">
              <h3 className="text-lg font-semibold flex items-center gap-2">
                <LayoutGrid className="h-5 w-5 text-primary" />
                Department Overview
              </h3>
              <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
                {stats.departments.map((dept) => (
                  <Card key={dept.slug} className={`border ${dept.status === "warning" ? "border-amber-500/50" : "border-border"}`}>
                    <CardContent className="p-4 flex items-start gap-3">
                      <div className={`p-2 rounded-md ${dept.status === "warning" ? "bg-amber-500/10 text-amber-500" : "bg-primary/10 text-primary"}`}>
                        <Database className="h-4 w-4" />
                      </div>
                      <div>
                        <p className="font-medium capitalize text-sm">{dept.slug}</p>
                        <p className="text-xs text-muted-foreground">{dept.records} records</p>
                        {dept.alert_count > 0 && (
                          <Badge variant="outline" className="mt-1 text-[10px] bg-amber-500/10 text-amber-500 border-amber-500/30">
                            {dept.alert_count} Alerts
                          </Badge>
                        )}
                      </div>
                    </CardContent>
                  </Card>
                ))}
              </div>
            </div>
          )}

          {/* Alerts */}
          {stats.alerts.length > 0 && (
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-base flex items-center gap-2">
                  <AlertTriangle className="h-4 w-4 text-amber-500" />
                  Active Alerts
                  <Badge variant="outline" className="text-[10px] ml-1">
                    {stats.alerts.length}
                  </Badge>
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-2">
                {stats.alerts.map((alert, i) => (
                  <AlertCard key={i} alert={alert} />
                ))}
              </CardContent>
            </Card>
          )}

          {/* Last updated */}
          <p className="text-[10px] text-muted-foreground text-center">
            Live data · Last refreshed {new Date(stats.timestamp).toLocaleTimeString()} ·
            Viewing as <span className="font-medium">{stats.role}</span> ({stats.department})
          </p>
        </>
      ) : null}
    </div>
  );
}
