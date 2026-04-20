"use client";

import { PageHeader } from "@/components/shared/page-header";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { mockSurgerySchedule } from "@/services/mock-data.service";
import { Stethoscope, Calendar, Clock, CheckCircle } from "lucide-react";

export default function SurgeryPage() {
  return (
    <div className="space-y-6">
      <PageHeader title="Surgery Module" description="Operating room scheduling and theater management" />

      <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
        {[
          { label: "Today's Surgeries", value: 4, icon: Stethoscope, color: "text-primary" },
          { label: "ORs Available", value: "1/3", icon: Calendar, color: "text-emerald-400" },
          { label: "Avg Duration", value: "2.5h", icon: Clock, color: "text-yellow-400" },
          { label: "Completed Today", value: 1, icon: CheckCircle, color: "text-blue-400" },
        ].map((s) => (
          <Card key={s.label}><CardContent className="p-4 flex items-center gap-3"><s.icon className={`h-8 w-8 ${s.color}`} /><div><p className="text-xs text-muted-foreground">{s.label}</p><p className="text-2xl font-bold">{s.value}</p></div></CardContent></Card>
        ))}
      </div>

      <Card>
        <CardHeader className="pb-3"><CardTitle className="text-base">Surgery Schedule</CardTitle></CardHeader>
        <CardContent className="p-0">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Patient</TableHead>
                <TableHead>Procedure</TableHead>
                <TableHead>Surgeon</TableHead>
                <TableHead>OR</TableHead>
                <TableHead>Time</TableHead>
                <TableHead>Status</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {mockSurgerySchedule.map((s) => (
                <TableRow key={s.id}>
                  <TableCell className="font-medium">{s.patient}</TableCell>
                  <TableCell>{s.procedure}</TableCell>
                  <TableCell>{s.surgeon}</TableCell>
                  <TableCell><Badge variant="outline">{s.or}</Badge></TableCell>
                  <TableCell className="text-sm">{s.time}</TableCell>
                  <TableCell>
                    <Badge variant={s.status === "in-progress" ? "default" : "secondary"} className="text-[10px]">
                      {s.status}
                    </Badge>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>
    </div>
  );
}
