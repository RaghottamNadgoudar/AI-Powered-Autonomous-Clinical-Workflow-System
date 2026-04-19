"use client";

import { PageHeader } from "@/components/shared/page-header";
import { StatCard } from "@/components/dashboard/stat-card";
import { DepartmentStatusGrid } from "@/components/dashboard/department-status";
import { AlertFeed } from "@/components/dashboard/alert-feed";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { mockKPIStats, mockDepartments, mockAlerts, mockBedUtilizationTrend, mockAdmissionsTrend } from "@/services/mock-data.service";
import { useAuthStore } from "@/store/auth-store";
import { ROLE_LABELS } from "@/lib/constants";
import { BarChart, Bar, LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, Legend } from "recharts";
import { TrendingUp, Activity } from "lucide-react";

export default function DashboardPage() {
  const user = useAuthStore((s) => s.user);

  return (
    <div className="space-y-6">
      <PageHeader
        title={`Welcome back, ${user?.full_name?.split(" ")[0] || "User"}`}
        description={`${user?.role ? ROLE_LABELS[user.role] : ""} · Hospital Command Center`}
      />

      {/* KPI Stat Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
        {mockKPIStats.map((stat, i) => (
          <StatCard key={stat.label} stat={stat} index={i} />
        ))}
      </div>

      {/* Charts row */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        {/* Bed Utilization Chart */}
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-base flex items-center gap-2">
              <TrendingUp className="h-4 w-4 text-primary" />
              Bed Utilization Trend
            </CardTitle>
          </CardHeader>
          <CardContent>
            <ResponsiveContainer width="100%" height={260}>
              <LineChart data={mockBedUtilizationTrend}>
                <CartesianGrid strokeDasharray="3 3" stroke="hsl(var(--border))" />
                <XAxis dataKey="date" tick={{ fontSize: 12 }} stroke="hsl(var(--muted-foreground))" />
                <YAxis tick={{ fontSize: 12 }} stroke="hsl(var(--muted-foreground))" domain={[0, 100]} />
                <Tooltip
                  contentStyle={{
                    background: "hsl(var(--card))",
                    border: "1px solid hsl(var(--border))",
                    borderRadius: "8px",
                    fontSize: "12px",
                  }}
                />
                <Legend iconType="circle" wrapperStyle={{ fontSize: "12px" }} />
                <Line type="monotone" dataKey="icu" stroke="hsl(var(--chart-1))" strokeWidth={2} dot={false} name="ICU" />
                <Line type="monotone" dataKey="er" stroke="hsl(var(--chart-2))" strokeWidth={2} dot={false} name="ER" />
                <Line type="monotone" dataKey="surgery" stroke="hsl(var(--chart-3))" strokeWidth={2} dot={false} name="Surgery" />
                <Line type="monotone" dataKey="general" stroke="hsl(var(--chart-4))" strokeWidth={2} dot={false} name="General" />
              </LineChart>
            </ResponsiveContainer>
          </CardContent>
        </Card>

        {/* Admissions / Discharges Chart */}
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-base flex items-center gap-2">
              <Activity className="h-4 w-4 text-chart-2" />
              Admissions vs Discharges
            </CardTitle>
          </CardHeader>
          <CardContent>
            <ResponsiveContainer width="100%" height={260}>
              <BarChart data={mockAdmissionsTrend}>
                <CartesianGrid strokeDasharray="3 3" stroke="hsl(var(--border))" />
                <XAxis dataKey="date" tick={{ fontSize: 12 }} stroke="hsl(var(--muted-foreground))" />
                <YAxis tick={{ fontSize: 12 }} stroke="hsl(var(--muted-foreground))" />
                <Tooltip
                  contentStyle={{
                    background: "hsl(var(--card))",
                    border: "1px solid hsl(var(--border))",
                    borderRadius: "8px",
                    fontSize: "12px",
                  }}
                />
                <Legend iconType="circle" wrapperStyle={{ fontSize: "12px" }} />
                <Bar dataKey="admissions" fill="hsl(var(--chart-1))" radius={[4, 4, 0, 0]} name="Admissions" />
                <Bar dataKey="discharges" fill="hsl(var(--chart-2))" radius={[4, 4, 0, 0]} name="Discharges" />
              </BarChart>
            </ResponsiveContainer>
          </CardContent>
        </Card>
      </div>

      {/* Department Status + Alert Feed */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <DepartmentStatusGrid departments={mockDepartments} />
        <AlertFeed alerts={mockAlerts} />
      </div>
    </div>
  );
}
