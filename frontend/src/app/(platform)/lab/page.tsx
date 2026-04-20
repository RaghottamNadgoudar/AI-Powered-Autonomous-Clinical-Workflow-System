"use client";

import { PageHeader } from "@/components/shared/page-header";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { mockLabReports } from "@/services/mock-data.service";
import { cn } from "@/lib/utils";
import { FlaskConical, Clock, CheckCircle, AlertTriangle } from "lucide-react";

export default function LabPage() {
  return (
    <div className="space-y-6">
      <PageHeader title="Laboratory" description="Lab test results and diagnostics" />
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
        {[
          { label: "Total Reports", value: mockLabReports.length, icon: FlaskConical, color: "text-primary" },
          { label: "Critical", value: mockLabReports.filter((r) => r.status === "critical").length, icon: AlertTriangle, color: "text-red-400" },
          { label: "Abnormal", value: mockLabReports.filter((r) => r.status === "abnormal").length, icon: Clock, color: "text-yellow-400" },
          { label: "Normal", value: mockLabReports.filter((r) => r.status === "normal").length, icon: CheckCircle, color: "text-emerald-400" },
        ].map((s) => (
          <Card key={s.label}><CardContent className="p-4 flex items-center gap-3"><s.icon className={`h-8 w-8 ${s.color}`} /><div><p className="text-xs text-muted-foreground">{s.label}</p><p className="text-2xl font-bold">{s.value}</p></div></CardContent></Card>
        ))}
      </div>
      <Card>
        <CardHeader className="pb-3"><CardTitle className="text-base">Recent Lab Reports</CardTitle></CardHeader>
        <CardContent className="p-0">
          <Table>
            <TableHeader><TableRow><TableHead>Patient</TableHead><TableHead>Test</TableHead><TableHead>Result</TableHead><TableHead>Reference</TableHead><TableHead>Status</TableHead></TableRow></TableHeader>
            <TableBody>
              {mockLabReports.map((r) => (
                <TableRow key={r.id} className={cn(r.status === "critical" && "bg-red-500/5")}>
                  <TableCell className="font-medium">{r.patient}</TableCell>
                  <TableCell>{r.test}</TableCell>
                  <TableCell className="font-mono text-sm">{r.result}</TableCell>
                  <TableCell className="text-sm text-muted-foreground">{r.reference}</TableCell>
                  <TableCell><Badge variant="outline" className={cn("text-[10px]", r.status === "critical" ? "bg-red-500/15 text-red-400" : r.status === "abnormal" ? "bg-yellow-500/15 text-yellow-400" : "bg-emerald-500/15 text-emerald-400")}>{r.status}</Badge></TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>
    </div>
  );
}
