"use client";
import { PageHeader } from "@/components/shared/page-header";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { mockDepartments } from "@/services/mock-data.service";
import { STATUS_COLORS } from "@/lib/constants";
import { cn } from "@/lib/utils";
import { Activity, Users, AlertTriangle } from "lucide-react";
import Link from "next/link";

export default function DepartmentsPage() {
  return (
    <div className="space-y-6">
      <PageHeader title="Departments" description="Hospital department overview and management" />
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
        {mockDepartments.map((dept) => (
          <Link key={dept.id} href={`/departments/${dept.id}`}>
            <Card className="hover:shadow-lg hover:-translate-y-0.5 transition-all cursor-pointer h-full">
              <CardContent className="p-5">
                <div className="flex items-center justify-between mb-4">
                  <h3 className="font-semibold">{dept.name}</h3>
                  <Badge variant="outline" className={cn("text-[10px]", STATUS_COLORS[dept.status])}>{dept.status}</Badge>
                </div>
                <div className="w-full bg-muted rounded-full h-2 mb-3">
                  <div className={cn("h-2 rounded-full transition-all",
                    dept.load > 85 ? "bg-red-500" : dept.load > 70 ? "bg-yellow-500" : "bg-emerald-500"
                  )} style={{width:`${dept.load}%`}} />
                </div>
                <div className="flex items-center justify-between text-xs text-muted-foreground">
                  <span className="flex items-center gap-1"><Activity className="h-3 w-3" />{dept.load}% load</span>
                  <span className="flex items-center gap-1"><Users className="h-3 w-3" />{dept.activeCases} active</span>
                  {dept.alerts > 0 && <span className="flex items-center gap-1 text-yellow-400"><AlertTriangle className="h-3 w-3" />{dept.alerts}</span>}
                </div>
              </CardContent>
            </Card>
          </Link>
        ))}
      </div>
    </div>
  );
}
