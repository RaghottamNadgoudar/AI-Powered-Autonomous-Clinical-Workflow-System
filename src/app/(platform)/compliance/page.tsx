"use client";
import { PageHeader } from "@/components/shared/page-header";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { ShieldCheck, CheckCircle, AlertTriangle, FileText, Clock } from "lucide-react";

const complianceMetrics = [
  { framework: "HIPAA", score: 94, status: "compliant", lastAudit: "2026-03-15" },
  { framework: "NABH", score: 88, status: "compliant", lastAudit: "2026-02-20" },
  { framework: "JCI", score: 91, status: "compliant", lastAudit: "2026-01-10" },
];

export default function CompliancePage() {
  return (
    <div className="space-y-6">
      <PageHeader title="Compliance" description="HIPAA, NABH, JCI compliance monitoring and audit logs" />
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        {complianceMetrics.map((c) => (
          <Card key={c.framework}>
            <CardContent className="p-5">
              <div className="flex items-center justify-between mb-3">
                <p className="text-sm font-bold">{c.framework}</p>
                <Badge variant="outline" className="bg-emerald-500/15 text-emerald-400 text-[10px]">{c.status}</Badge>
              </div>
              <div className="flex items-end gap-2"><p className="text-4xl font-bold">{c.score}</p><p className="text-sm text-muted-foreground mb-1">/ 100</p></div>
              <div className="w-full bg-muted rounded-full h-2 mt-3"><div className="bg-emerald-500 h-2 rounded-full transition-all" style={{width:`${c.score}%`}} /></div>
              <p className="text-[11px] text-muted-foreground mt-2">Last audit: {c.lastAudit}</p>
            </CardContent>
          </Card>
        ))}
      </div>
      <Card>
        <CardHeader className="pb-3"><CardTitle className="text-base flex items-center gap-2"><FileText className="h-4 w-4 text-primary" />Recent Audit Activity</CardTitle></CardHeader>
        <CardContent>
          <div className="space-y-3">
            {[
              { event: "PHI access review completed", time: "2 hours ago", icon: ShieldCheck, type: "success" },
              { event: "New staff credential verified", time: "5 hours ago", icon: CheckCircle, type: "success" },
              { event: "Consent form missing for P-1007", time: "1 day ago", icon: AlertTriangle, type: "warning" },
              { event: "Monthly compliance report generated", time: "2 days ago", icon: FileText, type: "info" },
            ].map((e, i) => (
              <div key={i} className="flex items-center gap-3 rounded-lg border p-3">
                <e.icon className={`h-5 w-5 ${e.type === "warning" ? "text-yellow-400" : "text-emerald-400"}`} />
                <div className="flex-1"><p className="text-sm">{e.event}</p></div>
                <span className="text-xs text-muted-foreground flex items-center gap-1"><Clock className="h-3 w-3" />{e.time}</span>
              </div>
            ))}
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
