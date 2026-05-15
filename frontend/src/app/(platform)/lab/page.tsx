"use client";

import { useState, useEffect, useCallback } from "react";
import { PageHeader } from "@/components/shared/page-header";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  FlaskConical, AlertTriangle, RefreshCw, Loader2,
  Bot, MessageSquare, Activity, CheckCircle, Clock,
} from "lucide-react";
import {
  BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip,
  ResponsiveContainer, Cell,
} from "recharts";
import apiClient from "@/lib/api-client";

const CHART_COLORS = [
  "hsl(var(--chart-1))", "hsl(var(--chart-2))", "hsl(var(--chart-3))",
  "hsl(var(--chart-4))", "hsl(var(--chart-5))",
];

const tooltipStyle = {
  background: "hsl(var(--card))",
  border: "1px solid hsl(var(--border))",
  borderRadius: "8px",
  fontSize: "12px",
};

const AI_QUERIES = [
  "Show critical lab results",
  "Troponin results for today",
  "Blood culture reports pending",
  "All abnormal CBC results",
  "Lab results for patient",
];

export default function LabPage() {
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
      setError(e?.response?.data?.detail || e?.message || "Failed to load lab data");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { fetch(); }, [fetch]);

  const kpis = stats?.kpis || [];
  const alerts = stats?.alerts || [];

  // Extract lab-relevant charts from all charts
  const allCharts = stats?.charts || {};
  const labCharts = Object.entries(allCharts).filter(([key]) =>
    key.includes("lab") || key.includes("result") || key.includes("test")
  );
  // Fallback: show any available chart
  const chartsToShow = labCharts.length > 0 ? labCharts : Object.entries(allCharts).slice(0, 2);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Laboratory"
        description="Live lab data, test distributions, and critical result alerts"
      >
        <Button variant="outline" size="sm" className="gap-2" onClick={fetch} disabled={loading}>
          {loading ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="h-3.5 w-3.5" />}
          Refresh
        </Button>
      </PageHeader>

      {loading && !stats ? (
        <div className="flex items-center justify-center py-20">
          <Loader2 className="h-8 w-8 animate-spin text-primary" />
          <span className="ml-3 text-muted-foreground text-sm">Loading laboratory data...</span>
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
          {/* KPI summary from live data */}
          {kpis.length > 0 && (
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
              {kpis.slice(0, 4).map((kpi: any, i: number) => {
                const statusColor =
                  kpi.status === "critical" ? "text-red-500" :
                  kpi.status === "warning" ? "text-amber-500" :
                  "text-emerald-500";
                return (
                  <Card key={i} className="hover:shadow-md transition-all border-border/60">
                    <CardContent className="p-4 flex items-center gap-3">
                      <div className={`h-10 w-10 rounded-xl flex items-center justify-center ${kpi.status === "critical" ? "bg-red-500/10" : "bg-primary/10"}`}>
                        <FlaskConical className={`h-5 w-5 ${statusColor}`} />
                      </div>
                      <div>
                        <p className="text-xs text-muted-foreground">{kpi.label}</p>
                        <p className={`text-2xl font-bold ${statusColor}`}>{kpi.value}</p>
                      </div>
                    </CardContent>
                  </Card>
                );
              })}
            </div>
          )}

          {/* Charts */}
          {chartsToShow.length > 0 && (
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
              {chartsToShow.slice(0, 2).map(([key, data]: [string, any]) => (
                <Card key={key}>
                  <CardHeader className="pb-2">
                    <CardTitle className="text-base flex items-center gap-2 capitalize">
                      <Activity className="h-4 w-4 text-primary" />
                      {key.replace(/_/g, " ")}
                    </CardTitle>
                  </CardHeader>
                  <CardContent>
                    <ResponsiveContainer width="100%" height={240}>
                      <BarChart data={data}>
                        <CartesianGrid strokeDasharray="3 3" stroke="hsl(var(--border))" />
                        <XAxis dataKey={Object.keys(data[0] || {})[0] || "label"} tick={{ fontSize: 11 }} stroke="hsl(var(--muted-foreground))" />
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
          )}

          {/* Alerts */}
          {alerts.filter((a: any) => a.severity === "critical" || a.severity === "high").length > 0 && (
            <Card className="border-red-500/20">
              <CardHeader className="pb-2">
                <CardTitle className="text-base flex items-center gap-2">
                  <AlertTriangle className="h-4 w-4 text-red-500" />
                  Critical Lab Alerts
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-2">
                {alerts.filter((a: any) => a.severity === "critical" || a.severity === "high").map((alert: any, i: number) => (
                  <div key={i} className="p-3 rounded-lg border border-red-500/30 bg-red-500/5 flex items-start gap-2">
                    <AlertTriangle className="h-4 w-4 text-red-500 shrink-0 mt-0.5" />
                    <div>
                      <p className="text-sm font-medium text-red-600 dark:text-red-400">{alert.title}</p>
                      <p className="text-xs text-muted-foreground mt-0.5">{alert.description}</p>
                    </div>
                  </div>
                ))}
              </CardContent>
            </Card>
          )}

          {/* No dept-specific data state */}
          {kpis.length === 0 && (
            <Card className="border-border/50 bg-muted/20">
              <CardContent className="py-12 text-center space-y-3">
                <FlaskConical className="h-12 w-12 text-muted-foreground/30 mx-auto" />
                <p className="text-sm text-muted-foreground">No lab-specific data tables found.</p>
                <p className="text-xs text-muted-foreground">Use the AI assistant below to query lab results directly.</p>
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
            Ask Clinical AI — Lab Queries
            <Badge variant="outline" className="text-[10px] bg-primary/10 text-primary border-primary/30 ml-1">Live DB</Badge>
          </CardTitle>
          <p className="text-xs text-muted-foreground">
            Query lab results, test statuses, and critical values directly via the AI orchestrator
          </p>
        </CardHeader>
        <CardContent>
          <div className="flex flex-wrap gap-2">
            {AI_QUERIES.map((q) => (
              <button
                key={q}
                onClick={() => {
                  window.dispatchEvent(new CustomEvent("open-chat-with-query", { detail: q }));
                }}
                className="flex items-center gap-1.5 text-xs px-3 py-1.5 rounded-full border border-primary/20 bg-primary/5 hover:bg-primary/15 text-primary transition-colors cursor-pointer"
              >
                <MessageSquare className="h-3 w-3" />
                {q}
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
