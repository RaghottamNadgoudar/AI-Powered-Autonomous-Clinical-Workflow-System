"use client";

import { useState, useEffect, useCallback } from "react";
import { PageHeader } from "@/components/shared/page-header";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { Activity, AlertTriangle, Database, RefreshCw, Loader2, LayoutGrid } from "lucide-react";
import apiClient from "@/lib/api-client";

export default function DepartmentsPage() {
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
      setError(e?.response?.data?.detail || e?.message || "Failed to load departments");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { fetch(); }, [fetch]);

  const departments = stats?.departments || [];
  const registeredDepts = stats?.registered_departments || [];

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <PageHeader
          title="Departments"
          description="Live department registry, record counts, and alert status"
        />
        <Button variant="outline" size="sm" className="gap-2" onClick={fetch} disabled={loading}>
          {loading ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="h-3.5 w-3.5" />}
          Refresh
        </Button>
      </div>

      {registeredDepts.length > 0 && (
        <div className="flex flex-wrap gap-2">
          <span className="text-xs text-muted-foreground self-center">Registered:</span>
          {registeredDepts.map((d: string) => (
            <Badge key={d} variant="outline" className="text-[10px] capitalize">
              {d}
            </Badge>
          ))}
        </div>
      )}

      {loading && !stats ? (
        <div className="flex items-center justify-center py-20">
          <Loader2 className="h-8 w-8 animate-spin text-primary" />
          <span className="ml-3 text-muted-foreground text-sm">Loading departments...</span>
        </div>
      ) : error ? (
        <Card className="border-red-500/30 bg-red-500/5">
          <CardContent className="p-4 text-sm text-red-500 flex items-center gap-2">
            <AlertTriangle className="h-4 w-4 shrink-0" />
            {error}
          </CardContent>
        </Card>
      ) : departments.length > 0 ? (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
          {departments.map((dept: any) => (
            <Card
              key={dept.slug}
              className={cn(
                "hover:shadow-lg hover:-translate-y-0.5 transition-all border-border/60 h-full",
                dept.status === "warning" && "border-amber-500/40"
              )}
            >
              <CardContent className="p-5">
                <div className="flex items-center justify-between mb-3">
                  <div className="flex items-center gap-2">
                    <div className={cn(
                      "h-8 w-8 rounded-lg flex items-center justify-center",
                      dept.status === "warning" ? "bg-amber-500/10" : "bg-primary/10"
                    )}>
                      <Database className={cn(
                        "h-4 w-4",
                        dept.status === "warning" ? "text-amber-500" : "text-primary"
                      )} />
                    </div>
                    <h3 className="font-semibold capitalize">{dept.slug}</h3>
                  </div>
                  <Badge
                    variant="outline"
                    className={cn(
                      "text-[10px]",
                      dept.status === "warning"
                        ? "bg-amber-500/10 text-amber-500 border-amber-500/30"
                        : "bg-emerald-500/10 text-emerald-500 border-emerald-500/30"
                    )}
                  >
                    {dept.status}
                  </Badge>
                </div>

                {/* Record count bar */}
                <div className="mb-3">
                  <div className="flex justify-between text-xs text-muted-foreground mb-1">
                    <span>Records</span>
                    <span className="font-mono font-medium">{dept.records}</span>
                  </div>
                  <div className="w-full bg-muted rounded-full h-1.5">
                    <div
                      className={cn("h-1.5 rounded-full transition-all", dept.alert_count > 0 ? "bg-amber-500" : "bg-primary/50")}
                      style={{ width: `${Math.min(100, (dept.records / 200) * 100)}%` }}
                    />
                  </div>
                </div>

                <div className="flex items-center justify-between text-xs text-muted-foreground">
                  <span className="flex items-center gap-1">
                    <Activity className="h-3 w-3" />
                    {dept.table}
                  </span>
                  {dept.alert_count > 0 && (
                    <span className="flex items-center gap-1 text-amber-500">
                      <AlertTriangle className="h-3 w-3" />
                      {dept.alert_count} alerts
                    </span>
                  )}
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      ) : (
        <Card className="border-border/50 bg-muted/20">
          <CardContent className="py-16 text-center">
            <LayoutGrid className="h-14 w-14 text-muted-foreground/30 mx-auto mb-3" />
            <p className="text-sm text-muted-foreground">No departments configured yet.</p>
            <p className="text-xs text-muted-foreground mt-1">Use the Setup module to configure hospital departments.</p>
          </CardContent>
        </Card>
      )}

      {stats && (
        <p className="text-[10px] text-muted-foreground text-center">
          Live data · Last refreshed {new Date(stats.timestamp).toLocaleTimeString()} · {departments.length} departments active
        </p>
      )}
    </div>
  );
}
