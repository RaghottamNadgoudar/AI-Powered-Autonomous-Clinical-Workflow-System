"use client";

import { useState, useEffect, useCallback } from "react";
import { PageHeader } from "@/components/shared/page-header";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  ScanLine, AlertTriangle, RefreshCw, Loader2,
  Bot, MessageSquare, Activity,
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
  "Radiology queue today",
  "Pending CT scans",
  "X-ray results for patient",
  "MRI appointment availability",
  "Imaging equipment status",
];

export default function RadiologyPage() {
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
      setError(e?.response?.data?.detail || e?.message || "Failed to load radiology data");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { fetch(); }, [fetch]);

  const kpis = stats?.kpis || [];
  const allCharts = stats?.charts || {};
  // Radiology-specific chart or any generic chart
  const radiologyCharts = Object.entries(allCharts).filter(([k]) =>
    k.includes("radiology") || k.includes("scan") || k.includes("imaging")
  );
  const chartsToShow = radiologyCharts.length > 0 ? radiologyCharts : Object.entries(allCharts).slice(0, 1);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Radiology & Imaging"
        description="Live imaging queue, DICOM results, and equipment status"
      >
        <Button variant="outline" size="sm" className="gap-2" onClick={fetch} disabled={loading}>
          {loading ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="h-3.5 w-3.5" />}
          Refresh
        </Button>
      </PageHeader>

      {loading && !stats ? (
        <div className="flex items-center justify-center py-20">
          <Loader2 className="h-8 w-8 animate-spin text-primary" />
          <span className="ml-3 text-muted-foreground text-sm">Loading radiology data...</span>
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
          {kpis.length > 0 ? (
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
              {kpis.slice(0, 4).map((kpi: any, i: number) => {
                const statusColor = kpi.status === "critical" ? "text-red-500" : kpi.status === "warning" ? "text-amber-500" : "text-primary";
                return (
                  <Card key={i} className="hover:shadow-md transition-all border-border/60">
                    <CardContent className="p-4 flex items-center gap-3">
                      <div className="h-10 w-10 rounded-xl flex items-center justify-center bg-primary/10">
                        <ScanLine className={`h-5 w-5 ${statusColor}`} />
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
          ) : (
            <Card className="border-border/50 bg-muted/20">
              <CardContent className="py-12 text-center">
                <ScanLine className="h-12 w-12 text-muted-foreground/30 mx-auto mb-3" />
                <p className="text-sm text-muted-foreground">No radiology data tables configured.</p>
                <p className="text-xs text-muted-foreground mt-1">
                  Use the AI assistant below to query imaging orders and results.
                </p>
              </CardContent>
            </Card>
          )}

          {chartsToShow.length > 0 && (
            <div className="grid grid-cols-1 gap-4">
              {chartsToShow.slice(0, 1).map(([key, data]: [string, any]) => (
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
        </>
      )}

      {/* AI Query Panel */}
      <Card className="border-primary/20 bg-gradient-to-br from-primary/5 to-transparent">
        <CardHeader className="pb-2">
          <CardTitle className="text-base flex items-center gap-2">
            <Bot className="h-4 w-4 text-primary" />
            Ask Clinical AI — Radiology Queries
            <Badge variant="outline" className="text-[10px] bg-primary/10 text-primary border-primary/30 ml-1">Live</Badge>
          </CardTitle>
          <p className="text-xs text-muted-foreground">
            Query imaging queue, scan results, and equipment availability via the AI orchestrator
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

      {stats && (
        <p className="text-[10px] text-muted-foreground text-center">
          Live data · Last refreshed {new Date(stats.timestamp).toLocaleTimeString()}
        </p>
      )}
    </div>
  );
}
