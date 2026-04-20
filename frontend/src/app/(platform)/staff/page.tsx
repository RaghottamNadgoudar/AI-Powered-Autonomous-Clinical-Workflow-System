"use client";
import { PageHeader } from "@/components/shared/page-header";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { mockStaff } from "@/services/mock-data.service";
import { ROLE_LABELS, DEPARTMENT_LABELS } from "@/lib/constants";
import { cn } from "@/lib/utils";
import { Search, UserCog, Users, Clock, Phone } from "lucide-react";
import { useState } from "react";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";

export default function StaffPage() {
  const [search, setSearch] = useState("");
  const filtered = mockStaff.filter((s) => s.name.toLowerCase().includes(search.toLowerCase()));

  return (
    <div className="space-y-6">
      <PageHeader title="Staff Management" description="Staff directory, scheduling, and credentials" />
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
        {[
          { label: "Total Staff", value: mockStaff.length, icon: Users, color: "text-primary" },
          { label: "On Duty", value: mockStaff.filter((s) => s.status === "on-duty").length, icon: UserCog, color: "text-emerald-400" },
          { label: "On Call", value: mockStaff.filter((s) => s.status === "on-call").length, icon: Phone, color: "text-yellow-400" },
          { label: "Off Duty", value: mockStaff.filter((s) => s.status === "off-duty").length, icon: Clock, color: "text-muted-foreground" },
        ].map((s) => (
          <Card key={s.label}><CardContent className="p-4 flex items-center gap-3"><s.icon className={`h-8 w-8 ${s.color}`} /><div><p className="text-xs text-muted-foreground">{s.label}</p><p className="text-2xl font-bold">{s.value}</p></div></CardContent></Card>
        ))}
      </div>
      <div className="relative w-full sm:w-80">
        <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" />
        <Input placeholder="Search staff..." className="pl-9" value={search} onChange={(e) => setSearch(e.target.value)} />
      </div>
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
        {filtered.map((s) => (
          <Card key={s.id} className="hover:shadow-md transition-all">
            <CardContent className="p-4">
              <div className="flex items-start gap-3">
                <Avatar className="h-10 w-10"><AvatarFallback className="bg-primary/10 text-primary text-xs">{s.name.split(" ").map(w=>w[0]).join("").slice(0,2)}</AvatarFallback></Avatar>
                <div className="flex-1 min-w-0">
                  <p className="text-sm font-medium truncate">{s.name}</p>
                  <p className="text-xs text-muted-foreground">{ROLE_LABELS[s.role]}</p>
                  {s.specialization && <p className="text-xs text-muted-foreground">{s.specialization}</p>}
                  <div className="flex items-center gap-2 mt-2">
                    <Badge variant="outline" className="text-[10px]">{DEPARTMENT_LABELS[s.department]}</Badge>
                    <Badge variant={s.status === "on-duty" ? "default" : "secondary"} className={cn("text-[10px]",
                      s.status === "on-duty" ? "bg-emerald-500/15 text-emerald-400" :
                      s.status === "on-call" ? "bg-yellow-500/15 text-yellow-400" :
                      ""
                    )}>{s.status}</Badge>
                  </div>
                </div>
              </div>
            </CardContent>
          </Card>
        ))}
      </div>
    </div>
  );
}
