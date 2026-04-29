"use client";
import { PageHeader } from "@/components/shared/page-header";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { mockBedUtilizationTrend, mockAdmissionsTrend, mockDepartments } from "@/services/mock-data.service";
import { BarChart, Bar, LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, Legend, PieChart, Pie, Cell } from "recharts";
import { Activity, TrendingUp, PieChart as PieIcon } from "lucide-react";

const deptLoad = mockDepartments.map((d) => ({ name: d.name.replace("Intensive Care Unit","ICU"), load: d.load }));
const COLORS = ["hsl(var(--chart-1))", "hsl(var(--chart-2))", "hsl(var(--chart-3))", "hsl(var(--chart-4))", "hsl(var(--chart-5))", "#8884d8", "#82ca9d", "#ffc658"];

export default function AnalyticsPage() {
  return (
    <div className="space-y-6">
      <PageHeader title="Analytics" description="Hospital-wide KPIs, trends, and performance metrics" />
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <Card><CardHeader className="pb-2"><CardTitle className="text-base flex items-center gap-2"><TrendingUp className="h-4 w-4 text-primary" />Bed Utilization (7-day)</CardTitle></CardHeader>
          <CardContent><ResponsiveContainer width="100%" height={280}><LineChart data={mockBedUtilizationTrend}><CartesianGrid strokeDasharray="3 3" stroke="hsl(var(--border))" /><XAxis dataKey="date" tick={{fontSize:12}} stroke="hsl(var(--muted-foreground))" /><YAxis tick={{fontSize:12}} stroke="hsl(var(--muted-foreground))" domain={[0,100]} /><Tooltip contentStyle={{background:"hsl(var(--card))",border:"1px solid hsl(var(--border))",borderRadius:"8px",fontSize:"12px"}} /><Legend iconType="circle" wrapperStyle={{fontSize:"12px"}} /><Line type="monotone" dataKey="icu" stroke="hsl(var(--chart-1))" strokeWidth={2} dot={false} name="ICU" /><Line type="monotone" dataKey="er" stroke="hsl(var(--chart-2))" strokeWidth={2} dot={false} name="ER" /><Line type="monotone" dataKey="surgery" stroke="hsl(var(--chart-3))" strokeWidth={2} dot={false} name="Surgery" /></LineChart></ResponsiveContainer></CardContent>
        </Card>
        <Card><CardHeader className="pb-2"><CardTitle className="text-base flex items-center gap-2"><Activity className="h-4 w-4 text-chart-2" />Admissions vs Discharges</CardTitle></CardHeader>
          <CardContent><ResponsiveContainer width="100%" height={280}><BarChart data={mockAdmissionsTrend}><CartesianGrid strokeDasharray="3 3" stroke="hsl(var(--border))" /><XAxis dataKey="date" tick={{fontSize:12}} stroke="hsl(var(--muted-foreground))" /><YAxis tick={{fontSize:12}} stroke="hsl(var(--muted-foreground))" /><Tooltip contentStyle={{background:"hsl(var(--card))",border:"1px solid hsl(var(--border))",borderRadius:"8px",fontSize:"12px"}} /><Legend iconType="circle" wrapperStyle={{fontSize:"12px"}} /><Bar dataKey="admissions" fill="hsl(var(--chart-1))" radius={[4,4,0,0]} name="Admissions" /><Bar dataKey="discharges" fill="hsl(var(--chart-2))" radius={[4,4,0,0]} name="Discharges" /></BarChart></ResponsiveContainer></CardContent>
        </Card>
        <Card className="lg:col-span-2"><CardHeader className="pb-2"><CardTitle className="text-base flex items-center gap-2"><PieIcon className="h-4 w-4 text-chart-4" />Department Load Distribution</CardTitle></CardHeader>
          <CardContent className="flex items-center justify-center"><ResponsiveContainer width="100%" height={300}><BarChart data={deptLoad} layout="vertical"><CartesianGrid strokeDasharray="3 3" stroke="hsl(var(--border))" /><XAxis type="number" domain={[0,100]} tick={{fontSize:11}} stroke="hsl(var(--muted-foreground))" /><YAxis dataKey="name" type="category" width={100} tick={{fontSize:11}} stroke="hsl(var(--muted-foreground))" /><Tooltip contentStyle={{background:"hsl(var(--card))",border:"1px solid hsl(var(--border))",borderRadius:"8px",fontSize:"12px"}} /><Bar dataKey="load" radius={[0,4,4,0]}>{deptLoad.map((_,i)=>(<Cell key={i} fill={COLORS[i%COLORS.length]} />))}</Bar></BarChart></ResponsiveContainer></CardContent>
        </Card>
      </div>
    </div>
  );
}
