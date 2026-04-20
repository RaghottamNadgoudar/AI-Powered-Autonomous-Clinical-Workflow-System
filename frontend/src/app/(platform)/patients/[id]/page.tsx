"use client";

import { PageHeader } from "@/components/shared/page-header";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { mockPatients } from "@/services/mock-data.service";
import { useParams } from "next/navigation";
import { HeartPulse, Calendar, Pill, FileText, Clock, User } from "lucide-react";

export default function PatientDetailPage() {
  const { id } = useParams();
  const patient = mockPatients.find((p) => p.id === id) || mockPatients[0];

  return (
    <div className="space-y-6">
      <PageHeader title={patient.name} description={`MRN: ${patient.mrn} · ${patient.department.toUpperCase()}`} />

      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <Card>
          <CardContent className="p-5 flex items-center gap-4">
            <div className="h-12 w-12 rounded-full bg-primary/10 flex items-center justify-center">
              <User className="h-6 w-6 text-primary" />
            </div>
            <div>
              <p className="text-sm text-muted-foreground">Age / Gender</p>
              <p className="text-lg font-semibold">{patient.age}y / {patient.gender}</p>
            </div>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-5 flex items-center gap-4">
            <div className="h-12 w-12 rounded-full bg-chart-2/10 flex items-center justify-center">
              <HeartPulse className="h-6 w-6 text-chart-2" />
            </div>
            <div>
              <p className="text-sm text-muted-foreground">Status</p>
              <Badge className="mt-1">{patient.status}</Badge>
            </div>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-5 flex items-center gap-4">
            <div className="h-12 w-12 rounded-full bg-chart-3/10 flex items-center justify-center">
              <Calendar className="h-6 w-6 text-chart-3" />
            </div>
            <div>
              <p className="text-sm text-muted-foreground">Admitted</p>
              <p className="text-lg font-semibold">{patient.admissionDate}</p>
            </div>
          </CardContent>
        </Card>
      </div>

      <Tabs defaultValue="overview" className="space-y-4">
        <TabsList>
          <TabsTrigger value="overview" className="gap-1"><FileText className="h-3.5 w-3.5" />Overview</TabsTrigger>
          <TabsTrigger value="timeline" className="gap-1"><Clock className="h-3.5 w-3.5" />Timeline</TabsTrigger>
          <TabsTrigger value="medications" className="gap-1"><Pill className="h-3.5 w-3.5" />Medications</TabsTrigger>
        </TabsList>

        <TabsContent value="overview">
          <Card>
            <CardHeader><CardTitle className="text-base">Clinical Summary</CardTitle></CardHeader>
            <CardContent className="space-y-4">
              <div className="grid grid-cols-2 gap-4">
                <div><p className="text-xs text-muted-foreground">Diagnosis</p><p className="text-sm font-medium mt-1">{patient.diagnosis}</p></div>
                <div><p className="text-xs text-muted-foreground">Attending Doctor</p><p className="text-sm font-medium mt-1">{patient.attendingDoctor}</p></div>
                <div><p className="text-xs text-muted-foreground">Room / Bed</p><p className="text-sm font-medium mt-1">{patient.room} / {patient.bed}</p></div>
                <div><p className="text-xs text-muted-foreground">Department</p><p className="text-sm font-medium mt-1">{patient.department.toUpperCase()}</p></div>
              </div>
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="timeline">
          <Card>
            <CardContent className="p-6">
              <div className="space-y-6">
                {[
                  { time: "08:00", event: "Vitals recorded — BP 130/85, HR 78, SpO2 97%", type: "vitals" },
                  { time: "09:30", event: "Lab results received — CBC within normal range", type: "lab" },
                  { time: "11:00", event: "Doctor rounds — condition stable, continue current meds", type: "note" },
                  { time: "14:00", event: "Medication administered — Heparin 5000 IU IV", type: "medication" },
                ].map((e, i) => (
                  <div key={i} className="flex gap-4">
                    <div className="flex flex-col items-center">
                      <div className="h-2.5 w-2.5 rounded-full bg-primary" />
                      {i < 3 && <div className="w-px flex-1 bg-border" />}
                    </div>
                    <div className="pb-4">
                      <p className="text-xs text-muted-foreground">{e.time} today</p>
                      <p className="text-sm mt-0.5">{e.event}</p>
                    </div>
                  </div>
                ))}
              </div>
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="medications">
          <Card>
            <CardContent className="p-6">
              <p className="text-sm text-muted-foreground">Current medications and active prescriptions are managed through the Pharmacy module.</p>
            </CardContent>
          </Card>
        </TabsContent>
      </Tabs>
    </div>
  );
}
