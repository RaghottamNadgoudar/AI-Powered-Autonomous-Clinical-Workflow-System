"use client";

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";
import { DepartmentStatus } from "@/types";
import { STATUS_COLORS } from "@/lib/constants";
import { Activity, AlertTriangle, Users } from "lucide-react";

export function DepartmentStatusGrid({ departments }: { departments: DepartmentStatus[] }) {
  return (
    <Card>
      <CardHeader className="pb-3">
        <CardTitle className="text-base flex items-center gap-2">
          <Activity className="h-4 w-4 text-primary" />
          Department Status
        </CardTitle>
      </CardHeader>
      <CardContent>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          {departments.map((dept) => (
            <div
              key={dept.id}
              className="flex items-center justify-between rounded-xl border border-border/60 p-3 hover:bg-accent/50 transition-colors"
            >
              <div className="flex items-center gap-3">
                <div
                  className={cn(
                    "h-2.5 w-2.5 rounded-full shrink-0",
                    dept.status === "normal" && "bg-emerald-500",
                    dept.status === "warning" && "bg-yellow-500 animate-pulse",
                    dept.status === "critical" && "bg-red-500 animate-pulse"
                  )}
                />
                <div>
                  <p className="text-sm font-medium">{dept.name}</p>
                  <div className="flex items-center gap-2 mt-0.5">
                    <span className="text-[11px] text-muted-foreground flex items-center gap-1">
                      <Users className="h-3 w-3" /> {dept.activeCases}
                    </span>
                    {dept.alerts > 0 && (
                      <span className="text-[11px] text-yellow-500 flex items-center gap-1">
                        <AlertTriangle className="h-3 w-3" /> {dept.alerts}
                      </span>
                    )}
                  </div>
                </div>
              </div>
              <div className="flex flex-col items-end gap-1">
                <Badge variant="secondary" className={cn("text-[10px]", STATUS_COLORS[dept.status])}>
                  {dept.load}% load
                </Badge>
              </div>
            </div>
          ))}
        </div>
      </CardContent>
    </Card>
  );
}
