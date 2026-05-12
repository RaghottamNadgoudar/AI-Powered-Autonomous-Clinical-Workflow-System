"use client";

import { useState, useEffect, useCallback } from "react";
import { PageHeader } from "@/components/shared/page-header";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import {
  DollarSign,
  TrendingUp,
  FileText,
  CreditCard,
  ShieldCheck,
  AlertTriangle,
  Clock,
  Download,
  RefreshCw,
} from "lucide-react";

const API = process.env.NEXT_PUBLIC_BACKEND_URL || "http://localhost:8000";

/* ── helpers ──────────────────────────────────────────────────────────── */

function statusColor(status: string) {
  const s = (status || "").toLowerCase();
  if (["paid", "approved", "active"].includes(s)) return "bg-emerald-500/15 text-emerald-400 border-emerald-500/30";
  if (["pending", "draft", "in_review"].includes(s)) return "bg-yellow-500/15 text-yellow-400 border-yellow-500/30";
  if (["denied", "expired"].includes(s)) return "bg-red-500/15 text-red-400 border-red-500/30";
  if (["submitted", "appealed"].includes(s)) return "bg-blue-500/15 text-blue-400 border-blue-500/30";
  if (["partial"].includes(s)) return "bg-orange-500/15 text-orange-400 border-orange-500/30";
  if (["closed"].includes(s)) return "bg-zinc-500/15 text-zinc-400 border-zinc-500/30";
  return "bg-zinc-500/15 text-zinc-400 border-zinc-500/30";
}

function fmt(n: number | string | null | undefined) {
  const v = Number(n || 0);
  return v.toLocaleString("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 });
}

/* ── types ────────────────────────────────────────────────────────────── */

interface Invoice { invoice_id: string; patient_id: string; total_amount: number; status: string; due_date: string; insurance_provider: string | null; created_at: string }
interface Claim   { claim_id: string; patient_id: string; encounter_id: string; status: string; total_charge: number; total_paid: number; total_adjusted: number; submitted_at: string; adjudicated_at: string | null; insurance_policy_id: string | null }
interface PA      { auth_id: string; patient_id: string; cpt_code: string; icd10_code: string; status: string; requested_at: string; auth_number: string | null; auth_expiry: string | null }
interface Denial  { denial_id: string; claim_id: string; denial_code: string; denial_reason: string; corrective_action: string | null; action_taken: string | null; resolved_at: string | null; created_at: string }

/* ── main component ───────────────────────────────────────────────────── */

export default function FinancePage() {
  const [invoices, setInvoices] = useState<Invoice[]>([]);
  const [claims, setClaims] = useState<Claim[]>([]);
  const [pas, setPas] = useState<PA[]>([]);
  const [denials, setDenials] = useState<Denial[]>([]);
  const [loading, setLoading] = useState(true);

  const fetchData = useCallback(async () => {
    setLoading(true);
    try {
      const token = typeof window !== "undefined" ? localStorage.getItem("token") : null;
      const headers: Record<string, string> = token ? { Authorization: `Bearer ${token}` } : {};

      const [invRes, clmRes, paRes, dnlRes] = await Promise.allSettled([
        fetch(`${API}/api/billing/forms/data/invoices`, { headers }).then(r => r.ok ? r.json() : []),
        fetch(`${API}/api/billing/forms/data/claims`, { headers }).then(r => r.ok ? r.json() : []),
        fetch(`${API}/api/billing/forms/data/prior_auths`, { headers }).then(r => r.ok ? r.json() : []),
        fetch(`${API}/api/billing/forms/data/denials`, { headers }).then(r => r.ok ? r.json() : []),
      ]);

      setInvoices(invRes.status === "fulfilled" ? (invRes.value || []) : []);
      setClaims(clmRes.status === "fulfilled" ? (clmRes.value || []) : []);
      setPas(paRes.status === "fulfilled" ? (paRes.value || []) : []);
      setDenials(dnlRes.status === "fulfilled" ? (dnlRes.value || []) : []);
    } catch { /* silently fail — UI shows empty state */ }
    setLoading(false);
  }, []);

  useEffect(() => { fetchData(); }, [fetchData]);

  /* ── KPIs ─────────────────────────────────────────────────────────── */
  const totalRevenue = invoices.reduce((s, i) => s + Number(i.total_amount || 0), 0);
  const outstanding = invoices.filter(i => i.status === "pending").reduce((s, i) => s + Number(i.total_amount || 0), 0);
  const claimsPending = claims.filter(c => ["submitted", "in_review", "appealed"].includes(c.status)).length;
  const denialRate = claims.length > 0 ? Math.round((claims.filter(c => c.status === "denied").length / claims.length) * 100) : 0;

  const kpis = [
    { label: "Total Revenue", value: fmt(totalRevenue), icon: DollarSign, color: "text-emerald-400" },
    { label: "Outstanding AR", value: fmt(outstanding), icon: CreditCard, color: "text-yellow-400" },
    { label: "Claims Pending", value: claimsPending, icon: Clock, color: "text-blue-400" },
    { label: "Denial Rate", value: `${denialRate}%`, icon: AlertTriangle, color: denialRate > 15 ? "text-red-400" : "text-emerald-400" },
  ];

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <PageHeader title="Finance & Billing" description="Revenue cycle management, claims, and insurance operations" />
        <Button variant="outline" size="sm" onClick={fetchData} disabled={loading} className="gap-2">
          <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} /> Refresh
        </Button>
      </div>

      {/* KPI Cards */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
        {kpis.map((s) => (
          <Card key={s.label} className="border-border/50 bg-card/50 backdrop-blur-sm">
            <CardContent className="p-4 flex items-center gap-3">
              <div className={`p-2.5 rounded-xl bg-muted/50`}>
                <s.icon className={`h-6 w-6 ${s.color}`} />
              </div>
              <div>
                <p className="text-xs text-muted-foreground">{s.label}</p>
                <p className="text-xl font-bold tracking-tight">{s.value}</p>
              </div>
            </CardContent>
          </Card>
        ))}
      </div>

      {/* Tabs */}
      <Tabs defaultValue="claims" className="space-y-4">
        <TabsList className="bg-muted/50 backdrop-blur-sm">
          <TabsTrigger value="claims" className="gap-1.5"><FileText className="h-3.5 w-3.5" /> Claims</TabsTrigger>
          <TabsTrigger value="invoices" className="gap-1.5"><DollarSign className="h-3.5 w-3.5" /> Invoices</TabsTrigger>
          <TabsTrigger value="prior_auth" className="gap-1.5"><ShieldCheck className="h-3.5 w-3.5" /> Prior Auth</TabsTrigger>
          <TabsTrigger value="denials" className="gap-1.5"><AlertTriangle className="h-3.5 w-3.5" /> Denials</TabsTrigger>
          <TabsTrigger value="reports" className="gap-1.5"><TrendingUp className="h-3.5 w-3.5" /> Reports</TabsTrigger>
        </TabsList>

        {/* ── Claims Tab ──────────────────────────────────────── */}
        <TabsContent value="claims">
          <Card className="border-border/50">
            <CardHeader className="pb-3">
              <CardTitle className="text-lg">Insurance Claims Pipeline</CardTitle>
            </CardHeader>
            <CardContent>
              {/* Status pipeline mini-cards */}
              <div className="flex gap-2 mb-4 flex-wrap">
                {["draft", "submitted", "in_review", "approved", "denied", "appealed", "paid", "closed"].map(st => {
                  const count = claims.filter(c => c.status === st).length;
                  return (
                    <Badge key={st} variant="outline" className={`${statusColor(st)} text-xs px-2.5 py-1`}>
                      {st.replace("_", " ").toUpperCase()} ({count})
                    </Badge>
                  );
                })}
              </div>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Claim ID</TableHead>
                    <TableHead>Patient</TableHead>
                    <TableHead>Status</TableHead>
                    <TableHead className="text-right">Charge</TableHead>
                    <TableHead className="text-right">Paid</TableHead>
                    <TableHead className="text-right">Balance</TableHead>
                    <TableHead>Submitted</TableHead>
                    <TableHead>Actions</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {claims.length === 0 ? (
                    <TableRow><TableCell colSpan={8} className="text-center text-muted-foreground py-8">No claims found. Submit claims via the AI chat interface.</TableCell></TableRow>
                  ) : claims.map(c => {
                    const balance = Number(c.total_charge || 0) - Number(c.total_paid || 0) - Number(c.total_adjusted || 0);
                    return (
                      <TableRow key={c.claim_id}>
                        <TableCell className="font-mono text-xs">{c.claim_id}</TableCell>
                        <TableCell className="font-mono text-xs">{c.patient_id}</TableCell>
                        <TableCell><Badge variant="outline" className={`${statusColor(c.status)} text-xs`}>{c.status.toUpperCase()}</Badge></TableCell>
                        <TableCell className="text-right">{fmt(c.total_charge)}</TableCell>
                        <TableCell className="text-right">{fmt(c.total_paid)}</TableCell>
                        <TableCell className="text-right font-medium">{fmt(Math.max(0, balance))}</TableCell>
                        <TableCell className="text-xs text-muted-foreground">{c.submitted_at?.slice(0, 10) || "—"}</TableCell>
                        <TableCell>
                          <div className="flex gap-1">
                            <Button variant="ghost" size="sm" className="h-7 px-2 text-xs" onClick={() => window.open(`${API}/api/billing/forms/eob/${c.claim_id}/pdf`, "_blank")}>
                              <Download className="h-3 w-3 mr-1" /> EOB
                            </Button>
                            <Button variant="ghost" size="sm" className="h-7 px-2 text-xs" onClick={() => window.open(`${API}/api/billing/forms/cms1500/${c.claim_id}/pdf`, "_blank")}>
                              CMS
                            </Button>
                          </div>
                        </TableCell>
                      </TableRow>
                    );
                  })}
                </TableBody>
              </Table>
            </CardContent>
          </Card>
        </TabsContent>

        {/* ── Invoices Tab ────────────────────────────────────── */}
        <TabsContent value="invoices">
          <Card className="border-border/50">
            <CardHeader className="pb-3"><CardTitle className="text-lg">Patient Invoices</CardTitle></CardHeader>
            <CardContent>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Invoice ID</TableHead>
                    <TableHead>Patient</TableHead>
                    <TableHead className="text-right">Amount</TableHead>
                    <TableHead>Insurance</TableHead>
                    <TableHead>Status</TableHead>
                    <TableHead>Due Date</TableHead>
                    <TableHead>Actions</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {invoices.length === 0 ? (
                    <TableRow><TableCell colSpan={7} className="text-center text-muted-foreground py-8">No invoices found.</TableCell></TableRow>
                  ) : invoices.map(inv => (
                    <TableRow key={inv.invoice_id}>
                      <TableCell className="font-mono text-xs">{inv.invoice_id}</TableCell>
                      <TableCell className="font-mono text-xs">{inv.patient_id}</TableCell>
                      <TableCell className="text-right font-medium">{fmt(inv.total_amount)}</TableCell>
                      <TableCell className="text-xs">{inv.insurance_provider || "Self-pay"}</TableCell>
                      <TableCell><Badge variant="outline" className={`${statusColor(inv.status)} text-xs`}>{inv.status.toUpperCase()}</Badge></TableCell>
                      <TableCell className="text-xs text-muted-foreground">{inv.due_date}</TableCell>
                      <TableCell>
                        <Button variant="ghost" size="sm" className="h-7 px-2 text-xs" onClick={() => window.open(`${API}/api/billing/forms/statement/${inv.patient_id}/pdf`, "_blank")}>
                          <Download className="h-3 w-3 mr-1" /> Statement
                        </Button>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </CardContent>
          </Card>
        </TabsContent>

        {/* ── Prior Auth Tab ──────────────────────────────────── */}
        <TabsContent value="prior_auth">
          <Card className="border-border/50">
            <CardHeader className="pb-3"><CardTitle className="text-lg">Prior Authorizations</CardTitle></CardHeader>
            <CardContent>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>PA ID</TableHead>
                    <TableHead>Patient</TableHead>
                    <TableHead>CPT</TableHead>
                    <TableHead>ICD-10</TableHead>
                    <TableHead>Status</TableHead>
                    <TableHead>Auth #</TableHead>
                    <TableHead>Expiry</TableHead>
                    <TableHead>Requested</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {pas.length === 0 ? (
                    <TableRow><TableCell colSpan={8} className="text-center text-muted-foreground py-8">No prior authorizations found.</TableCell></TableRow>
                  ) : pas.map(pa => (
                    <TableRow key={pa.auth_id}>
                      <TableCell className="font-mono text-xs">{pa.auth_id}</TableCell>
                      <TableCell className="font-mono text-xs">{pa.patient_id}</TableCell>
                      <TableCell className="font-mono text-xs font-medium">{pa.cpt_code}</TableCell>
                      <TableCell className="font-mono text-xs">{pa.icd10_code}</TableCell>
                      <TableCell><Badge variant="outline" className={`${statusColor(pa.status)} text-xs`}>{pa.status}</Badge></TableCell>
                      <TableCell className="text-xs">{pa.auth_number || "—"}</TableCell>
                      <TableCell className="text-xs text-muted-foreground">{pa.auth_expiry || "—"}</TableCell>
                      <TableCell className="text-xs text-muted-foreground">{pa.requested_at?.slice(0, 10)}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </CardContent>
          </Card>
        </TabsContent>

        {/* ── Denials Tab ─────────────────────────────────────── */}
        <TabsContent value="denials">
          <Card className="border-border/50">
            <CardHeader className="pb-3"><CardTitle className="text-lg">Claim Denials</CardTitle></CardHeader>
            <CardContent>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Denial ID</TableHead>
                    <TableHead>Claim</TableHead>
                    <TableHead>Code</TableHead>
                    <TableHead>Reason</TableHead>
                    <TableHead>Corrective Action</TableHead>
                    <TableHead>Action Taken</TableHead>
                    <TableHead>Resolved</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {denials.length === 0 ? (
                    <TableRow><TableCell colSpan={7} className="text-center text-muted-foreground py-8">No denials found. Great job!</TableCell></TableRow>
                  ) : denials.map(d => (
                    <TableRow key={d.denial_id}>
                      <TableCell className="font-mono text-xs">{d.denial_id}</TableCell>
                      <TableCell className="font-mono text-xs">{d.claim_id}</TableCell>
                      <TableCell><Badge variant="outline" className="bg-red-500/10 text-red-400 border-red-500/30 text-xs">{d.denial_code}</Badge></TableCell>
                      <TableCell className="text-xs max-w-[200px] truncate">{d.denial_reason}</TableCell>
                      <TableCell className="text-xs max-w-[200px] truncate text-muted-foreground">{d.corrective_action || "—"}</TableCell>
                      <TableCell><Badge variant="outline" className={`text-xs ${d.action_taken ? statusColor("approved") : statusColor("pending")}`}>{d.action_taken || "OPEN"}</Badge></TableCell>
                      <TableCell className="text-xs text-muted-foreground">{d.resolved_at?.slice(0, 10) || "—"}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </CardContent>
          </Card>
        </TabsContent>

        {/* ── Reports Tab ─────────────────────────────────────── */}
        <TabsContent value="reports">
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <Card className="border-border/50">
              <CardHeader className="pb-3"><CardTitle className="text-lg">Revenue Summary</CardTitle></CardHeader>
              <CardContent className="space-y-3">
                <div className="flex justify-between py-2 border-b border-border/30">
                  <span className="text-sm text-muted-foreground">Total Invoiced</span>
                  <span className="font-semibold">{fmt(totalRevenue)}</span>
                </div>
                <div className="flex justify-between py-2 border-b border-border/30">
                  <span className="text-sm text-muted-foreground">Outstanding AR</span>
                  <span className="font-semibold text-yellow-400">{fmt(outstanding)}</span>
                </div>
                <div className="flex justify-between py-2 border-b border-border/30">
                  <span className="text-sm text-muted-foreground">Total Claims</span>
                  <span className="font-semibold">{claims.length}</span>
                </div>
                <div className="flex justify-between py-2 border-b border-border/30">
                  <span className="text-sm text-muted-foreground">Collected</span>
                  <span className="font-semibold text-emerald-400">{fmt(claims.reduce((s, c) => s + Number(c.total_paid || 0), 0))}</span>
                </div>
                <div className="flex justify-between py-2">
                  <span className="text-sm text-muted-foreground">Denial Rate</span>
                  <span className={`font-semibold ${denialRate > 15 ? "text-red-400" : "text-emerald-400"}`}>{denialRate}%</span>
                </div>
              </CardContent>
            </Card>

            <Card className="border-border/50">
              <CardHeader className="pb-3"><CardTitle className="text-lg">Form Downloads</CardTitle></CardHeader>
              <CardContent className="space-y-3">
                <p className="text-sm text-muted-foreground mb-3">
                  Generate billing forms by clicking download buttons on claim/invoice rows, or use the AI chat:
                </p>
                <div className="space-y-2">
                  <div className="flex items-center gap-3 p-3 rounded-lg bg-muted/30 border border-border/30">
                    <FileText className="h-5 w-5 text-blue-400" />
                    <div>
                      <p className="text-sm font-medium">CMS-1500</p>
                      <p className="text-xs text-muted-foreground">Professional claim form — available per claim</p>
                    </div>
                  </div>
                  <div className="flex items-center gap-3 p-3 rounded-lg bg-muted/30 border border-border/30">
                    <FileText className="h-5 w-5 text-purple-400" />
                    <div>
                      <p className="text-sm font-medium">UB-04</p>
                      <p className="text-xs text-muted-foreground">Institutional claim form — available per claim</p>
                    </div>
                  </div>
                  <div className="flex items-center gap-3 p-3 rounded-lg bg-muted/30 border border-border/30">
                    <DollarSign className="h-5 w-5 text-emerald-400" />
                    <div>
                      <p className="text-sm font-medium">Patient Statement</p>
                      <p className="text-xs text-muted-foreground">Itemized billing statement — available per patient</p>
                    </div>
                  </div>
                  <div className="flex items-center gap-3 p-3 rounded-lg bg-muted/30 border border-border/30">
                    <ShieldCheck className="h-5 w-5 text-yellow-400" />
                    <div>
                      <p className="text-sm font-medium">EOB / Remittance Advice</p>
                      <p className="text-xs text-muted-foreground">Explanation of Benefits — available per claim</p>
                    </div>
                  </div>
                </div>
              </CardContent>
            </Card>
          </div>
        </TabsContent>
      </Tabs>
    </div>
  );
}
