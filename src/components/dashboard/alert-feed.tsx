"use client";

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { ScrollArea } from "@/components/ui/scroll-area";
import { AlertItem } from "@/types";
import { SEVERITY_COLORS } from "@/lib/constants";
import { cn } from "@/lib/utils";
import { AlertTriangle, Clock } from "lucide-react";

function timeAgo(ts: string): string {
  const diff = Date.now() - new Date(ts).getTime();
  const mins = Math.floor(diff / 60000);
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  return `${Math.floor(hrs / 24)}d ago`;
}

export function AlertFeed({ alerts }: { alerts: AlertItem[] }) {
  return (
    <Card>
      <CardHeader className="pb-3">
        <CardTitle className="text-base flex items-center gap-2">
          <AlertTriangle className="h-4 w-4 text-yellow-500" />
          Active Alerts
          <Badge variant="destructive" className="ml-auto text-[10px]">
            {alerts.filter((a) => !a.acknowledged).length} new
          </Badge>
        </CardTitle>
      </CardHeader>
      <CardContent className="p-0">
        <ScrollArea className="h-[340px]">
          <div className="flex flex-col divide-y divide-border">
            {alerts.map((alert) => (
              <div
                key={alert.id}
                className={cn(
                  "flex items-start gap-3 px-5 py-3.5 hover:bg-accent/40 transition-colors",
                  !alert.acknowledged && "bg-accent/20"
                )}
              >
                <div
                  className={cn(
                    "mt-0.5 h-2 w-2 rounded-full shrink-0",
                    alert.severity === "critical" && "bg-red-500 animate-pulse",
                    alert.severity === "high" && "bg-orange-500",
                    alert.severity === "medium" && "bg-yellow-500",
                    alert.severity === "low" && "bg-blue-500"
                  )}
                />
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-2">
                    <p className="text-sm font-medium truncate">{alert.title}</p>
                    <Badge variant="outline" className={cn("text-[9px] shrink-0", SEVERITY_COLORS[alert.severity])}>
                      {alert.severity}
                    </Badge>
                  </div>
                  <p className="text-xs text-muted-foreground mt-0.5 line-clamp-1">{alert.description}</p>
                  <div className="flex items-center gap-3 mt-1.5 text-[11px] text-muted-foreground">
                    <span>{alert.department}</span>
                    <span className="flex items-center gap-1"><Clock className="h-3 w-3" />{timeAgo(alert.timestamp)}</span>
                  </div>
                </div>
              </div>
            ))}
          </div>
        </ScrollArea>
      </CardContent>
    </Card>
  );
}
