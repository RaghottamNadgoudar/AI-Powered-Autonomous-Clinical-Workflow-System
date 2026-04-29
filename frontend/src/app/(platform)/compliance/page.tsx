"use client";
import { useEffect, useState } from "react";
import { PageHeader } from "@/components/shared/page-header";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { ShieldCheck, CheckCircle, AlertTriangle, FileText, Clock, Loader2, User } from "lucide-react";
import { auditService } from "@/services/audit.service";
import { AuditLogEntry } from "@/types";
import { formatDistanceToNow } from "date-fns";

const complianceMetrics = [
  { framework: "HIPAA", score: 94, status: "compliant", lastAudit: "2026-03-15" },
  { framework: "NABH", score: 88, status: "compliant", lastAudit: "2026-02-20" },
  { framework: "JCI", score: 91, status: "compliant", lastAudit: "2026-01-10" },
];

export default function CompliancePage() {
  const [logs, setLogs] = useState<AuditLogEntry[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    async function fetchLogs() {
      try {
        const data = await auditService.getLogs(15);
        setLogs(data.logs);
      } catch (error) {
        console.error("Failed to fetch audit logs:", error);
      } finally {
        setLoading(false);
      }
    }
    fetchLogs();
  }, []);

  const getEventIcon = (type: string) => {
    switch (type) {
      case "API_CALL": return FileText;
      case "LLM_CALL": return ShieldCheck;
      case "SYSTEM_EVENT": return CheckCircle;
      default: return FileText;
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader title="Compliance & Audit" description="Real-time HIPAA compliance monitoring and immutable audit trail" />
      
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
        <CardHeader className="pb-3 flex flex-row items-center justify-between">
          <CardTitle className="text-base flex items-center gap-2">
            <FileText className="h-4 w-4 text-primary" />
            Immutable Audit Trail (Real-time)
          </CardTitle>
          <Badge variant="secondary" className="text-[10px]">Supabase Backed</Badge>
        </CardHeader>
        <CardContent>
          {loading ? (
            <div className="flex flex-col items-center justify-center py-12 gap-3 text-muted-foreground">
              <Loader2 className="h-8 w-8 animate-spin" />
              <p className="text-sm">Fetching immutable logs...</p>
            </div>
          ) : (
            <div className="space-y-3">
              {logs.length === 0 ? (
                <div className="text-center py-8 text-muted-foreground text-sm border rounded-lg border-dashed">
                  No audit logs found.
                </div>
              ) : (
                logs.map((log) => {
                  const Icon = getEventIcon(log.event_type);
                  return (
                    <div key={log.id} className="flex items-center gap-3 rounded-lg border border-border/60 p-3 hover:bg-accent/40 transition-colors">
                      <div className="h-8 w-8 rounded-full bg-primary/5 flex items-center justify-center shrink-0">
                        <Icon className="h-4 w-4 text-primary" />
                      </div>
                      <div className="flex-1 min-w-0">
                        <div className="flex items-center gap-2">
                          <p className="text-sm font-medium truncate">{log.action}</p>
                          <Badge variant="outline" className="text-[9px] h-4 px-1 opacity-70">{log.event_type}</Badge>
                        </div>
                        <div className="flex items-center gap-2 mt-0.5">
                          <span className="text-[10px] text-muted-foreground flex items-center gap-1">
                            <User className="h-3 w-3" /> {log.actor_id}
                          </span>
                          {log.model_used && (
                            <span className="text-[10px] text-muted-foreground px-1.5 py-0.5 bg-muted rounded">
                              {log.model_used.split("/").pop()}
                            </span>
                          )}
                        </div>
                      </div>
                      <div className="text-right shrink-0">
                        <span className="text-[10px] text-muted-foreground flex items-center gap-1 justify-end">
                          <Clock className="h-3 w-3" />
                          {formatDistanceToNow(new Date(log.timestamp), { addSuffix: true })}
                        </span>
                        <p className="text-[9px] font-mono text-muted-foreground mt-0.5 opacity-50">
                          {log.entry_hash.slice(0, 8)}...
                        </p>
                      </div>
                    </div>
                  );
                })
              )}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
