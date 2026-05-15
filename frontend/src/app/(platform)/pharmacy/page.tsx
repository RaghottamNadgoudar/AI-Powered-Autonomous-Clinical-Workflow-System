"use client";

import { useState, useEffect, useCallback } from "react";
import { PageHeader } from "@/components/shared/page-header";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Syringe, Package, AlertTriangle, ClipboardList,
  RefreshCw, Loader2, Bot, Pill, TrendingDown, BarChart2,
  MessageSquare,
} from "lucide-react";
import {
  BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip,
  ResponsiveContainer, Cell,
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

interface PharmacyStats {
  kpis: Array<{ label: string; value: string | number; icon: string; status?: string }>;
  charts: Record<string, Array<Record<string, any>>>;
  alerts: Array<{ severity: string; title: string; description: string }>;
  timestamp: string;
}

const SEVERITY_STYLES: Record<string, string> = {
  critical: "border-red-500/50 bg-red-500/5 text-red-500",
  high: "border-orange-500/50 bg-orange-500/5 text-orange-500",
  medium: "border-yellow-500/50 bg-yellow-500/5 text-yellow-500",
  low: "border-blue-500/50 bg-blue-500/5 text-blue-500",
};

const AI_QUERIES = [
  "Is Fentanyl 50mcg/mL available?",
  "Which drugs are low stock?",
  "Show all controlled substances",
  "Morphine availability in pharmacy",
  "Check antibiotic inventory",
];

export default function PharmacyPage() {
  const [stats, setStats] = useState<PharmacyStats | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const fetch = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const { data } = await apiClient.get("/dashboard/stats");
      setStats(data);
    } catch (e: any) {
      setError(e?.response?.data?.detail || e?.message || "Failed to load pharmacy data");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { fetch(); }, [fetch]);

  const drugCategories = stats?.charts?.drug_categories || [];
  const alerts = stats?.alerts || [];
  const kpis = stats?.kpis || [];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Pharmacy"
        description="Live inventory, low-stock alerts, and drug category analytics"
      >
        <Button variant="outline" size="sm" className="gap-2" onClick={fetch} disabled={loading}>
          {loading ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="h-3.5 w-3.5" />}
          Refresh
        </Button>
      </PageHeader>

      {/* KPI Cards */}
      {loading && !stats ? (
        <div className="flex items-center justify-center py-20">
          <Loader2 className="h-8 w-8 animate-spin text-primary" />
          <span className="ml-3 text-muted-foreground text-sm">Loading pharmacy data...</span>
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
          <div className="grid grid-cols-2 sm:grid-cols-3 gap-4">
            {kpis.slice(0, 6).map((kpi, i) => {
              const statusColor =
                kpi.status === "critical" ? "text-red-500" :
                kpi.status === "warning" ? "text-amber-500" :
                "text-emerald-500";
              const iconBg =
                kpi.status === "critical" ? "bg-red-500/10" :
                kpi.status === "warning" ? "bg-amber-500/10" :
                "bg-primary/10";
              return (
                <Card key={i} className="relative overflow-hidden hover:shadow-md transition-all hover:scale-[1.01] border-border/60">
                  <CardContent className="p-5">
                    <div className="flex items-start justify-between">
                      <div className="space-y-1">
                        <p className="text-xs font-medium text-muted-foreground uppercase tracking-wider">{kpi.label}</p>
                        <p className={`text-2xl font-bold ${statusColor}`}>{kpi.value}</p>
                      </div>
                      <div className={`h-10 w-10 rounded-xl flex items-center justify-center ${iconBg}`}>
                        <Pill className={`h-5 w-5 ${statusColor}`} />
                      </div>
                    </div>
                    {kpi.status && kpi.status !== "normal" && (
                      <Badge variant="outline" className={`mt-2 text-[10px] ${kpi.status === "critical" ? "bg-red-500/10 text-red-500 border-red-500/30" : "bg-amber-500/10 text-amber-500 border-amber-500/30"}`}>
                        {kpi.status === "critical" ? "⚠ Critical" : "⚡ Attention"}
                      </Badge>
                    )}
                  </CardContent>
                  <div className={`absolute bottom-0 left-0 right-0 h-0.5 ${kpi.status === "critical" ? "bg-red-500" : kpi.status === "warning" ? "bg-amber-500" : "bg-primary/30"}`} />
                </Card>
              );
            })}
          </div>

          {/* Drug Category Chart */}
          {drugCategories.length > 0 && (
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-base flex items-center gap-2">
                  <BarChart2 className="h-4 w-4 text-chart-1" />
                  Drug Categories (Live Inventory)
                </CardTitle>
              </CardHeader>
              <CardContent>
                <ResponsiveContainer width="100%" height={280}>
                  <BarChart data={drugCategories}>
                    <CartesianGrid strokeDasharray="3 3" stroke="hsl(var(--border))" />
                    <XAxis dataKey="category" tick={{ fontSize: 11 }} stroke="hsl(var(--muted-foreground))" />
                    <YAxis tick={{ fontSize: 12 }} stroke="hsl(var(--muted-foreground))" />
                    <Tooltip contentStyle={tooltipStyle} />
                    <Bar dataKey="count" radius={[6, 6, 0, 0]} name="Items">
                      {drugCategories.map((_, i) => (
                        <Cell key={i} fill={CHART_COLORS[i % CHART_COLORS.length]} />
                      ))}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </CardContent>
            </Card>
          )}

          {/* Low Stock Alerts */}
          {alerts.length > 0 && (
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-base flex items-center gap-2">
                  <TrendingDown className="h-4 w-4 text-amber-500" />
                  Inventory Alerts
                  <Badge variant="outline" className="text-[10px] ml-1">{alerts.length}</Badge>
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-2">
                {alerts.map((alert, i) => (
                  <div key={i} className={`p-3 rounded-lg border flex items-start gap-2 ${SEVERITY_STYLES[alert.severity] || SEVERITY_STYLES.low}`}>
                    <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />
                    <div>
                      <p className="text-sm font-medium">{alert.title}</p>
                      <p className="text-xs opacity-80 mt-0.5">{alert.description}</p>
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
            Ask Clinical AI
            <Badge variant="outline" className="text-[10px] bg-primary/10 text-primary border-primary/30 ml-1">Live</Badge>
          </CardTitle>
          <p className="text-xs text-muted-foreground">
            Query pharmacy inventory, drug availability, and order status in natural language
          </p>
        </CardHeader>
        <CardContent>
          <div className="flex flex-wrap gap-2">
            {AI_QUERIES.map((q) => (
              <button
                key={q}
                onClick={() => {
                  const event = new CustomEvent("open-chat-with-query", { detail: q });
                  window.dispatchEvent(event);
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
          Live data · Last refreshed {new Date(stats.timestamp).toLocaleTimeString()}
        </p>
      )}
    </div>
  );
}
