"use client";

import { Card, CardContent } from "@/components/ui/card";
import { cn } from "@/lib/utils";
import { TrendingUp, TrendingDown, Minus } from "lucide-react";
import { KPIStat } from "@/types";

export function StatCard({ stat, index }: { stat: KPIStat; index: number }) {
  return (
    <Card
      className={cn(
        "relative overflow-hidden transition-all hover:shadow-lg hover:-translate-y-0.5 animate-fade-in-up"
      )}
      style={{ animationDelay: `${index * 80}ms` }}
    >
      <CardContent className="p-5">
        <div className="flex items-start justify-between">
          <div className="space-y-2">
            <p className="text-xs font-medium text-muted-foreground uppercase tracking-wider">{stat.label}</p>
            <p className="text-3xl font-bold tracking-tight">{stat.value}</p>
          </div>
          <div
            className={cn(
              "flex items-center gap-1 rounded-full px-2 py-1 text-xs font-medium",
              stat.trend === "up" && "bg-emerald-500/10 text-emerald-500",
              stat.trend === "down" && "bg-red-500/10 text-red-400",
              stat.trend === "neutral" && "bg-muted text-muted-foreground"
            )}
          >
            {stat.trend === "up" && <TrendingUp className="h-3 w-3" />}
            {stat.trend === "down" && <TrendingDown className="h-3 w-3" />}
            {stat.trend === "neutral" && <Minus className="h-3 w-3" />}
            {stat.change !== undefined && (
              <span>{stat.change > 0 ? "+" : ""}{stat.change}%</span>
            )}
          </div>
        </div>
        {stat.changeLabel && (
          <p className="text-[11px] text-muted-foreground mt-2">{stat.changeLabel}</p>
        )}
        {/* Decorative gradient bar */}
        <div className="absolute bottom-0 left-0 right-0 h-1 bg-gradient-to-r from-primary/60 via-chart-2/60 to-chart-4/60" />
      </CardContent>
    </Card>
  );
}
