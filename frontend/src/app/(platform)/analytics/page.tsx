"use client";

import { useState, useEffect, useCallback } from "react";
import { PageHeader } from "@/components/shared/page-header";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  BarChart, Bar, LineChart, Line, PieChart, Pie, Cell,
  XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, Legend,
} from "recharts";
import {
  Activity, TrendingUp, RefreshCw, Loader2, AlertTriangle,
  LayoutGrid, Database, BarChart2,
} from "lucide-react";
import apiClient from "@/lib/api-client";

const CHART_COLORS = [
  "hsl(var(--chart-1))", "hsl(var(--chart-2))", "hsl(var(--chart-3))",
  "hsl(var(--chart-4))", "hsl(var(--chart-5))", "#8b5cf6", "#ec4899", "#06b6d4",
];

const tooltipStyle = {
  background: "hsl(var(--card))",
  border: "1px solid hsl(var(--border))",
  borderRadius: "8px",
  fontSize: "12px",
};

const SEVERITY_BADGE: Record<string, string> = {
  critical: "bg-red-500/10 text-red-500 border-red-500/30",
  high: "bg-orange-500/10 text-orange-500 border-orange-500/30",
  medium: "bg-yellow-500/10 text-yellow-500 border-yellow-500/30",
  low: "bg-blue-500/10 text-blue-500 border-blue-500/30",
};

export default function AnalyticsPage() {
  const [stats, setStats] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const fetch = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const { data } = await apiClient.get("/dashboard/stats");
      setStats(data);
    } catch (e: any) {
      setError(e?.response?.data?.detail || e?.message || "Failed to load analytics");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { fetch(); }, [fetch]);

  const kpis = stats?.kpis || [];
  const charts = stats?.charts || {};
  const departments = stats?.departments || [];
  const alerts = stats?.alerts || [];

  const chartEntries = Object.entries(charts);

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <PageHeader
          title="Analytics"
          description="Hospital-wide KPIs, department performance, and live operational metrics"
        />
        <Button variant="outline" size="sm" className="gap-2" onClick={fetch} disabled={loading}>
          {loading ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="h-3.5 w-3.5" />}
          Refresh
        </Button>
      </div>

      {loading && !stats ? (
        <div className="flex items-center justify-center py-20">
          <Loader2 className="h-8 w-8 animate-spin text-primary" />
          <span className="ml-3 text-muted-foreground text-sm">Fetching live analytics...</span>
        </div>
      ) : error ? (
        <Card className="border-red-500/30 bg-red-500/5">
          <CardContent className="p-4 text-sm text-red-500 flex items-center gap-2">
            <AlertTriangle className="h-4 w-4 shrink-0" />
            {error}
          </CardContent>
        </Card>
      ) : stats ? (
        <>
          {/* KPI Summary Strip */}
          {kpis.length > 0 && (
            <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
              {kpis.slice(0, 6).map((kpi: any, i: number) => {
                const statusColor =
                  kpi.status === "critical" ? "text-red-500" :
                  kpi.status === "warning" ? "text-amber-500" :
                  "text-emerald-500";
                return (
                  <Card key={i} className="border-border/60 hover:shadow-md transition-all">
                    <CardContent className="p-3">
                      <p className="text-[10px] text-muted-foreground uppercase tracking-wider truncate">{kpi.label}</p>
                      <p className={`text-xl font-bold mt-0.5 ${statusColor}`}>{kpi.value}</p>
                      {kpi.status && kpi.status !== "normal" && (
                        <Badge variant="outline" className={`mt-1 text-[9px] h-4 ${kpi.status === "critical" ? "bg-red-500/10 text-red-500 border-red-500/30" : "bg-amber-500/10 text-amber-500 border-amber-500/30"}`}>
                          {kpi.status}
                        </Badge>
                      )}
                    </CardContent>
                  </Card>
                );
              })}
            </div>
          )}

          {/* Charts Grid */}
          {chartEntries.length > 0 ? (
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
              {/* Triage Distribution */}
              {charts.triage_distribution && (
                <Card>
                  <CardHeader className="pb-2">
                    <CardTitle className="text-base flex items-center gap-2">
                      <Activity className="h-4 w-4 text-chart-1" />Triage Level Distribution
                    </CardTitle>
                  </CardHeader>
                  <CardContent>
                    <ResponsiveContainer width="100%" height={260}>
                      <BarChart data={charts.triage_distribution}>
                        <CartesianGrid strokeDasharray="3 3" stroke="hsl(var(--border))" />
                        <XAxis dataKey="level" tick={{ fontSize: 12 }} stroke="hsl(var(--muted-foreground))" />
                        <YAxis tick={{ fontSize: 12 }} stroke="hsl(var(--muted-foreground))" />
                        <Tooltip contentStyle={tooltipStyle} />
                        <Bar dataKey="count" radius={[6, 6, 0, 0]} name="Patients">
                          {charts.triage_distribution.map((_: any, i: number) => (
                            <Cell key={i} fill={CHART_COLORS[i % CHART_COLORS.length]} />
                          ))}
                        </Bar>
                      </BarChart>
                    </ResponsiveContainer>
                  </CardContent>
                </Card>
              )}

              {/* ICU Bed Status Pie */}
              {charts.icu_bed_status && (
                <Card>
                  <CardHeader className="pb-2">
                    <CardTitle className="text-base flex items-center gap-2">
                      <BarChart2 className="h-4 w-4 text-chart-2" />ICU Bed Status
                    </CardTitle>
                  </CardHeader>
                  <CardContent>
                    <ResponsiveContainer width="100%" height={260}>
                      <PieChart>
                        <Pie
                          data={charts.icu_bed_status} cx="50%" cy="50%"
                          innerRadius={60} outerRadius={100}
                          dataKey="count" nameKey="status"
                          label={({ name, value }) => `${name}: ${value}`} labelLine={false}
                        >
                          {charts.icu_bed_status.map((_: any, i: number) => (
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

              {/* Acuity Distribution */}
              {charts.acuity_distribution && (
                <Card>
                  <CardHeader className="pb-2">
                    <CardTitle className="text-base flex items-center gap-2">
                      <TrendingUp className="h-4 w-4 text-chart-3" />Patient Acuity Distribution
                    </CardTitle>
                  </CardHeader>
                  <CardContent>
                    <ResponsiveContainer width="100%" height={260}>
                      <BarChart data={charts.acuity_distribution}>
                        <CartesianGrid strokeDasharray="3 3" stroke="hsl(var(--border))" />
                        <XAxis dataKey="score" tick={{ fontSize: 12 }} stroke="hsl(var(--muted-foreground))" />
                        <YAxis tick={{ fontSize: 12 }} stroke="hsl(var(--muted-foreground))" />
                        <Tooltip contentStyle={tooltipStyle} />
                        <Bar dataKey="count" radius={[6, 6, 0, 0]} name="Patients">
                          {charts.acuity_distribution.map((_: any, i: number) => (
                            <Cell key={i} fill={CHART_COLORS[i % CHART_COLORS.length]} />
                          ))}
                        </Bar>
                      </BarChart>
                    </ResponsiveContainer>
                  </CardContent>
                </Card>
              )}

              {/* Drug Categories */}
              {charts.drug_categories && (
                <Card>
                  <CardHeader className="pb-2">
                    <CardTitle className="text-base flex items-center gap-2">
                      <Activity className="h-4 w-4 text-chart-4" />Pharmacy Drug Categories
                    </CardTitle>
                  </CardHeader>
                  <CardContent>
                    <ResponsiveContainer width="100%" height={260}>
                      <BarChart data={charts.drug_categories}>
                        <CartesianGrid strokeDasharray="3 3" stroke="hsl(var(--border))" />
                        <XAxis dataKey="category" tick={{ fontSize: 10 }} stroke="hsl(var(--muted-foreground))" />
                        <YAxis tick={{ fontSize: 12 }} stroke="hsl(var(--muted-foreground))" />
                        <Tooltip contentStyle={tooltipStyle} />
                        <Bar dataKey="count" radius={[6, 6, 0, 0]} fill="hsl(var(--chart-4))" name="Items" />
                      </BarChart>
                    </ResponsiveContainer>
                  </CardContent>
                </Card>
              )}

              {/* Disposition Breakdown */}
              {charts.disposition_breakdown && (
                <Card>
                  <CardHeader className="pb-2">
                    <CardTitle className="text-base flex items-center gap-2">
                      <Activity className="h-4 w-4 text-chart-5" />ER Patient Disposition
                    </CardTitle>
                  </CardHeader>
                  <CardContent>
                    <ResponsiveContainer width="100%" height={260}>
                      <BarChart data={charts.disposition_breakdown} layout="vertical">
                        <CartesianGrid strokeDasharray="3 3" stroke="hsl(var(--border))" />
                        <XAxis type="number" tick={{ fontSize: 12 }} stroke="hsl(var(--muted-foreground))" />
                        <YAxis dataKey="disposition" type="category" tick={{ fontSize: 11 }} stroke="hsl(var(--muted-foreground))" width={100} />
                        <Tooltip contentStyle={tooltipStyle} />
                        <Bar dataKey="count" fill="hsl(var(--chart-5))" radius={[0, 6, 6, 0]} name="Patients" />
                      </BarChart>
                    </ResponsiveContainer>
                  </CardContent>
                </Card>
              )}

              {/* Dynamic charts for custom departments */}
              {chartEntries
                .filter(([key]) => !["triage_distribution", "icu_bed_status", "disposition_breakdown", "acuity_distribution", "ventilator_usage", "drug_categories"].includes(key))
                .map(([key, data]: [string, any]) => (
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
                          <XAxis dataKey="label" tick={{ fontSize: 11 }} stroke="hsl(var(--muted-foreground))" />
                          <YAxis tick={{ fontSize: 12 }} stroke="hsl(var(--muted-foreground))" />
                          <Tooltip contentStyle={tooltipStyle} />
                          <Bar dataKey="count" radius={[6, 6, 0, 0]} name="Count">
                            {data.map((_: any, i: number) => (
                              <Cell key={i} fill={CHART_COLORS[i % CHART_COLORS.length]} />
                            ))}
                          </Bar>
                        </BarChart>
                      </ResponsiveContainer>
                    </CardContent>
                  </Card>
                ))}
            </div>
          ) : (
            <Card className="border-border/50 bg-muted/20">
              <CardContent className="py-16 text-center">
                <BarChart2 className="h-14 w-14 text-muted-foreground/30 mx-auto mb-3" />
                <p className="text-sm text-muted-foreground">No analytics data available yet.</p>
                <p className="text-xs text-muted-foreground mt-1">Configure departments with data to see analytics here.</p>
              </CardContent>
            </Card>
          )}

          {/* Department Overview */}
          {departments.length > 0 && (
            <div className="space-y-3 pt-2 border-t border-border">
              <h3 className="text-sm font-semibold flex items-center gap-2">
                <LayoutGrid className="h-4 w-4 text-primary" />
                Department Overview
                <Badge variant="secondary" className="text-[10px]">{departments.length} depts</Badge>
              </h3>
              <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
                {departments.map((dept: any) => (
                  <Card key={dept.slug} className={`border ${dept.status === "warning" ? "border-amber-500/50" : "border-border/60"} hover:shadow-md transition-all`}>
                    <CardContent className="p-4">
                      <div className="flex items-start gap-2">
                        <div className={`p-2 rounded-lg ${dept.status === "warning" ? "bg-amber-500/10 text-amber-500" : "bg-primary/10 text-primary"} shrink-0`}>
                          <Database className="h-3.5 w-3.5" />
                        </div>
                        <div className="min-w-0">
                          <p className="font-medium capitalize text-sm truncate">{dept.slug}</p>
                          <p className="text-xs text-muted-foreground">{dept.records} records</p>
                          {dept.alert_count > 0 && (
                            <Badge variant="outline" className="mt-1 text-[10px] bg-amber-500/10 text-amber-500 border-amber-500/30">
                              {dept.alert_count} Alerts
                            </Badge>
                          )}
                        </div>
                      </div>
                    </CardContent>
                  </Card>
                ))}
              </div>
            </div>
          )}

          {/* Alerts */}
          {alerts.length > 0 && (
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-base flex items-center gap-2">
                  <AlertTriangle className="h-4 w-4 text-amber-500" />
                  Active Alerts
                  <Badge variant="outline" className="text-[10px] ml-1">{alerts.length}</Badge>
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-2">
                {alerts.map((alert: any, i: number) => (
                  <div key={i} className={`p-3 rounded-lg border flex items-start gap-2 ${SEVERITY_BADGE[alert.severity] ? `border-current/20 bg-current/5` : ""}`}
                    style={{ borderColor: `var(--tw-border-opacity, 0.3)` }}>
                    <AlertTriangle className={`h-4 w-4 shrink-0 mt-0.5 ${alert.severity === "critical" ? "text-red-500" : alert.severity === "high" ? "text-orange-500" : "text-amber-500"}`} />
                    <div>
                      <p className="text-sm font-medium">{alert.title}</p>
                      <p className="text-xs text-muted-foreground mt-0.5">{alert.description}</p>
                    </div>
                    <Badge variant="outline" className={`ml-auto text-[9px] shrink-0 ${SEVERITY_BADGE[alert.severity] || ""}`}>
                      {alert.severity}
                    </Badge>
                  </div>
                ))}
              </CardContent>
            </Card>
          )}

          <p className="text-[10px] text-muted-foreground text-center">
            Live analytics · Last refreshed {new Date(stats.timestamp).toLocaleTimeString()} · Role: {stats.role} ({stats.department})
          </p>
        </>
      ) : null}
    </div>
  );
}
