"use client";
import { PageHeader } from "@/components/shared/page-header";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { ScanLine, Image, FileText, Clock } from "lucide-react";

export default function RadiologyPage() {
  const scans = [
    { id: 1, patient: "Amit Verma", type: "X-Ray", region: "Right Femur", status: "completed", priority: "high", date: "2026-04-18" },
    { id: 2, patient: "Lakshmi Rao", type: "CT Scan", region: "Chest", status: "in-progress", priority: "medium", date: "2026-04-18" },
    { id: 3, patient: "Rajesh Kumar", type: "MRI", region: "Brain", status: "scheduled", priority: "high", date: "2026-04-19" },
    { id: 4, patient: "Sunita Devi", type: "Ultrasound", region: "Abdomen", status: "completed", priority: "low", date: "2026-04-17" },
  ];
  return (
    <div className="space-y-6">
      <PageHeader title="Radiology" description="Imaging queue, DICOM viewer, and radiology reports" />
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
        {[
          { label: "Scans Today", value: 8, icon: ScanLine, color: "text-primary" },
          { label: "Pending Reports", value: 3, icon: FileText, color: "text-yellow-400" },
          { label: "Equipment Active", value: "2/3", icon: Image, color: "text-emerald-400" },
          { label: "Avg Turnaround", value: "45 min", icon: Clock, color: "text-blue-400" },
        ].map((s) => (
          <Card key={s.label}><CardContent className="p-4 flex items-center gap-3"><s.icon className={`h-8 w-8 ${s.color}`} /><div><p className="text-xs text-muted-foreground">{s.label}</p><p className="text-2xl font-bold">{s.value}</p></div></CardContent></Card>
        ))}
      </div>
      <Card>
        <CardContent className="p-0">
          <div className="divide-y divide-border">
            {scans.map((s) => (
              <div key={s.id} className="flex items-center justify-between p-4 hover:bg-accent/40 transition-colors">
                <div>
                  <p className="text-sm font-medium">{s.patient}</p>
                  <p className="text-xs text-muted-foreground">{s.type} — {s.region}</p>
                </div>
                <div className="flex items-center gap-2">
                  <Badge variant="outline" className="text-[10px]">{s.priority}</Badge>
                  <Badge variant={s.status === "completed" ? "secondary" : s.status === "in-progress" ? "default" : "outline"} className="text-[10px]">{s.status}</Badge>
                </div>
              </div>
            ))}
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
