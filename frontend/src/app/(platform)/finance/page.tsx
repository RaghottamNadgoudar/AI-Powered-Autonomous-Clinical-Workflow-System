"use client";
import { PageHeader } from "@/components/shared/page-header";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { DollarSign, TrendingUp, FileText, CreditCard } from "lucide-react";

export default function FinancePage() {
  return (
    <div className="space-y-6">
      <PageHeader title="Finance" description="Revenue, billing, and financial analytics" />
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
        {[
          { label: "Monthly Revenue", value: "₹2.4Cr", icon: DollarSign, color: "text-emerald-400" },
          { label: "Outstanding Bills", value: "₹18.5L", icon: CreditCard, color: "text-yellow-400" },
          { label: "Claims Pending", value: 47, icon: FileText, color: "text-blue-400" },
          { label: "Growth", value: "+8.2%", icon: TrendingUp, color: "text-primary" },
        ].map((s) => (
          <Card key={s.label}><CardContent className="p-4 flex items-center gap-3"><s.icon className={`h-8 w-8 ${s.color}`} /><div><p className="text-xs text-muted-foreground">{s.label}</p><p className="text-2xl font-bold">{s.value}</p></div></CardContent></Card>
        ))}
      </div>
      <Card><CardContent className="p-6"><p className="text-sm text-muted-foreground">Detailed billing and insurance claim management will be available when the Finance backend module is deployed.</p></CardContent></Card>
    </div>
  );
}
