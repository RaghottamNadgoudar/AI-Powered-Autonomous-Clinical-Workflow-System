"use client";

import { useState, useEffect, useCallback } from "react";
import { PageHeader } from "@/components/shared/page-header";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  HeartPulse, Bed, Wind, AlertTriangle, Activity,
  RefreshCw, Loader2, Bot, MessageSquare,
} from "lucide-react";
import {
  BarChart, Bar, PieChart, Pie, Cell, XAxis, YAxis, CartesianGrid,
  Tooltip, ResponsiveContainer, Legend,
} from "recharts";
import apiClient from "@/lib/api-client";

const CHART_COLORS = [
  "hsl(var(--chart-1))", "hsl(var(--chart-2))", "hsl(var(--chart-3))",
  "hsl(var(--chart-4))", "hsl(var(--chart-5))", "#8b5cf6",
];

const tooltipStyle = {
  background: "hsl(var(--card))",
  border: "1px solid hsl(var(--border))",
  borderRadius: "8px",
  fontSize: "12px",
};

const AI_QUERIES = [
  "ICU bed status",
  "Which ICU beds are available?",
  "Critical patients in ICU",
  "Ventilator usage in ICU",
  "Admit patient to ICU",
];

const ICON_MAP: Record<string, any> = {
  bed: Bed, bed_available: Bed, ventilator: Wind, alert: AlertTriangle,
  activity: Activity, default: HeartPulse,
};

export default function ICUPage() {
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
      setError(e?.response?.data?.detail || e?.message || "Failed to load ICU data");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { fetch(); }, [fetch]);

  const kpis = stats?.kpis || [];
  const alerts = stats?.alerts || [];
  const icuBedStatus = stats?.charts?.icu_bed_status || [];
  const acuityDist = stats?.charts?.acuity_distribution || [];
  const ventUsage = stats?.charts?.ventilator_usage || [];

  return (
    <div className="space-y-6">
      <PageHeader
        title="ICU Dashboard"
        description="Intensive Care Unit — Live bed status, acuity, and ventilator monitoring"
      >
        <Button variant="outline" size="sm" className="gap-2" onClick={fetch} disabled={loading}>
          {loading ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="h-3.5 w-3.5" />}
          Refresh
        </Button>
      </PageHeader>

      {loading && !stats ? (
        <div className="flex items-center justify-center py-20">
          <Loader2 className="h-8 w-8 animate-spin text-primary" />
          <span className="ml-3 text-muted-foreground text-sm">Loading ICU data...</span>
        </div>
      ) : error ? (
        <Card className="border-red-500/30 bg-red-500/5">
          <CardContent className="p-4 text-sm text-red-500 flex items-center gap-2">
            <AlertTriangle className="h-4 w-4 shrink-0" />
            {error}
          </CardContent>
        </Card>
      ) : (
        <>
          {/* KPI Cards */}
          {kpis.length > 0 ? (
            <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-4">
              {kpis.slice(0, 5).map((kpi: any, i: number) => {
                const Icon = ICON_MAP[kpi.icon] || ICON_MAP.default;
                const statusColor =
                  kpi.status === "critical" ? "text-red-500" :
                  kpi.status === "warning" ? "text-amber-500" :
                  "text-emerald-500";
                const iconBg =
                  kpi.status === "critical" ? "bg-red-500/10" :
                  kpi.status === "warning" ? "bg-amber-500/10" : "bg-primary/10";
                return (
                  <Card key={i} className="relative overflow-hidden hover:shadow-md transition-all border-border/60">
                    <CardContent className="p-4">
                      <div className="flex items-start justify-between mb-2">
                        <p className="text-xs text-muted-foreground uppercase tracking-wider leading-tight">{kpi.label}</p>
                        <div className={`h-8 w-8 rounded-lg flex items-center justify-center shrink-0 ${iconBg}`}>
                          <Icon className={`h-4 w-4 ${statusColor}`} />
                        </div>
                      </div>
                      <p className={`text-2xl font-bold ${statusColor}`}>{kpi.value}</p>
                      {kpi.status && kpi.status !== "normal" && (
                        <Badge variant="outline" className={`mt-1 text-[10px] ${kpi.status === "critical" ? "bg-red-500/10 text-red-500 border-red-500/30" : "bg-amber-500/10 text-amber-500 border-amber-500/30"}`}>
                          {kpi.status === "critical" ? "⚠ Critical" : "⚡ Attention"}
                        </Badge>
                      )}
                    </CardContent>
                    <div className={`absolute bottom-0 left-0 right-0 h-0.5 ${kpi.status === "critical" ? "bg-red-500" : kpi.status === "warning" ? "bg-amber-500" : "bg-primary/30"}`} />
                  </Card>
                );
              })}
            </div>
          ) : (
            <Card className="border-border/50 bg-muted/20">
              <CardContent className="py-12 text-center">
                <HeartPulse className="h-12 w-12 text-muted-foreground/30 mx-auto mb-3" />
                <p className="text-sm text-muted-foreground">No ICU data tables found. Use AI assistant to query ICU status.</p>
              </CardContent>
            </Card>
          )}

          {/* Charts Row */}
          {(icuBedStatus.length > 0 || acuityDist.length > 0) && (
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
              {icuBedStatus.length > 0 && (
                <Card>
                  <CardHeader className="pb-2">
                    <CardTitle className="text-base flex items-center gap-2">
                      <Bed className="h-4 w-4 text-chart-2" />ICU Bed Status
                    </CardTitle>
                  </CardHeader>
                  <CardContent>
                    <ResponsiveContainer width="100%" height={260}>
                      <PieChart>
                        <Pie data={icuBedStatus} cx="50%" cy="50%" innerRadius={55} outerRadius={90}
                          dataKey="count" nameKey="status"
                          label={({ name, value }) => `${name}: ${value}`} labelLine={false}
                        >
                          {icuBedStatus.map((_: any, i: number) => (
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
              {acuityDist.length > 0 && (
                <Card>
                  <CardHeader className="pb-2">
                    <CardTitle className="text-base flex items-center gap-2">
                      <Activity className="h-4 w-4 text-red-500" />Patient Acuity Distribution
                    </CardTitle>
                  </CardHeader>
                  <CardContent>
                    <ResponsiveContainer width="100%" height={260}>
                      <BarChart data={acuityDist}>
                        <CartesianGrid strokeDasharray="3 3" stroke="hsl(var(--border))" />
                        <XAxis dataKey="score" tick={{ fontSize: 12 }} stroke="hsl(var(--muted-foreground))" />
                        <YAxis tick={{ fontSize: 12 }} stroke="hsl(var(--muted-foreground))" />
                        <Tooltip contentStyle={tooltipStyle} />
                        <Bar dataKey="count" radius={[6, 6, 0, 0]} name="Patients">
                          {acuityDist.map((_: any, i: number) => (
                            <Cell key={i} fill={CHART_COLORS[i % CHART_COLORS.length]} />
                          ))}
                        </Bar>
                      </BarChart>
                    </ResponsiveContainer>
                  </CardContent>
                </Card>
              )}
            </div>
          )}

          {/* Ventilator Usage */}
          {ventUsage.length > 0 && (
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-base flex items-center gap-2">
                  <Wind className="h-4 w-4 text-chart-4" />Ventilator Usage
                </CardTitle>
              </CardHeader>
              <CardContent>
                <ResponsiveContainer width="100%" height={200}>
                  <BarChart data={ventUsage}>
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

          {/* Critical Alerts */}
          {alerts.length > 0 && (
            <Card className="border-red-500/20">
              <CardHeader className="pb-2">
                <CardTitle className="text-base flex items-center gap-2">
                  <AlertTriangle className="h-4 w-4 text-amber-500" />
                  Active Alerts
                  <Badge variant="outline" className="text-[10px] ml-1">{alerts.length}</Badge>
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-2">
                {alerts.map((alert: any, i: number) => (
                  <div key={i} className={`p-3 rounded-lg border flex items-start gap-2 ${alert.severity === "critical" ? "border-red-500/40 bg-red-500/5" : "border-amber-500/40 bg-amber-500/5"}`}>
                    <AlertTriangle className={`h-4 w-4 shrink-0 mt-0.5 ${alert.severity === "critical" ? "text-red-500" : "text-amber-500"}`} />
                    <div>
                      <p className="text-sm font-medium">{alert.title}</p>
                      <p className="text-xs text-muted-foreground mt-0.5">{alert.description}</p>
                    </div>
                  </div>
                ))}
              </CardContent>
            </Card>
          )}
        </>
      )}

      {/* AI Query Panel */}
      <Card className="border-primary/20 bg-gradient-to-br from-primary/5 to-transparent">
        <CardHeader className="pb-2">
          <CardTitle className="text-base flex items-center gap-2">
            <Bot className="h-4 w-4 text-primary" />
            Ask Clinical AI — ICU Queries
            <Badge variant="outline" className="text-[10px] bg-primary/10 text-primary border-primary/30 ml-1">Live</Badge>
          </CardTitle>
          <p className="text-xs text-muted-foreground">Query ICU patients, bed availability, and ventilators in natural language</p>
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

      {stats && (
        <p className="text-[10px] text-muted-foreground text-center">
          Live data · Last refreshed {new Date(stats.timestamp).toLocaleTimeString()} · Role: {stats.role}
        </p>
      )}
    </div>
  );
}
