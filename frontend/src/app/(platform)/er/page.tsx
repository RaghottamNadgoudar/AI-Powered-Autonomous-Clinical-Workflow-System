"use client";

import { useState, useEffect, useCallback } from "react";
import { PageHeader } from "@/components/shared/page-header";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Ambulance, Clock, Users, AlertTriangle, Activity,
  RefreshCw, Loader2, Bot, MessageSquare, Stethoscope,
} from "lucide-react";
import {
  BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip,
  ResponsiveContainer, Cell,
} from "recharts";
import apiClient from "@/lib/api-client";

const CHART_COLORS = [
  "#ef4444", "#f97316", "#eab308", "#22c55e", "#3b82f6", "#8b5cf6",
];

const tooltipStyle = {
  background: "hsl(var(--card))",
  border: "1px solid hsl(var(--border))",
  borderRadius: "8px",
  fontSize: "12px",
};

const AI_QUERIES = [
  "Current ER patient count",
  "Level 1 patients in ER today",
  "Average wait time in ER",
  "ER triage queue status",
  "Admit patient from ER",
];

export default function ERPage() {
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
      setError(e?.response?.data?.detail || e?.message || "Failed to load ER data");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { fetch(); }, [fetch]);

  const kpis = stats?.kpis || [];
  const alerts = stats?.alerts || [];
  const triageDist = stats?.charts?.triage_distribution || [];
  const dispositionBreakdown = stats?.charts?.disposition_breakdown || [];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Emergency Room"
        description="Live triage distribution, patient disposition, and ER alerts"
      >
        <Button variant="outline" size="sm" className="gap-2" onClick={fetch} disabled={loading}>
          {loading ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="h-3.5 w-3.5" />}
          Refresh
        </Button>
      </PageHeader>

      {loading && !stats ? (
        <div className="flex items-center justify-center py-20">
          <Loader2 className="h-8 w-8 animate-spin text-primary" />
          <span className="ml-3 text-muted-foreground text-sm">Loading ER data...</span>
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
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
              {kpis.slice(0, 4).map((kpi: any, i: number) => {
                const statusColor =
                  kpi.status === "critical" ? "text-red-500" :
                  kpi.status === "warning" ? "text-amber-500" :
                  "text-primary";
                return (
                  <Card key={i} className="relative overflow-hidden hover:shadow-md transition-all border-border/60">
                    <CardContent className="p-4 flex items-center gap-3">
                      <div className={`h-10 w-10 rounded-xl flex items-center justify-center ${kpi.status === "critical" ? "bg-red-500/10" : "bg-primary/10"}`}>
                        <Stethoscope className={`h-5 w-5 ${statusColor}`} />
                      </div>
                      <div>
                        <p className="text-xs text-muted-foreground">{kpi.label}</p>
                        <p className={`text-2xl font-bold ${statusColor}`}>{kpi.value}</p>
                      </div>
                    </CardContent>
                    <div className={`absolute bottom-0 left-0 right-0 h-0.5 ${kpi.status === "critical" ? "bg-red-500" : "bg-primary/30"}`} />
                  </Card>
                );
              })}
            </div>
          ) : (
            <Card className="border-border/50 bg-muted/20">
              <CardContent className="py-12 text-center">
                <Ambulance className="h-12 w-12 text-muted-foreground/30 mx-auto mb-3" />
                <p className="text-sm text-muted-foreground">No ER data tables found. Use AI assistant to query ER status.</p>
              </CardContent>
            </Card>
          )}

          {/* Charts */}
          {(triageDist.length > 0 || dispositionBreakdown.length > 0) && (
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
              {triageDist.length > 0 && (
                <Card>
                  <CardHeader className="pb-2">
                    <CardTitle className="text-base flex items-center gap-2">
                      <Activity className="h-4 w-4 text-chart-1" />
                      Triage Level Distribution
                    </CardTitle>
                  </CardHeader>
                  <CardContent>
                    <ResponsiveContainer width="100%" height={260}>
                      <BarChart data={triageDist}>
                        <CartesianGrid strokeDasharray="3 3" stroke="hsl(var(--border))" />
                        <XAxis dataKey="level" tick={{ fontSize: 12 }} stroke="hsl(var(--muted-foreground))" />
                        <YAxis tick={{ fontSize: 12 }} stroke="hsl(var(--muted-foreground))" />
                        <Tooltip contentStyle={tooltipStyle} />
                        <Bar dataKey="count" radius={[6, 6, 0, 0]} name="Patients">
                          {triageDist.map((_: any, i: number) => (
                            <Cell key={i} fill={CHART_COLORS[i % CHART_COLORS.length]} />
                          ))}
                        </Bar>
                      </BarChart>
                    </ResponsiveContainer>
                  </CardContent>
                </Card>
              )}
              {dispositionBreakdown.length > 0 && (
                <Card>
                  <CardHeader className="pb-2">
                    <CardTitle className="text-base flex items-center gap-2">
                      <Users className="h-4 w-4 text-chart-2" />
                      Patient Disposition
                    </CardTitle>
                  </CardHeader>
                  <CardContent>
                    <ResponsiveContainer width="100%" height={260}>
                      <BarChart data={dispositionBreakdown} layout="vertical">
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
            </div>
          )}

          {/* Alerts */}
          {alerts.length > 0 && (
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-base flex items-center gap-2">
                  <AlertTriangle className="h-4 w-4 text-red-500" />
                  ER Alerts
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
            Ask Clinical AI — ER Queries
            <Badge variant="outline" className="text-[10px] bg-primary/10 text-primary border-primary/30 ml-1">Live</Badge>
          </CardTitle>
          <p className="text-xs text-muted-foreground">Query ER patients, triage levels, and wait times via the AI orchestrator</p>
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
          Live data · Last refreshed {new Date(stats.timestamp).toLocaleTimeString()}
        </p>
      )}
    </div>
  );
}
