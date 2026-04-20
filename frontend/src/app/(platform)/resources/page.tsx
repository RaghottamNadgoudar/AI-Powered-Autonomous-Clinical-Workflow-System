"use client";
import { PageHeader } from "@/components/shared/page-header";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { mockBeds, mockEquipment } from "@/services/mock-data.service";
import { BED_STATUS_COLORS } from "@/lib/constants";
import { cn } from "@/lib/utils";
import { Bed, Wrench, Ambulance, Package } from "lucide-react";

export default function ResourcesPage() {
  const bedsByStatus = { available: 0, occupied: 0, cleaning: 0, reserved: 0, maintenance: 0 };
  mockBeds.forEach((b) => { bedsByStatus[b.status]++; });

  return (
    <div className="space-y-6">
      <PageHeader title="Resource Management" description="Beds, equipment, and ambulance allocation" />
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
        {[
          { label: "Total Beds", value: mockBeds.length, icon: Bed, color: "text-primary" },
          { label: "Available", value: bedsByStatus.available, icon: Bed, color: "text-emerald-400" },
          { label: "Equipment", value: mockEquipment.length, icon: Wrench, color: "text-blue-400" },
          { label: "Ambulances", value: 4, icon: Ambulance, color: "text-yellow-400" },
        ].map((s) => (
          <Card key={s.label}><CardContent className="p-4 flex items-center gap-3"><s.icon className={`h-8 w-8 ${s.color}`} /><div><p className="text-xs text-muted-foreground">{s.label}</p><p className="text-2xl font-bold">{s.value}</p></div></CardContent></Card>
        ))}
      </div>
      <Card>
        <CardHeader className="pb-3"><CardTitle className="text-base">All Beds</CardTitle></CardHeader>
        <CardContent>
          <div className="grid grid-cols-3 sm:grid-cols-4 md:grid-cols-6 lg:grid-cols-8 gap-2">
            {mockBeds.map((bed) => (
              <div key={bed.id} className="rounded-lg border p-2 text-center hover:shadow-sm transition-all">
                <div className={cn("h-2 w-2 rounded-full mx-auto mb-1", BED_STATUS_COLORS[bed.status])} />
                <p className="text-xs font-mono font-bold">{bed.number}</p>
                <p className="text-[10px] text-muted-foreground truncate">{bed.patient || bed.status}</p>
              </div>
            ))}
          </div>
          <div className="flex flex-wrap items-center gap-4 mt-4 text-xs text-muted-foreground">
            {Object.entries(BED_STATUS_COLORS).map(([s, c]) => (
              <span key={s} className="flex items-center gap-1.5"><span className={cn("h-2 w-2 rounded-full", c)} />{s}</span>
            ))}
          </div>
        </CardContent>
      </Card>
      <Card>
        <CardHeader className="pb-3"><CardTitle className="text-base">Equipment Status</CardTitle></CardHeader>
        <CardContent>
          <div className="space-y-2">
            {mockEquipment.map((e) => (
              <div key={e.id} className="flex items-center justify-between rounded-lg border p-3">
                <div><p className="text-sm font-medium">{e.name}</p><p className="text-xs text-muted-foreground">{e.type} · {e.department.toUpperCase()}</p></div>
                <Badge variant="outline" className={cn("text-[10px]",
                  e.status === "available" ? "bg-emerald-500/15 text-emerald-400" :
                  e.status === "in-use" ? "bg-blue-500/15 text-blue-400" :
                  "bg-yellow-500/15 text-yellow-400"
                )}>{e.status}</Badge>
              </div>
            ))}
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
