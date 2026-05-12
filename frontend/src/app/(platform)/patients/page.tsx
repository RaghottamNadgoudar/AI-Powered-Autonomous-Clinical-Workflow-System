"use client";

import { PageHeader } from "@/components/shared/page-header";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Input } from "@/components/ui/input";
import { cn } from "@/lib/utils";
import { Search, UserPlus, Filter, Users, Activity, HeartPulse, LogOut, RefreshCw, ChevronDown, X } from "lucide-react";
import Link from "next/link";
import { useState, useEffect, useCallback } from "react";
import apiClient from "@/lib/api-client";

const statusStyles: Record<string, string> = {
  active: "bg-emerald-500/15 text-emerald-400 border-emerald-500/30",
  admitted: "bg-blue-500/15 text-blue-400 border-blue-500/30",
  critical: "bg-red-500/15 text-red-400 border-red-500/30",
  discharged: "bg-gray-500/15 text-gray-400 border-gray-500/30",
  observation: "bg-yellow-500/15 text-yellow-400 border-yellow-500/30",
  stable: "bg-emerald-500/15 text-emerald-400 border-emerald-500/30",
  none: "bg-gray-500/15 text-gray-400 border-gray-500/30",
};

interface PatientRow {
  patient_id: string;
  full_name?: string;
  date_of_birth?: string;
  gender?: string;
  blood_group?: string;
  contact_number?: string;
  status?: string;
  department?: string;
  bed_id?: string;
  room?: string;
  admission_status?: string;
  admission_date?: string;
  attending_doctor?: string;
  chief_complaint?: string;
  acuity_score?: number;
  encounter_count?: number;
  prescription_count?: number;
  created_at?: string;
}

interface Stats {
  total: number;
  active: number;
  discharged: number;
  admitted: number;
  departments: string[];
  doctors: { id: string; name: string; department: string }[];
}

export default function PatientsPage() {
  const [patients, setPatients] = useState<PatientRow[]>([]);
  const [stats, setStats] = useState<Stats>({ total: 0, active: 0, discharged: 0, admitted: 0, departments: [], doctors: [] });
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [deptFilter, setDeptFilter] = useState("");
  const [doctorFilter, setDoctorFilter] = useState("");
  const [showFilters, setShowFilters] = useState(false);

  const fetchPatients = useCallback(async () => {
    setLoading(true);
    try {
      const params: Record<string, string> = {};
      if (statusFilter) params.status = statusFilter;
      if (deptFilter) params.department = deptFilter;
      if (doctorFilter) params.doctor_id = doctorFilter;
      if (search) params.search = search;
      const { data } = await apiClient.get("/patients", { params });
      setPatients(data.patients || []);
      setStats(data.stats || { total: 0, active: 0, discharged: 0, admitted: 0, departments: [], doctors: [] });
    } catch {
      // On error, keep existing data
    } finally {
      setLoading(false);
    }
  }, [search, statusFilter, deptFilter, doctorFilter]);

  useEffect(() => {
    fetchPatients();
  }, [fetchPatients]);

  // Debounced search
  const [searchInput, setSearchInput] = useState("");
  useEffect(() => {
    const t = setTimeout(() => setSearch(searchInput), 400);
    return () => clearTimeout(t);
  }, [searchInput]);

  const hasFilters = statusFilter || deptFilter || doctorFilter || search;

  const clearFilters = () => {
    setStatusFilter("");
    setDeptFilter("");
    setDoctorFilter("");
    setSearchInput("");
    setSearch("");
  };

  const calculateAge = (dob: string | undefined) => {
    if (!dob) return "—";
    const diff = Date.now() - new Date(dob).getTime();
    return Math.floor(diff / 31557600000) + "y";
  };

  return (
    <div className="space-y-6">
      <PageHeader title="Patient Management" description="View and manage all patient records from your database">
        <Button variant="outline" size="sm" className="gap-2" onClick={fetchPatients}>
          <RefreshCw className={cn("h-3.5 w-3.5", loading && "animate-spin")} />Refresh
        </Button>
      </PageHeader>

      {/* Stats Row */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
        <Card>
          <CardContent className="p-4 flex items-center gap-3">
            <div className="h-10 w-10 rounded-lg bg-primary/10 flex items-center justify-center">
              <Users className="h-5 w-5 text-primary" />
            </div>
            <div>
              <p className="text-2xl font-bold">{stats.total}</p>
              <p className="text-[11px] text-muted-foreground">Total Patients</p>
            </div>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4 flex items-center gap-3">
            <div className="h-10 w-10 rounded-lg bg-emerald-500/10 flex items-center justify-center">
              <Activity className="h-5 w-5 text-emerald-500" />
            </div>
            <div>
              <p className="text-2xl font-bold">{stats.active}</p>
              <p className="text-[11px] text-muted-foreground">Active</p>
            </div>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4 flex items-center gap-3">
            <div className="h-10 w-10 rounded-lg bg-blue-500/10 flex items-center justify-center">
              <HeartPulse className="h-5 w-5 text-blue-500" />
            </div>
            <div>
              <p className="text-2xl font-bold">{stats.admitted}</p>
              <p className="text-[11px] text-muted-foreground">Admitted</p>
            </div>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4 flex items-center gap-3">
            <div className="h-10 w-10 rounded-lg bg-gray-500/10 flex items-center justify-center">
              <LogOut className="h-5 w-5 text-gray-400" />
            </div>
            <div>
              <p className="text-2xl font-bold">{stats.discharged}</p>
              <p className="text-[11px] text-muted-foreground">Discharged</p>
            </div>
          </CardContent>
        </Card>
      </div>

      {/* Patients Table */}
      <Card>
        <CardHeader className="pb-3">
          <div className="flex flex-col gap-3">
            <div className="flex flex-col sm:flex-row items-start sm:items-center gap-3">
              <CardTitle className="text-base">
                All Patients
                {hasFilters && (
                  <Badge variant="outline" className="ml-2 text-[10px]">{patients.length} results</Badge>
                )}
              </CardTitle>
              <div className="flex items-center gap-2 ml-auto w-full sm:w-auto">
                <div className="relative flex-1 sm:w-72">
                  <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" />
                  <Input
                    placeholder="Search by name, ID, complaint..."
                    className="pl-9"
                    value={searchInput}
                    onChange={(e) => setSearchInput(e.target.value)}
                  />
                </div>
                <Button
                  variant={showFilters ? "default" : "outline"}
                  size="icon"
                  onClick={() => setShowFilters(!showFilters)}
                >
                  <Filter className="h-4 w-4" />
                </Button>
                {hasFilters && (
                  <Button variant="ghost" size="sm" className="text-xs gap-1" onClick={clearFilters}>
                    <X className="h-3 w-3" />Clear
                  </Button>
                )}
              </div>
            </div>

            {/* Filter Row */}
            {showFilters && (
              <div className="flex flex-wrap gap-3 p-3 bg-muted/40 rounded-lg border border-border/50">
                <div className="space-y-1">
                  <label className="text-[10px] text-muted-foreground font-medium uppercase tracking-wider">Status</label>
                  <select
                    value={statusFilter}
                    onChange={(e) => setStatusFilter(e.target.value)}
                    className="h-9 px-3 rounded-md border border-border bg-background text-sm min-w-[140px]"
                  >
                    <option value="">All Statuses</option>
                    <option value="active">Active</option>
                    <option value="discharged">Discharged</option>
                    <option value="deceased">Deceased</option>
                  </select>
                </div>
                <div className="space-y-1">
                  <label className="text-[10px] text-muted-foreground font-medium uppercase tracking-wider">Department</label>
                  <select
                    value={deptFilter}
                    onChange={(e) => setDeptFilter(e.target.value)}
                    className="h-9 px-3 rounded-md border border-border bg-background text-sm min-w-[140px]"
                  >
                    <option value="">All Departments</option>
                    {stats.departments.map((d) => (
                      <option key={d} value={d}>{d.toUpperCase()}</option>
                    ))}
                  </select>
                </div>
                <div className="space-y-1">
                  <label className="text-[10px] text-muted-foreground font-medium uppercase tracking-wider">Doctor</label>
                  <select
                    value={doctorFilter}
                    onChange={(e) => setDoctorFilter(e.target.value)}
                    className="h-9 px-3 rounded-md border border-border bg-background text-sm min-w-[180px]"
                  >
                    <option value="">All Doctors</option>
                    {stats.doctors.map((d) => (
                      <option key={d.id} value={d.id}>{d.name}</option>
                    ))}
                  </select>
                </div>
              </div>
            )}
          </div>
        </CardHeader>
        <CardContent className="p-0">
          {loading ? (
            <div className="flex items-center justify-center py-16">
              <RefreshCw className="h-5 w-5 animate-spin text-muted-foreground mr-2" />
              <span className="text-sm text-muted-foreground">Loading patients from database...</span>
            </div>
          ) : patients.length === 0 ? (
            <div className="flex flex-col items-center justify-center py-16 text-center gap-2">
              <Users className="h-10 w-10 text-muted-foreground/30" />
              <p className="text-sm text-muted-foreground">No patients found</p>
              {hasFilters && (
                <Button variant="link" size="sm" onClick={clearFilters}>Clear filters</Button>
              )}
            </div>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Patient</TableHead>
                  <TableHead>ID</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead className="hidden md:table-cell">Department</TableHead>
                  <TableHead className="hidden lg:table-cell">Chief Complaint</TableHead>
                  <TableHead className="hidden md:table-cell">Doctor</TableHead>
                  <TableHead className="hidden lg:table-cell">Room</TableHead>
                  <TableHead className="text-center hidden sm:table-cell">Visits</TableHead>
                  <TableHead className="text-center hidden sm:table-cell">Rx</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {patients.map((p) => (
                  <TableRow key={p.patient_id} className="cursor-pointer hover:bg-accent/40 transition-colors">
                    <TableCell>
                      <Link href={`/patients/${p.patient_id}`} className="font-medium hover:text-primary transition-colors">
                        {p.full_name || p.patient_id}
                      </Link>
                      <p className="text-[11px] text-muted-foreground">
                        {calculateAge(p.date_of_birth)} / {p.gender || "—"}
                        {p.blood_group ? ` · ${p.blood_group}` : ""}
                      </p>
                    </TableCell>
                    <TableCell className="font-mono text-xs">{p.patient_id}</TableCell>
                    <TableCell>
                      <Badge variant="outline" className={cn("text-[10px]", statusStyles[p.admission_status || p.status || "none"])}>
                        {p.admission_status || p.status || "—"}
                      </Badge>
                    </TableCell>
                    <TableCell className="hidden md:table-cell text-sm">
                      {(p.department || "—").toUpperCase()}
                    </TableCell>
                    <TableCell className="hidden lg:table-cell text-sm max-w-[200px] truncate">
                      {p.chief_complaint || "—"}
                    </TableCell>
                    <TableCell className="hidden md:table-cell text-sm">
                      {p.attending_doctor || "—"}
                    </TableCell>
                    <TableCell className="hidden lg:table-cell text-sm">
                      {p.bed_id || p.room || "—"}
                    </TableCell>
                    <TableCell className="text-center hidden sm:table-cell">
                      {p.encounter_count || 0 > 0 ? (
                        <Badge variant="outline" className="text-[10px]">{p.encounter_count}</Badge>
                      ) : <span className="text-muted-foreground text-xs">0</span>}
                    </TableCell>
                    <TableCell className="text-center hidden sm:table-cell">
                      {p.prescription_count || 0 > 0 ? (
                        <Badge variant="outline" className="text-[10px] bg-violet-500/10 text-violet-400 border-violet-500/30">{p.prescription_count}</Badge>
                      ) : <span className="text-muted-foreground text-xs">0</span>}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
