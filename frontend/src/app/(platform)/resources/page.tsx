"use client";

import { useState, useEffect, useCallback } from "react";
import { PageHeader } from "@/components/shared/page-header";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import {
  Bed, AlertTriangle, RefreshCw, Loader2, Bot,
  MessageSquare, Database, LayoutGrid,
} from "lucide-react";
import apiClient from "@/lib/api-client";

const BED_COLORS: Record<string, string> = {
  occupied: "bg-blue-500",
  available: "bg-emerald-500",
  cleaning: "bg-yellow-500",
  reserved: "bg-purple-500",
  maintenance: "bg-gray-400",
};

const AI_QUERIES = [
  "How many beds are available?",
  "ICU bed status",
  "Available beds in ER",
  "Which beds are in maintenance?",
  "Admit patient to available bed",
];

export default function ResourcesPage() {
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
      setError(e?.response?.data?.detail || e?.message || "Failed to load resource data");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { fetch(); }, [fetch]);

  const kpis = stats?.kpis || [];
  const departments = stats?.departments || [];

  // Extract bed-related KPIs
  const bedKpis = kpis.filter((k: any) =>
    k.label.toLowerCase().includes("bed") || k.label.toLowerCase().includes("icu") || k.label.toLowerCase().includes("occupan")
  );
  const allKpis = bedKpis.length > 0 ? bedKpis : kpis.slice(0, 4);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Resource Management"
        description="Live bed capacity, department occupancy, and resource allocation"
      >
        <Button variant="outline" size="sm" className="gap-2" onClick={fetch} disabled={loading}>
          {loading ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="h-3.5 w-3.5" />}
          Refresh
        </Button>
      </PageHeader>

      {loading && !stats ? (
        <div className="flex items-center justify-center py-20">
          <Loader2 className="h-8 w-8 animate-spin text-primary" />
          <span className="ml-3 text-muted-foreground text-sm">Loading resource data...</span>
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
          {/* KPI Grid */}
          {allKpis.length > 0 && (
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
              {allKpis.map((kpi: any, i: number) => {
                const statusColor =
                  kpi.status === "critical" ? "text-red-500" :
                  kpi.status === "warning" ? "text-amber-500" :
                  "text-emerald-500";
                return (
                  <Card key={i} className="hover:shadow-md transition-all border-border/60">
                    <CardContent className="p-4 flex items-center gap-3">
                      <div className={`h-10 w-10 rounded-xl flex items-center justify-center ${kpi.status === "critical" ? "bg-red-500/10" : "bg-primary/10"}`}>
                        <Bed className={`h-5 w-5 ${statusColor}`} />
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

          {/* Department Overview as Resource Grid */}
          {departments.length > 0 && (
            <Card>
              <CardHeader className="pb-3">
                <CardTitle className="text-base flex items-center gap-2">
                  <LayoutGrid className="h-4 w-4 text-primary" />
                  Department Capacity Overview
                </CardTitle>
              </CardHeader>
              <CardContent>
                <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-3">
                  {departments.map((dept: any) => (
                    <div
                      key={dept.slug}
                      className={cn(
                        "rounded-xl border p-4 transition-all hover:shadow-md",
                        dept.status === "warning" ? "border-amber-500/40 bg-amber-500/5" : "border-border/60 bg-card"
                      )}
                    >
                      <div className="flex items-center gap-2 mb-2">
                        <div className={`h-2.5 w-2.5 rounded-full ${dept.alert_count > 0 ? "bg-amber-500 animate-pulse" : "bg-emerald-500"}`} />
                        <p className="text-sm font-medium capitalize">{dept.slug}</p>
                      </div>
                      <p className="text-2xl font-bold">{dept.records}</p>
                      <p className="text-xs text-muted-foreground">records</p>
                      {dept.alert_count > 0 && (
                        <Badge variant="outline" className="mt-2 text-[10px] bg-amber-500/10 text-amber-500 border-amber-500/30">
                          {dept.alert_count} alerts
                        </Badge>
                      )}
                    </div>
                  ))}
                </div>

                {/* Legend */}
                <div className="flex items-center gap-4 mt-4 text-xs text-muted-foreground">
                  {Object.entries(BED_COLORS).map(([status, color]) => (
                    <span key={status} className="flex items-center gap-1.5">
                      <span className={cn("h-2 w-2 rounded-full", color)} />
                      {status}
                    </span>
                  ))}
                </div>
              </CardContent>
            </Card>
          )}

          {kpis.length === 0 && departments.length === 0 && (
            <Card className="border-border/50 bg-muted/20">
              <CardContent className="py-12 text-center">
                <Bed className="h-12 w-12 text-muted-foreground/30 mx-auto mb-3" />
                <p className="text-sm text-muted-foreground">No resource data configured yet.</p>
                <p className="text-xs text-muted-foreground mt-1">Use the AI assistant to query bed and resource availability.</p>
              </CardContent>
            </Card>
          )}
        </>
      ) : null}

      {/* AI Query Panel */}
      <Card className="border-primary/20 bg-gradient-to-br from-primary/5 to-transparent">
        <CardHeader className="pb-2">
          <CardTitle className="text-base flex items-center gap-2">
            <Bot className="h-4 w-4 text-primary" />
            Ask Clinical AI — Resource Queries
            <Badge variant="outline" className="text-[10px] bg-primary/10 text-primary border-primary/30 ml-1">Live</Badge>
          </CardTitle>
          <p className="text-xs text-muted-foreground">
            Query bed availability, department capacity, and resource allocation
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
