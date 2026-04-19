"use client";

import { PageHeader } from "@/components/shared/page-header";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { mockBeds, mockPatients, mockEquipment } from "@/services/mock-data.service";
import { Department } from "@/types";
import { cn } from "@/lib/utils";
import { BED_STATUS_COLORS } from "@/lib/constants";
import { HeartPulse, Bed, Wind, AlertTriangle, Activity } from "lucide-react";
import Link from "next/link";

export default function ICUPage() {
  const icuBeds = mockBeds.filter((b) => b.department === Department.ICU);
  const icuPatients = mockPatients.filter((p) => p.department === Department.ICU && p.status !== "discharged");
  const ventilators = mockEquipment.filter((e) => e.type === "Ventilator");
  const occupied = icuBeds.filter((b) => b.status === "occupied").length;
  const total = icuBeds.length;
  const utilization = Math.round((occupied / total) * 100);

  return (
    <div className="space-y-6">
      <PageHeader title="ICU Dashboard" description="Intensive Care Unit — Real-time Monitoring">
        <Badge variant={utilization > 85 ? "destructive" : "secondary"} className="text-sm px-3 py-1">
          {utilization}% Utilization
        </Badge>
      </PageHeader>

      {/* Quick stats */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
        {[
          { label: "Total Beds", value: total, icon: Bed, color: "text-primary" },
          { label: "Occupied", value: occupied, icon: HeartPulse, color: "text-red-400" },
          { label: "Critical Patients", value: icuPatients.filter((p) => p.status === "critical").length, icon: AlertTriangle, color: "text-yellow-400" },
          { label: "Ventilators In-Use", value: ventilators.filter((v) => v.status === "in-use").length + "/" + ventilators.length, icon: Wind, color: "text-blue-400" },
        ].map((s) => (
          <Card key={s.label}>
            <CardContent className="p-4 flex items-center gap-3">
              <s.icon className={cn("h-8 w-8", s.color)} />
              <div>
                <p className="text-xs text-muted-foreground">{s.label}</p>
                <p className="text-2xl font-bold">{s.value}</p>
              </div>
            </CardContent>
          </Card>
        ))}
      </div>

      {/* Bed Grid */}
      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-base flex items-center gap-2">
            <Bed className="h-4 w-4 text-primary" />ICU Bed Map
          </CardTitle>
        </CardHeader>
        <CardContent>
          <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 gap-3">
            {icuBeds.map((bed) => (
              <div
                key={bed.id}
                className={cn(
                  "rounded-xl border p-4 transition-all hover:shadow-md",
                  bed.status === "occupied" ? "border-blue-500/30 bg-blue-500/5" :
                  bed.status === "available" ? "border-emerald-500/30 bg-emerald-500/5" :
                  "border-border bg-muted/30"
                )}
              >
                <div className="flex items-center justify-between mb-2">
                  <span className="font-mono text-sm font-bold">{bed.number}</span>
                  <span className={cn("h-2.5 w-2.5 rounded-full", BED_STATUS_COLORS[bed.status])} />
                </div>
                <p className="text-xs text-muted-foreground">{bed.ward}</p>
                {bed.patient && (
                  <Link href={`/patients/${bed.patientId}`} className="text-sm font-medium text-primary hover:underline mt-1 block truncate">
                    {bed.patient}
                  </Link>
                )}
                <Badge variant="outline" className="mt-2 text-[10px]">{bed.status}</Badge>
              </div>
            ))}
          </div>
          {/* Legend */}
          <div className="flex items-center gap-4 mt-4 text-xs text-muted-foreground">
            {Object.entries(BED_STATUS_COLORS).map(([status, color]) => (
              <span key={status} className="flex items-center gap-1.5">
                <span className={cn("h-2 w-2 rounded-full", color)} />
                {status}
              </span>
            ))}
          </div>
        </CardContent>
      </Card>

      {/* ICU Patients */}
      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-base flex items-center gap-2">
            <Activity className="h-4 w-4 text-chart-2" />Current ICU Patients
          </CardTitle>
        </CardHeader>
        <CardContent>
          <div className="space-y-3">
            {icuPatients.map((p) => (
              <div key={p.id} className="flex items-center justify-between rounded-lg border border-border/60 p-3 hover:bg-accent/40 transition-colors">
                <div className="flex items-center gap-3">
                  <div className={cn("h-2.5 w-2.5 rounded-full", p.status === "critical" ? "bg-red-500 animate-pulse" : "bg-emerald-500")} />
                  <div>
                    <Link href={`/patients/${p.id}`} className="text-sm font-medium hover:text-primary">{p.name}</Link>
                    <p className="text-xs text-muted-foreground">{p.diagnosis}</p>
                  </div>
                </div>
                <div className="text-right">
                  <Badge variant="outline" className={cn("text-[10px]", p.status === "critical" ? "bg-red-500/15 text-red-400" : "bg-emerald-500/15 text-emerald-400")}>
                    {p.status}
                  </Badge>
                  <p className="text-[11px] text-muted-foreground mt-1">{p.room}/{p.bed}</p>
                </div>
              </div>
            ))}
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
