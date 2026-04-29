"use client";

import { PageHeader } from "@/components/shared/page-header";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Ambulance, Clock, Users, AlertTriangle, Activity } from "lucide-react";

const triageQueue = [
  { id: "t1", name: "Amit Verma", age: 29, chief: "Right femur pain after fall", news2: 4, acuity: "Yellow", waitTime: "12 min", status: "awaiting-doctor" },
  { id: "t2", name: "Deepa Kumari", age: 55, chief: "Chest pain, shortness of breath", news2: 8, acuity: "Red", waitTime: "0 min", status: "in-treatment" },
  { id: "t3", name: "Raj Malhotra", age: 42, chief: "Laceration on left hand", news2: 1, acuity: "Green", waitTime: "35 min", status: "waiting" },
  { id: "t4", name: "Sonia Jain", age: 68, chief: "Acute abdominal pain, vomiting", news2: 6, acuity: "Orange", waitTime: "5 min", status: "awaiting-doctor" },
];

const acuityColors: Record<string, string> = { Red: "bg-red-500/15 text-red-400", Orange: "bg-orange-500/15 text-orange-400", Yellow: "bg-yellow-500/15 text-yellow-400", Green: "bg-emerald-500/15 text-emerald-400" };

export default function ERPage() {
  return (
    <div className="space-y-6">
      <PageHeader title="Emergency Room" description="Triage queue, patient tracking, and ER status" />

      <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
        {[
          { label: "Current Patients", value: 12, icon: Users, color: "text-primary" },
          { label: "Avg Wait Time", value: "18 min", icon: Clock, color: "text-yellow-400" },
          { label: "Critical Cases", value: 2, icon: AlertTriangle, color: "text-red-400" },
          { label: "Ambulance Incoming", value: 1, icon: Ambulance, color: "text-blue-400" },
        ].map((s) => (
          <Card key={s.label}>
            <CardContent className="p-4 flex items-center gap-3">
              <s.icon className={`h-8 w-8 ${s.color}`} />
              <div>
                <p className="text-xs text-muted-foreground">{s.label}</p>
                <p className="text-2xl font-bold">{s.value}</p>
              </div>
            </CardContent>
          </Card>
        ))}
      </div>

      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-base flex items-center gap-2">
            <Activity className="h-4 w-4 text-primary" />Triage Queue
          </CardTitle>
        </CardHeader>
        <CardContent>
          <div className="space-y-3">
            {triageQueue.map((p) => (
              <div key={p.id} className="flex items-center justify-between rounded-lg border border-border/60 p-4 hover:bg-accent/40 transition-colors">
                <div className="flex items-center gap-4">
                  <div className="text-center">
                    <p className="text-2xl font-bold">{p.news2}</p>
                    <p className="text-[10px] text-muted-foreground">NEWS2</p>
                  </div>
                  <div>
                    <p className="text-sm font-medium">{p.name} <span className="text-muted-foreground">({p.age}y)</span></p>
                    <p className="text-xs text-muted-foreground mt-0.5">{p.chief}</p>
                  </div>
                </div>
                <div className="flex items-center gap-3">
                  <Badge variant="outline" className={`text-[10px] ${acuityColors[p.acuity]}`}>{p.acuity}</Badge>
                  <div className="text-right">
                    <p className="text-xs flex items-center gap-1"><Clock className="h-3 w-3" />{p.waitTime}</p>
                    <p className="text-[10px] text-muted-foreground mt-0.5">{p.status}</p>
                  </div>
                </div>
              </div>
            ))}
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
