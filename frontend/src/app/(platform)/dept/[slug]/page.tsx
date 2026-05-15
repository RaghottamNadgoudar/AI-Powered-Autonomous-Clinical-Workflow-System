"use client";

import { useState, useEffect, useCallback } from "react";
import { useParams } from "next/navigation";
import { PageHeader } from "@/components/shared/page-header";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Activity, AlertTriangle, RefreshCw, Loader2, Bot,
  MessageSquare, Database, BarChart2, TrendingUp,
} from "lucide-react";
import {
  BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip,
  ResponsiveContainer, Cell, PieChart, Pie, Legend,
} from "recharts";
import apiClient from "@/lib/api-client";
import { useSetupStore } from "@/store/setup-store";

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

const SEVERITY_COLORS: Record<string, string> = {
  critical: "border-red-500/40 bg-red-500/5 text-red-500",
  high: "border-orange-500/40 bg-orange-500/5 text-orange-500",
  medium: "border-yellow-500/40 bg-yellow-500/5 text-yellow-500",
  low: "border-blue-500/40 bg-blue-500/5 text-blue-500",
  info: "border-blue-500/40 bg-blue-500/5 text-blue-500",
};

export default function DynamicDeptPage() {
  const params = useParams();
  const slug = (params?.slug as string) || "";

  const departments = useSetupStore((s) => s.departments);
  const deptMeta = departments.find((d) => d.slug === slug);
  const displayName = deptMeta?.display_name || slug.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());

  const [stats, setStats] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const fetchStats = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const { data } = await apiClient.get("/dashboard/stats");
      setStats(data);
    } catch (e: any) {
      setError(e?.response?.data?.detail || e?.message || "Failed to load department data");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { fetchStats(); }, [fetchStats]);

  // Find this department's data within the stats
  const deptSummary = stats?.departments?.find((d: any) => d.slug === slug);
  const kpis = stats?.kpis || [];
  const allCharts = stats?.charts || {};
  const alerts = stats?.alerts || [];

  // Filter charts relevant to this department slug
  const myCharts = Object.entries(allCharts).filter(([key]) =>
    key.toLowerCase().startsWith(slug.toLowerCase()) ||
    key.toLowerCase().includes(slug.toLowerCase())
  );
  const chartsToShow = myCharts.length > 0 ? myCharts : Object.entries(allCharts).slice(0, 3);

  // Filter kpis relevant to this department
  const myKpis = kpis.filter((k: any) =>
    k.label.toLowerCase().includes(slug.toLowerCase()) ||
    slug.toLowerCase().includes(k.label.toLowerCase().split(" ")[0])
  );
  const kpisToShow = myKpis.length > 0 ? myKpis : kpis.slice(0, 6);

  // Suggested AI queries tailored to the department name
  const aiQueries = [
    `Show all ${displayName} records`,
    `${displayName} status summary`,
    `Critical items in ${displayName}`,
    `Recent ${displayName} activity`,
    `${displayName} data report`,
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title={displayName}
        description={`Live data, analytics, and AI-powered operations for the ${displayName} department`}
      >
        <div className="flex items-center gap-2">
          {deptMeta && (
            <Badge variant="outline" className="text-[10px] bg-primary/10 text-primary border-primary/30">
              {deptMeta.agent_type === "dynamic" ? "Custom Dept" : "Built-in"}
            </Badge>
          )}
          <Button variant="outline" size="sm" className="gap-2" onClick={fetchStats} disabled={loading}>
            {loading ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="h-3.5 w-3.5" />}
            Refresh
          </Button>
        </div>
      </PageHeader>

      {loading && !stats ? (
        <div className="flex items-center justify-center py-20">
          <Loader2 className="h-8 w-8 animate-spin text-primary" />
          <span className="ml-3 text-muted-foreground text-sm">Loading {displayName} data...</span>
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
          {/* Department summary card */}
          {deptSummary && (
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
              <Card className="border-border/60 hover:shadow-md transition-all">
                <CardContent className="p-5 flex items-center gap-4">
                  <div className="h-12 w-12 rounded-2xl bg-primary/10 flex items-center justify-center shrink-0">
                    <Database className="h-6 w-6 text-primary" />
                  </div>
                  <div>
                    <p className="text-xs text-muted-foreground uppercase tracking-wider">Total Records</p>
                    <p className="text-3xl font-bold">{deptSummary.records}</p>
                  </div>
                </CardContent>
              </Card>
              <Card className={`border-border/60 hover:shadow-md transition-all ${deptSummary.alert_count > 0 ? "border-amber-500/40" : ""}`}>
                <CardContent className="p-5 flex items-center gap-4">
                  <div className={`h-12 w-12 rounded-2xl flex items-center justify-center shrink-0 ${deptSummary.alert_count > 0 ? "bg-amber-500/10" : "bg-emerald-500/10"}`}>
                    <AlertTriangle className={`h-6 w-6 ${deptSummary.alert_count > 0 ? "text-amber-500" : "text-emerald-500"}`} />
                  </div>
                  <div>
                    <p className="text-xs text-muted-foreground uppercase tracking-wider">Active Alerts</p>
                    <p className={`text-3xl font-bold ${deptSummary.alert_count > 0 ? "text-amber-500" : "text-emerald-500"}`}>
                      {deptSummary.alert_count}
                    </p>
                  </div>
                </CardContent>
              </Card>
              <Card className="border-border/60 hover:shadow-md transition-all">
                <CardContent className="p-5 flex items-center gap-4">
                  <div className={`h-12 w-12 rounded-2xl flex items-center justify-center shrink-0 ${deptSummary.status === "warning" ? "bg-amber-500/10" : "bg-emerald-500/10"}`}>
                    <Activity className={`h-6 w-6 ${deptSummary.status === "warning" ? "text-amber-500" : "text-emerald-500"}`} />
                  </div>
                  <div>
                    <p className="text-xs text-muted-foreground uppercase tracking-wider">Status</p>
                    <p className="text-xl font-bold capitalize">{deptSummary.status}</p>
                    <p className="text-xs text-muted-foreground">{deptSummary.table}</p>
                  </div>
                </CardContent>
              </Card>
            </div>
          )}

          {/* KPIs */}
          {kpisToShow.length > 0 && (
            <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-4">
              {kpisToShow.slice(0, 8).map((kpi: any, i: number) => {
                const statusColor =
                  kpi.status === "critical" ? "text-red-500" :
                  kpi.status === "warning" ? "text-amber-500" :
                  "text-emerald-500";
                return (
                  <Card key={i} className="relative overflow-hidden hover:shadow-md transition-all border-border/60">
                    <CardContent className="p-4">
                      <p className="text-xs text-muted-foreground uppercase tracking-wider mb-1 truncate">{kpi.label}</p>
                      <p className={`text-2xl font-bold ${statusColor}`}>{kpi.value}</p>
                      {kpi.status && kpi.status !== "normal" && (
                        <Badge variant="outline" className={`mt-1 text-[10px] ${kpi.status === "critical" ? "bg-red-500/10 text-red-500 border-red-500/30" : "bg-amber-500/10 text-amber-500 border-amber-500/30"}`}>
                          {kpi.status}
                        </Badge>
                      )}
                    </CardContent>
                    <div className={`absolute bottom-0 left-0 right-0 h-0.5 ${kpi.status === "critical" ? "bg-red-500" : kpi.status === "warning" ? "bg-amber-500" : "bg-primary/30"}`} />
                  </Card>
                );
              })}
            </div>
          )}

          {/* Charts */}
          {chartsToShow.length > 0 ? (
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
              {chartsToShow.map(([key, data]: [string, any]) => {
                if (!data || data.length === 0) return null;
                const firstKey = Object.keys(data[0] || {})[0] || "label";
                const hasCount = "count" in (data[0] || {});

                return (
                  <Card key={key}>
                    <CardHeader className="pb-2">
                      <CardTitle className="text-base flex items-center gap-2 capitalize">
                        <BarChart2 className="h-4 w-4 text-primary" />
                        {key.replace(/_/g, " ")}
                      </CardTitle>
                    </CardHeader>
                    <CardContent>
                      <ResponsiveContainer width="100%" height={250}>
                        {data.length <= 5 ? (
                          <PieChart>
                            <Pie
                              data={data} cx="50%" cy="50%"
                              innerRadius={50} outerRadius={90}
                              dataKey={hasCount ? "count" : Object.keys(data[0] || {})[1] || "value"}
                              nameKey={firstKey}
                              label={({ name, value }) => `${name}: ${value}`} labelLine={false}
                            >
                              {data.map((_: any, i: number) => (
                                <Cell key={i} fill={CHART_COLORS[i % CHART_COLORS.length]} />
                              ))}
                            </Pie>
                            <Tooltip contentStyle={tooltipStyle} />
                            <Legend iconType="circle" wrapperStyle={{ fontSize: "11px" }} />
                          </PieChart>
                        ) : (
                          <BarChart data={data}>
                            <CartesianGrid strokeDasharray="3 3" stroke="hsl(var(--border))" />
                            <XAxis dataKey={firstKey} tick={{ fontSize: 11 }} stroke="hsl(var(--muted-foreground))" />
                            <YAxis tick={{ fontSize: 11 }} stroke="hsl(var(--muted-foreground))" />
                            <Tooltip contentStyle={tooltipStyle} />
                            <Bar dataKey={hasCount ? "count" : Object.keys(data[0])[1] || "value"} radius={[6, 6, 0, 0]} name="Count">
                              {data.map((_: any, i: number) => (
                                <Cell key={i} fill={CHART_COLORS[i % CHART_COLORS.length]} />
                              ))}
                            </Bar>
                          </BarChart>
                        )}
                      </ResponsiveContainer>
                    </CardContent>
                  </Card>
                );
              })}
            </div>
          ) : !deptSummary && (
            <Card className="border-border/50 bg-muted/20">
              <CardContent className="py-16 text-center">
                <TrendingUp className="h-14 w-14 text-muted-foreground/30 mx-auto mb-3" />
                <p className="text-sm text-muted-foreground font-medium">{displayName} — No data tables registered</p>
                <p className="text-xs text-muted-foreground mt-1">
                  Upload a CSV for this department in Setup, or use the AI assistant to query existing data.
                </p>
              </CardContent>
            </Card>
          )}

          {/* Alerts */}
          {alerts.length > 0 && (
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-base flex items-center gap-2">
                  <AlertTriangle className="h-4 w-4 text-amber-500" />
                  Department Alerts
                  <Badge variant="outline" className="text-[10px] ml-1">{alerts.length}</Badge>
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-2">
                {alerts.map((alert: any, i: number) => (
                  <div key={i} className={`p-3 rounded-lg border flex items-start gap-2 ${SEVERITY_COLORS[alert.severity] || SEVERITY_COLORS.info}`}>
                    <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />
                    <div>
                      <p className="text-sm font-medium">{alert.title}</p>
                      <p className="text-xs opacity-80 mt-0.5">{alert.description}</p>
                    </div>
                    <Badge variant="outline" className="ml-auto text-[9px] shrink-0">{alert.severity}</Badge>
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
            Ask Clinical AI — {displayName}
            <Badge variant="outline" className="text-[10px] bg-primary/10 text-primary border-primary/30 ml-1">
              Live DB
            </Badge>
          </CardTitle>
          <p className="text-xs text-muted-foreground">
            Query {displayName} data directly from the live database via the AI orchestrator
          </p>
        </CardHeader>
        <CardContent>
          <div className="flex flex-wrap gap-2">
            {aiQueries.map((q) => (
              <button
                key={q}
                onClick={() => window.dispatchEvent(new CustomEvent("open-chat-with-query", { detail: q }))}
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
          Live data · Last refreshed {new Date(stats.timestamp).toLocaleTimeString()} · Department: {displayName}
        </p>
      )}
    </div>
  );
}
