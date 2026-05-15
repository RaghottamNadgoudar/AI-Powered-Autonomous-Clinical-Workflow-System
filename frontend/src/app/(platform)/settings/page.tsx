"use client";
import { PageHeader } from "@/components/shared/page-header";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Settings, Brain, Layers, Shield, Server, KeyRound } from "lucide-react";
import { Button } from "@/components/ui/button";
import { ChangePasswordModal } from "@/components/shared/change-password-modal";

export default function SettingsPage() {
  return (
    <div className="space-y-6">
      <PageHeader title="Settings" description="System configuration and administration" />
      <Tabs defaultValue="general" className="space-y-4">
        <TabsList>
          <TabsTrigger value="general" className="gap-1"><Settings className="h-3.5 w-3.5" />General</TabsTrigger>
          <TabsTrigger value="ai" className="gap-1"><Brain className="h-3.5 w-3.5" />AI Config</TabsTrigger>
          <TabsTrigger value="modules" className="gap-1"><Layers className="h-3.5 w-3.5" />Modules</TabsTrigger>
          <TabsTrigger value="security" className="gap-1"><Shield className="h-3.5 w-3.5" />Security</TabsTrigger>
        </TabsList>
        <TabsContent value="general">
          <Card><CardHeader><CardTitle className="text-base">System Information</CardTitle></CardHeader>
            <CardContent className="space-y-3">
              {[
                ["System Name", "Agentic Clinical OS"],
                ["Version", "0.1.0 (POC)"],
                ["Environment", "Development"],
                ["Backend URL", "http://localhost:8000"],
              ].map(([k,v]) => (
                <div key={k} className="flex items-center justify-between py-2 border-b border-border/50 last:border-0">
                  <span className="text-sm text-muted-foreground">{k}</span>
                  <span className="text-sm font-medium">{v}</span>
                </div>
              ))}
            </CardContent>
          </Card>
        </TabsContent>
        <TabsContent value="ai">
          <Card><CardHeader><CardTitle className="text-base flex items-center gap-2"><Brain className="h-4 w-4 text-primary" />AI Model Configuration</CardTitle></CardHeader>
            <CardContent className="space-y-4">
              <div className="rounded-xl border p-4">
                <div className="flex items-center justify-between mb-2"><span className="font-medium">Routing Model</span><Badge variant="outline" className="bg-emerald-500/15 text-emerald-400 text-[10px]">Active</Badge></div>
                <p className="text-sm text-muted-foreground">Gemini Flash-Lite 2.0 — Intent classification, simple Q&A</p>
                <p className="text-xs text-muted-foreground mt-1">Cost: 1x baseline · Max tokens: 200</p>
              </div>
              <div className="rounded-xl border p-4">
                <div className="flex items-center justify-between mb-2"><span className="font-medium">Reasoning Model</span><Badge variant="outline" className="bg-emerald-500/15 text-emerald-400 text-[10px]">Active</Badge></div>
                <p className="text-sm text-muted-foreground">DeepSeek-R1 — Complex clinical reasoning, task decomposition</p>
                <p className="text-xs text-muted-foreground mt-1">Cost: 50-100x baseline · Max tokens: 4096</p>
              </div>
            </CardContent>
          </Card>
        </TabsContent>
        <TabsContent value="modules">
          <Card><CardHeader><CardTitle className="text-base">Active Modules</CardTitle></CardHeader>
            <CardContent>
              <div className="space-y-3">
                {[
                  { name: "Core Platform", status: "active" },
                  { name: "Clinical Operations (ICU)", status: "active" },
                  { name: "Patient Management", status: "mock" },
                  { name: "Pharmacy & Supply Chain", status: "mock" },
                  { name: "Radiology & Diagnostics", status: "mock" },
                  { name: "HR & Staff Management", status: "mock" },
                  { name: "Finance & Admin", status: "mock" },
                  { name: "Compliance & Reporting", status: "mock" },
                ].map((m) => (
                  <div key={m.name} className="flex items-center justify-between py-2 border-b border-border/50 last:border-0">
                    <span className="text-sm">{m.name}</span>
                    <Badge variant={m.status === "active" ? "default" : "secondary"} className="text-[10px]">{m.status === "active" ? "Live" : "Mock Data"}</Badge>
                  </div>
                ))}
              </div>
            </CardContent>
          </Card>
        </TabsContent>
        <TabsContent value="security">
          <div className="space-y-4">
            <Card>
              <CardHeader>
                <CardTitle className="text-base flex items-center gap-2">
                  <KeyRound className="h-4 w-4 text-primary" />
                  Change Password
                </CardTitle>
                <CardDescription>
                  Update your login password. Your new password will be securely
                  hashed using bcrypt and stored in the database.
                </CardDescription>
              </CardHeader>
              <CardContent>
                <ChangePasswordModal
                  trigger={
                    <Button id="settings-change-password-btn" className="gap-2">
                      <KeyRound className="h-4 w-4" />
                      Change Password
                    </Button>
                  }
                />
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle className="text-base flex items-center gap-2">
                  <Shield className="h-4 w-4 text-primary" />
                  Zero-Trust Security
                </CardTitle>
                <CardDescription>
                  Every request is validated against your JWT — no server-side session state.
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-2">
                {[
                  ["Authentication", "JWT (HS256) · 60 min expiry"],
                  ["Password Hashing", "bcrypt · auto-salted"],
                  ["RBAC", "Role + Department enforced on every endpoint"],
                  ["Audit Logging", "All auth events persisted to Supabase"],
                ].map(([k, v]) => (
                  <div key={k} className="flex items-center justify-between py-2 border-b border-border/50 last:border-0">
                    <span className="text-sm text-muted-foreground">{k}</span>
                    <span className="text-sm font-medium">{v}</span>
                  </div>
                ))}
              </CardContent>
            </Card>
          </div>
        </TabsContent>
      </Tabs>
    </div>
  );
}
