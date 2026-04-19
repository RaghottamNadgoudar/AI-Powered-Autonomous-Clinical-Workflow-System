"use client";

import { PageHeader } from "@/components/shared/page-header";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Input } from "@/components/ui/input";
import { mockPatients } from "@/services/mock-data.service";
import { cn } from "@/lib/utils";
import { Search, UserPlus, Filter } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

const statusStyles: Record<string, string> = {
  critical: "bg-red-500/15 text-red-400 border-red-500/30",
  admitted: "bg-blue-500/15 text-blue-400 border-blue-500/30",
  stable: "bg-emerald-500/15 text-emerald-400 border-emerald-500/30",
  observation: "bg-yellow-500/15 text-yellow-400 border-yellow-500/30",
  discharged: "bg-gray-500/15 text-gray-400 border-gray-500/30",
};

export default function PatientsPage() {
  const [search, setSearch] = useState("");
  const filtered = mockPatients.filter(
    (p) =>
      p.name.toLowerCase().includes(search.toLowerCase()) ||
      p.mrn.toLowerCase().includes(search.toLowerCase()) ||
      p.diagnosis.toLowerCase().includes(search.toLowerCase())
  );

  return (
    <div className="space-y-6">
      <PageHeader title="Patient Management" description="View and manage all patient records">
        <Button className="gap-2"><UserPlus className="h-4 w-4" />New Admission</Button>
      </PageHeader>

      <Card>
        <CardHeader className="pb-3">
          <div className="flex flex-col sm:flex-row items-start sm:items-center gap-3">
            <CardTitle className="text-base">All Patients</CardTitle>
            <div className="flex items-center gap-2 ml-auto w-full sm:w-auto">
              <div className="relative flex-1 sm:w-64">
                <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" />
                <Input placeholder="Search patients..." className="pl-9" value={search} onChange={(e) => setSearch(e.target.value)} />
              </div>
              <Button variant="outline" size="icon"><Filter className="h-4 w-4" /></Button>
            </div>
          </div>
        </CardHeader>
        <CardContent className="p-0">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Patient</TableHead>
                <TableHead>MRN</TableHead>
                <TableHead>Status</TableHead>
                <TableHead className="hidden md:table-cell">Department</TableHead>
                <TableHead className="hidden lg:table-cell">Diagnosis</TableHead>
                <TableHead className="hidden md:table-cell">Doctor</TableHead>
                <TableHead>Room</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {filtered.map((p) => (
                <TableRow key={p.id} className="cursor-pointer hover:bg-accent/40">
                  <TableCell>
                    <Link href={`/patients/${p.id}`} className="font-medium hover:text-primary transition-colors">
                      {p.name}
                    </Link>
                    <p className="text-[11px] text-muted-foreground">{p.age}y / {p.gender}</p>
                  </TableCell>
                  <TableCell className="font-mono text-xs">{p.mrn}</TableCell>
                  <TableCell>
                    <Badge variant="outline" className={cn("text-[10px]", statusStyles[p.status])}>{p.status}</Badge>
                  </TableCell>
                  <TableCell className="hidden md:table-cell text-sm">{p.department.toUpperCase()}</TableCell>
                  <TableCell className="hidden lg:table-cell text-sm max-w-[200px] truncate">{p.diagnosis}</TableCell>
                  <TableCell className="hidden md:table-cell text-sm">{p.attendingDoctor}</TableCell>
                  <TableCell className="text-sm">{p.room}/{p.bed}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>
    </div>
  );
}
