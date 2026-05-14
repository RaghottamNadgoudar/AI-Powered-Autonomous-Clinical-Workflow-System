"use client";

import { PageHeader } from "@/components/shared/page-header";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { cn } from "@/lib/utils";
import { useParams } from "next/navigation";
import { useState, useEffect } from "react";
import apiClient from "@/lib/api-client";
import {
  HeartPulse, Calendar, Pill, FileText, Clock, User, Activity,
  Stethoscope, BedDouble, Phone, Droplets, RefreshCw, ArrowLeft,
  ClipboardList, Download, AlertCircle
} from "lucide-react";
import Link from "next/link";

const typeColors: Record<string, string> = {
  admission: "bg-blue-500",
  encounter: "bg-emerald-500",
  prescription: "bg-violet-500",
};

const typeIcons: Record<string, typeof Activity> = {
  admission: BedDouble,
  encounter: Stethoscope,
  prescription: Pill,
};

const statusBadge: Record<string, string> = {
  active: "bg-emerald-500/15 text-emerald-400 border-emerald-500/30",
  discharged: "bg-gray-500/15 text-gray-400 border-gray-500/30",
  completed: "bg-blue-500/15 text-blue-400 border-blue-500/30",
  cancelled: "bg-red-500/15 text-red-400 border-red-500/30",
};

export default function PatientDetailPage() {
  const { id } = useParams();
  const [patient, setPatient] = useState<any>(null);
  const [history, setHistory] = useState<any>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (!id) return;
    setLoading(true);
    Promise.all([
      apiClient.get(`/patients/${id}`).catch(() => ({ data: {} })),
      apiClient.get(`/patients/${id}/history`).catch(() => ({ data: {} })),
    ]).then(([pRes, hRes]) => {
      setPatient(pRes.data.patient || pRes.data || {});
      setHistory(hRes.data || {});
    }).finally(() => setLoading(false));
  }, [id]);

  if (loading) {
    return (
      <div className="flex items-center justify-center h-[60vh]">
        <RefreshCw className="h-6 w-6 animate-spin text-muted-foreground" />
      </div>
    );
  }

  if (!patient || !patient.patient_id) {
    return (
      <div className="flex flex-col items-center justify-center h-[60vh] gap-4">
        <AlertCircle className="h-12 w-12 text-muted-foreground/30" />
        <p className="text-muted-foreground">Patient not found</p>
        <Link href="/patients"><Button variant="outline" size="sm" className="gap-2"><ArrowLeft className="h-4 w-4" />Back to Patients</Button></Link>
      </div>
    );
  }

  const calculateAge = (dob: string | undefined) => {
    if (!dob) return "—";
    const diff = Date.now() - new Date(dob).getTime();
    return Math.floor(diff / 31557600000);
  };

  const summary = history?.summary || {};
  const timeline = history?.timeline || [];
  const encounters = history?.encounters || [];
  const prescriptions = history?.prescriptions || [];
  const admissions = history?.admissions || [];

  const formatDate = (d: string | undefined) => {
    if (!d) return "—";
    return new Date(d).toLocaleDateString("en-IN", { year: "numeric", month: "short", day: "numeric" });
  };

  const formatTime = (d: string | undefined) => {
    if (!d) return "";
    return new Date(d).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" });
  };

  return (
    <div className="space-y-6">
      <div className="flex items-center gap-3">
        <Link href="/patients">
          <Button variant="ghost" size="icon" className="h-8 w-8">
            <ArrowLeft className="h-4 w-4" />
          </Button>
        </Link>
        <PageHeader
          title={patient.full_name || patient.patient_id}
          description={`ID: ${patient.patient_id} · ${(patient.department || "general").toUpperCase()}`}
        />
      </div>

      {/* Quick Info Cards */}
      <div className="grid grid-cols-2 md:grid-cols-4 lg:grid-cols-6 gap-3">
        <Card>
          <CardContent className="p-4 flex items-center gap-3">
            <div className="h-10 w-10 rounded-lg bg-primary/10 flex items-center justify-center shrink-0">
              <User className="h-5 w-5 text-primary" />
            </div>
            <div className="min-w-0">
              <p className="text-[10px] text-muted-foreground">Age / Gender</p>
              <p className="text-sm font-semibold truncate">{calculateAge(patient.date_of_birth)}y / {patient.gender || "—"}</p>
            </div>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4 flex items-center gap-3">
            <div className="h-10 w-10 rounded-lg bg-red-500/10 flex items-center justify-center shrink-0">
              <Droplets className="h-5 w-5 text-red-400" />
            </div>
            <div className="min-w-0">
              <p className="text-[10px] text-muted-foreground">Blood Group</p>
              <p className="text-sm font-semibold">{patient.blood_group || "—"}</p>
            </div>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4 flex items-center gap-3">
            <div className="h-10 w-10 rounded-lg bg-chart-2/10 flex items-center justify-center shrink-0">
              <HeartPulse className="h-5 w-5 text-chart-2" />
            </div>
            <div className="min-w-0">
              <p className="text-[10px] text-muted-foreground">Status</p>
              <Badge className="mt-0.5 text-[10px]" variant="outline">
                {patient.admission_status || patient.status || "—"}
              </Badge>
            </div>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4 flex items-center gap-3">
            <div className="h-10 w-10 rounded-lg bg-chart-3/10 flex items-center justify-center shrink-0">
              <Phone className="h-5 w-5 text-chart-3" />
            </div>
            <div className="min-w-0">
              <p className="text-[10px] text-muted-foreground">Contact</p>
              <p className="text-sm font-semibold truncate">{patient.contact_number || "—"}</p>
            </div>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4 flex items-center gap-3">
            <div className="h-10 w-10 rounded-lg bg-blue-500/10 flex items-center justify-center shrink-0">
              <ClipboardList className="h-5 w-5 text-blue-400" />
            </div>
            <div className="min-w-0">
              <p className="text-[10px] text-muted-foreground">Encounters</p>
              <p className="text-sm font-semibold">{summary.total_encounters || 0}</p>
            </div>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4 flex items-center gap-3">
            <div className="h-10 w-10 rounded-lg bg-violet-500/10 flex items-center justify-center shrink-0">
              <Pill className="h-5 w-5 text-violet-400" />
            </div>
            <div className="min-w-0">
              <p className="text-[10px] text-muted-foreground">Prescriptions</p>
              <p className="text-sm font-semibold">{summary.total_prescriptions || 0}</p>
            </div>
          </CardContent>
        </Card>
      </div>

      {/* Main Content Tabs */}
      <Tabs defaultValue="timeline" className="space-y-4">
        <TabsList>
          <TabsTrigger value="timeline" className="gap-1.5"><Clock className="h-3.5 w-3.5" />Timeline</TabsTrigger>
          <TabsTrigger value="overview" className="gap-1.5"><FileText className="h-3.5 w-3.5" />Overview</TabsTrigger>
          <TabsTrigger value="encounters" className="gap-1.5"><Stethoscope className="h-3.5 w-3.5" />Encounters ({encounters.length})</TabsTrigger>
          <TabsTrigger value="prescriptions" className="gap-1.5"><Pill className="h-3.5 w-3.5" />Prescriptions ({prescriptions.length})</TabsTrigger>
          <TabsTrigger value="admissions" className="gap-1.5"><BedDouble className="h-3.5 w-3.5" />Admissions ({admissions.length})</TabsTrigger>
        </TabsList>

        {/* Timeline Tab */}
        <TabsContent value="timeline">
          <Card>
            <CardHeader><CardTitle className="text-base">Complete Patient Timeline</CardTitle></CardHeader>
            <CardContent>
              {timeline.length === 0 ? (
                <p className="text-sm text-muted-foreground text-center py-8">No history recorded yet for this patient.</p>
              ) : (
                <div className="space-y-0">
                  {timeline.map((item: any, i: number) => {
                    const Icon = typeIcons[item.type] || Activity;
                    return (
                      <div key={i} className="flex gap-4 group">
                        <div className="flex flex-col items-center">
                          <div className={cn("h-8 w-8 rounded-full flex items-center justify-center shrink-0",
                            typeColors[item.type] + "/15"
                          )}>
                            <Icon className={cn("h-4 w-4", typeColors[item.type]?.replace("bg-", "text-"))} />
                          </div>
                          {i < timeline.length - 1 && <div className="w-px flex-1 bg-border min-h-[24px]" />}
                        </div>
                        <div className="pb-6 min-w-0 flex-1">
                          <div className="flex items-center gap-2 flex-wrap">
                            <p className="text-sm font-medium">{item.title}</p>
                            {item.status && (
                              <Badge variant="outline" className={cn("text-[9px] h-4", statusBadge[item.status] || "")}>
                                {item.status}
                              </Badge>
                            )}
                          </div>
                          {item.subtitle && <p className="text-sm text-muted-foreground mt-0.5">{item.subtitle}</p>}
                          <p className="text-[11px] text-muted-foreground mt-1">{formatDate(item.date)} {formatTime(item.date)}</p>
                          {item.details?.provider && (
                            <p className="text-[11px] text-muted-foreground">Provider: {item.details.provider}</p>
                          )}
                          {item.details?.doctor && (
                            <p className="text-[11px] text-muted-foreground">Doctor: {item.details.doctor}</p>
                          )}
                          {item.details?.bed && (
                            <p className="text-[11px] text-muted-foreground">Bed: {item.details.bed}</p>
                          )}
                          {item.details?.prescription_id && (
                            <a href={`http://localhost:8000/api/prescriptions/${item.details.prescription_id}/pdf`}
                               target="_blank" rel="noopener noreferrer"
                               className="inline-flex items-center gap-1 text-[11px] text-blue-400 hover:text-blue-300 mt-1 transition-colors">
                              <Download className="h-3 w-3" />Download PDF
                            </a>
                          )}
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </CardContent>
          </Card>
        </TabsContent>

        {/* Overview Tab */}
        <TabsContent value="overview">
          <Card>
            <CardHeader><CardTitle className="text-base">Clinical Summary</CardTitle></CardHeader>
            <CardContent className="space-y-4">
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <div className="space-y-3">
                  <div><p className="text-[10px] text-muted-foreground uppercase tracking-wider">Full Name</p><p className="text-sm font-medium mt-1">{patient.full_name || "—"}</p></div>
                  <div><p className="text-[10px] text-muted-foreground uppercase tracking-wider">Date of Birth</p><p className="text-sm font-medium mt-1">{formatDate(patient.date_of_birth)}</p></div>
                  <div><p className="text-[10px] text-muted-foreground uppercase tracking-wider">Gender</p><p className="text-sm font-medium mt-1">{patient.gender || "—"}</p></div>
                  <div><p className="text-[10px] text-muted-foreground uppercase tracking-wider">Blood Group</p><p className="text-sm font-medium mt-1">{patient.blood_group || "—"}</p></div>
                  <div><p className="text-[10px] text-muted-foreground uppercase tracking-wider">Contact</p><p className="text-sm font-medium mt-1">{patient.contact_number || "—"}</p></div>
                  <div><p className="text-[10px] text-muted-foreground uppercase tracking-wider">Emergency Contact</p><p className="text-sm font-medium mt-1">{patient.emergency_contact || "—"}</p></div>
                </div>
                <div className="space-y-3">
                  <div><p className="text-[10px] text-muted-foreground uppercase tracking-wider">Attending Doctor</p><p className="text-sm font-medium mt-1">{patient.attending_doctor || "—"}</p></div>
                  <div><p className="text-[10px] text-muted-foreground uppercase tracking-wider">Department</p><p className="text-sm font-medium mt-1">{(patient.department || "—").toUpperCase()}</p></div>
                  <div><p className="text-[10px] text-muted-foreground uppercase tracking-wider">Bed / Room</p><p className="text-sm font-medium mt-1">{patient.bed_id || "—"}</p></div>
                  <div><p className="text-[10px] text-muted-foreground uppercase tracking-wider">Admission Date</p><p className="text-sm font-medium mt-1">{formatDate(patient.admission_date)}</p></div>
                  <div><p className="text-[10px] text-muted-foreground uppercase tracking-wider">Chief Complaint</p><p className="text-sm font-medium mt-1">{patient.chief_complaint || "—"}</p></div>
                  <div><p className="text-[10px] text-muted-foreground uppercase tracking-wider">Acuity Score</p><p className="text-sm font-medium mt-1">{patient.acuity_score ?? "—"}</p></div>
                </div>
              </div>
              {patient.medical_notes && (
                <div className="mt-4 p-3 bg-muted/40 rounded-lg border border-border/50">
                  <p className="text-[10px] text-muted-foreground uppercase tracking-wider mb-1">Medical Notes</p>
                  <p className="text-sm whitespace-pre-wrap">{patient.medical_notes}</p>
                </div>
              )}
            </CardContent>
          </Card>
        </TabsContent>

        {/* Encounters Tab */}
        <TabsContent value="encounters">
          <div className="space-y-3">
            {encounters.length === 0 ? (
              <Card><CardContent className="py-12 text-center text-sm text-muted-foreground">No encounters recorded.</CardContent></Card>
            ) : encounters.map((enc: any, i: number) => (
              <Card key={i} className="hover:border-primary/30 transition-colors">
                <CardContent className="p-4">
                  <div className="flex items-start justify-between gap-4">
                    <div className="space-y-1 min-w-0 flex-1">
                      <div className="flex items-center gap-2">
                        <Stethoscope className="h-4 w-4 text-emerald-400 shrink-0" />
                        <p className="text-sm font-medium truncate">
                          {(enc.encounter_type || "Visit").charAt(0).toUpperCase() + (enc.encounter_type || "Visit").slice(1)}
                          {enc.facility_department && ` — ${enc.facility_department.toUpperCase()}`}
                        </p>
                        <Badge variant="outline" className={cn("text-[9px] h-4 shrink-0", statusBadge[enc.status] || "")}>
                          {enc.status || "—"}
                        </Badge>
                      </div>
                      {enc.chief_complaint && <p className="text-sm text-muted-foreground">{enc.chief_complaint}</p>}
                      {enc.provider_name && <p className="text-[11px] text-muted-foreground">Provider: {enc.provider_name}</p>}
                      {enc.notes && <p className="text-[11px] text-muted-foreground mt-1 line-clamp-2">{enc.notes}</p>}
                    </div>
                    <div className="text-right shrink-0">
                      <p className="text-[11px] text-muted-foreground">{formatDate(enc.encounter_date)}</p>
                      <p className="text-[10px] text-muted-foreground">{formatTime(enc.encounter_date)}</p>
                    </div>
                  </div>
                </CardContent>
              </Card>
            ))}
          </div>
        </TabsContent>

        {/* Prescriptions Tab */}
        <TabsContent value="prescriptions">
          <div className="space-y-3">
            {prescriptions.length === 0 ? (
              <Card><CardContent className="py-12 text-center text-sm text-muted-foreground">No prescriptions found.</CardContent></Card>
            ) : prescriptions.map((rx: any, i: number) => (
              <Card key={i} className="hover:border-violet-500/30 transition-colors">
                <CardContent className="p-4">
                  <div className="flex items-start justify-between gap-4">
                    <div className="space-y-1.5 min-w-0 flex-1">
                      <div className="flex items-center gap-2">
                        <Pill className="h-4 w-4 text-violet-400 shrink-0" />
                        <p className="text-sm font-medium">{rx.prescription_id}</p>
                        <Badge variant="outline" className={cn("text-[9px] h-4", statusBadge[rx.status] || "")}>
                          {rx.status || "active"}
                        </Badge>
                      </div>
                      <div className="flex flex-wrap gap-1.5">
                        {(rx.medicines || []).map((m: any, j: number) => (
                          <Badge key={j} variant="outline" className="text-[10px] bg-violet-500/5 border-violet-500/20">
                            {m.name} {m.dosage && `· ${m.dosage}`}
                          </Badge>
                        ))}
                      </div>
                      {rx.notes && <p className="text-[11px] text-muted-foreground">{rx.notes}</p>}
                    </div>
                    <div className="text-right shrink-0 space-y-1">
                      <p className="text-[11px] text-muted-foreground">{formatDate(rx.created_at)}</p>
                      <a href={`http://localhost:8000/api/prescriptions/${rx.prescription_id}/pdf`}
                         target="_blank" rel="noopener noreferrer"
                         className="inline-flex items-center gap-1 text-[10px] text-blue-400 hover:text-blue-300 transition-colors">
                        <Download className="h-3 w-3" />PDF
                      </a>
                    </div>
                  </div>
                </CardContent>
              </Card>
            ))}
          </div>
        </TabsContent>

        {/* Admissions Tab */}
        <TabsContent value="admissions">
          <div className="space-y-3">
            {admissions.length === 0 ? (
              <Card><CardContent className="py-12 text-center text-sm text-muted-foreground">No admission records found.</CardContent></Card>
            ) : admissions.map((adm: any, i: number) => (
              <Card key={i} className="hover:border-blue-500/30 transition-colors">
                <CardContent className="p-4">
                  <div className="flex items-start justify-between gap-4">
                    <div className="space-y-1 min-w-0 flex-1">
                      <div className="flex items-center gap-2">
                        <BedDouble className="h-4 w-4 text-blue-400 shrink-0" />
                        <p className="text-sm font-medium">{(adm.department || "Unknown").toUpperCase()}</p>
                        <Badge variant="outline" className={cn("text-[9px] h-4", statusBadge[adm.admission_status] || "")}>
                          {adm.admission_status || "—"}
                        </Badge>
                      </div>
                      {adm.chief_complaint && <p className="text-sm text-muted-foreground">{adm.chief_complaint}</p>}
                      <div className="flex gap-4 text-[11px] text-muted-foreground">
                        {adm.bed_id && <span>Bed: {adm.bed_id}</span>}
                        {adm.attending_doctor && <span>Doctor: {adm.attending_doctor}</span>}
                        {adm.attending_nurse && <span>Nurse: {adm.attending_nurse}</span>}
                        {adm.acuity_score && <span>Acuity: {adm.acuity_score}</span>}
                      </div>
                    </div>
                    <div className="text-right shrink-0">
                      <p className="text-[11px] text-muted-foreground">{formatDate(adm.admission_datetime)}</p>
                      {adm.discharge_datetime && (
                        <p className="text-[10px] text-muted-foreground">Discharged: {formatDate(adm.discharge_datetime)}</p>
                      )}
                    </div>
                  </div>
                </CardContent>
              </Card>
            ))}
          </div>
        </TabsContent>
      </Tabs>
    </div>
  );
}
