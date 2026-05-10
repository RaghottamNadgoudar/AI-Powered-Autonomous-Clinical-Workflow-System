"use client";

import { useState, useRef } from "react";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Separator } from "@/components/ui/separator";
import {
  FileText, Upload, CheckCircle2, Trash2, Eye, Star,
  PlusCircle, Info, Layers, AlertTriangle,
} from "lucide-react";

interface PrescriptionTemplate {
  id: string;
  name: string;
  description: string;
  uploadedAt: string;
  pages: number;
  isActive: boolean;
  includes: string[];
  fileName: string;
  size: string;
}

const MOCK_TEMPLATES: PrescriptionTemplate[] = [
  {
    id: "tpl-001",
    name: "AIIMS Standard Prescription",
    description: "Official hospital letterhead with digital signature block, QR code for verification, and patient demographic header.",
    uploadedAt: "2026-05-01",
    pages: 2,
    isActive: true,
    includes: ["Static hospital header", "Patient demographics", "Prescription table", "Doctor signature", "QR verification code"],
    fileName: "aiims_prescription_v2.pdf",
    size: "1.2 MB",
  },
  {
    id: "tpl-002",
    name: "Discharge Summary Template",
    description: "Multi-page template for discharge summaries including lab reports, medication list, and follow-up instructions.",
    uploadedAt: "2026-04-15",
    pages: 4,
    isActive: false,
    includes: ["Static hospital header", "Diagnosis summary", "Lab test results", "Discharge medications", "Follow-up schedule"],
    fileName: "discharge_summary_v1.pdf",
    size: "2.8 MB",
  },
];

export default function PrescriptionsPage() {
  const [templates, setTemplates] = useState<PrescriptionTemplate[]>(MOCK_TEMPLATES);
  const [uploading, setUploading] = useState(false);
  const [uploadSuccess, setUploadSuccess] = useState(false);
  const [newName, setNewName] = useState("");
  const [newDesc, setNewDesc] = useState("");
  const [newIncludes, setNewIncludes] = useState("Static header, Patient demographics, Prescription");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (file) setSelectedFile(file);
  };

  const handleUpload = async () => {
    if (!selectedFile || !newName) return;
    setUploading(true);
    // Simulate upload
    await new Promise((r) => setTimeout(r, 1500));
    const newTemplate: PrescriptionTemplate = {
      id: `tpl-${Date.now()}`,
      name: newName,
      description: newDesc || "Custom prescription template",
      uploadedAt: new Date().toISOString().split("T")[0],
      pages: 1,
      isActive: false,
      includes: newIncludes.split(",").map((s) => s.trim()).filter(Boolean),
      fileName: selectedFile.name,
      size: `${(selectedFile.size / 1024 / 1024).toFixed(1)} MB`,
    };
    setTemplates((prev) => [...prev, newTemplate]);
    setUploading(false);
    setUploadSuccess(true);
    setNewName(""); setNewDesc(""); setSelectedFile(null);
    if (fileRef.current) fileRef.current.value = "";
    setTimeout(() => setUploadSuccess(false), 3000);
  };

  const setActive = (id: string) => {
    setTemplates((prev) => prev.map((t) => ({ ...t, isActive: t.id === id })));
  };

  const deleteTemplate = (id: string) => {
    setTemplates((prev) => prev.filter((t) => t.id !== id));
  };

  return (
    <div className="max-w-5xl mx-auto space-y-8 pb-12">
      {/* Header */}
      <div className="rounded-2xl bg-gradient-to-r from-violet-600 to-purple-700 p-6 text-white shadow-lg">
        <div className="flex items-center gap-4">
          <div className="h-14 w-14 rounded-xl bg-white/20 flex items-center justify-center">
            <FileText className="h-7 w-7 text-white" />
          </div>
          <div>
            <h1 className="text-2xl font-bold">Prescription Templates</h1>
            <p className="text-sm opacity-90 mt-1 max-w-2xl">
              Upload your hospital-branded PDF templates. When a doctor generates a prescription, it automatically formats into the active template — including static pages, prescription, and test report sections.
            </p>
          </div>
        </div>
      </div>

      {/* Info */}
      <div className="flex items-start gap-3 p-4 rounded-xl bg-blue-500/10 border border-blue-500/20">
        <Info className="h-4 w-4 text-blue-500 shrink-0 mt-0.5" />
        <div className="text-sm text-blue-700 dark:text-blue-300 space-y-1">
          <p className="font-medium">How prescription templates work</p>
          <ul className="list-disc list-inside space-y-1 text-xs opacity-80">
            <li>Upload a PDF with your hospital's branding (letterhead, logos, footers).</li>
            <li>The active template is used every time a doctor generates a prescription.</li>
            <li>Templates can be multi-page — e.g. page 1 static hospital info, page 2 prescription, page 3+ test reports.</li>
            <li>Patient data, diagnoses, medications, and doctor signature are auto-filled at generation time.</li>
            <li>Only one template can be active at a time.</li>
          </ul>
        </div>
      </div>

      {/* Existing Templates */}
      <div>
        <h2 className="text-base font-semibold flex items-center gap-2 mb-4">
          <Layers className="h-4 w-4 text-primary" /> Uploaded Templates
        </h2>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {templates.map((tpl) => (
            <Card key={tpl.id} className={tpl.isActive ? "border-primary/60 bg-primary/5" : ""}>
              <CardHeader className="pb-2">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <CardTitle className="text-sm font-semibold flex items-center gap-2">
                      {tpl.name}
                      {tpl.isActive && <Badge className="text-[10px] h-4 bg-primary/20 text-primary border-primary/30">Active</Badge>}
                    </CardTitle>
                    <CardDescription className="text-xs mt-1">{tpl.description}</CardDescription>
                  </div>
                  <FileText className="h-8 w-8 text-muted-foreground/40 shrink-0" />
                </div>
              </CardHeader>
              <CardContent className="space-y-3">
                <div className="flex flex-wrap gap-1">
                  {tpl.includes.map((inc, i) => (
                    <span key={i} className="text-[10px] px-2 py-0.5 rounded-full bg-muted border border-border">{inc}</span>
                  ))}
                </div>
                <div className="text-[11px] text-muted-foreground flex gap-4">
                  <span>{tpl.pages} page{tpl.pages > 1 ? "s" : ""}</span>
                  <span>{tpl.size}</span>
                  <span>Uploaded {tpl.uploadedAt}</span>
                </div>
                <Separator />
                <div className="flex gap-2">
                  <Button
                    size="sm"
                    variant={tpl.isActive ? "secondary" : "default"}
                    className="h-7 text-xs gap-1"
                    onClick={() => setActive(tpl.id)}
                    disabled={tpl.isActive}
                  >
                    <Star className="h-3 w-3" />
                    {tpl.isActive ? "Currently Active" : "Set Active"}
                  </Button>
                  <Button size="sm" variant="outline" className="h-7 text-xs gap-1">
                    <Eye className="h-3 w-3" /> Preview
                  </Button>
                  {!tpl.isActive && (
                    <Button
                      size="sm"
                      variant="ghost"
                      className="h-7 text-xs text-red-500 hover:text-red-600 hover:bg-red-500/10 ml-auto"
                      onClick={() => deleteTemplate(tpl.id)}
                    >
                      <Trash2 className="h-3 w-3" />
                    </Button>
                  )}
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      </div>

      {/* Upload New */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base flex items-center gap-2">
            <PlusCircle className="h-4 w-4 text-primary" /> Upload New Template
          </CardTitle>
          <CardDescription>Upload a PDF. Patient data is dynamically injected at prescription generation time.</CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div className="space-y-1.5">
              <Label className="text-xs">Template Name *</Label>
              <Input
                placeholder="e.g. AIIMS Standard Prescription"
                value={newName}
                onChange={(e) => setNewName(e.target.value)}
                className="h-8 text-sm"
              />
            </div>
            <div className="space-y-1.5">
              <Label className="text-xs">Description</Label>
              <Input
                placeholder="Brief description of what this template contains"
                value={newDesc}
                onChange={(e) => setNewDesc(e.target.value)}
                className="h-8 text-sm"
              />
            </div>
          </div>
          <div className="space-y-1.5">
            <Label className="text-xs">What this template includes (comma-separated)</Label>
            <Input
              placeholder="Static header, Patient demographics, Prescription, Lab reports"
              value={newIncludes}
              onChange={(e) => setNewIncludes(e.target.value)}
              className="h-8 text-sm"
            />
          </div>
          <div className="space-y-1.5">
            <Label className="text-xs">PDF File *</Label>
            <div
              className="border-2 border-dashed border-border rounded-xl p-6 text-center hover:border-primary/50 hover:bg-primary/5 transition-colors cursor-pointer"
              onClick={() => fileRef.current?.click()}
            >
              <Upload className="h-6 w-6 mx-auto text-muted-foreground mb-2" />
              <p className="text-sm text-muted-foreground">
                {selectedFile ? selectedFile.name : "Click to select a PDF file"}
              </p>
              {selectedFile && (
                <p className="text-xs text-muted-foreground mt-1">
                  {(selectedFile.size / 1024 / 1024).toFixed(2)} MB
                </p>
              )}
              <input
                ref={fileRef}
                type="file"
                accept=".pdf"
                className="hidden"
                onChange={handleFileChange}
              />
            </div>
          </div>

          {uploadSuccess && (
            <div className="flex items-center gap-2 p-3 rounded-lg bg-green-500/10 border border-green-500/30 text-green-600 text-sm">
              <CheckCircle2 className="h-4 w-4" />
              Template uploaded successfully! Set it as active to use it for all prescriptions.
            </div>
          )}

          <div className="flex items-start gap-2 p-3 rounded-lg bg-amber-500/10 border border-amber-500/20">
            <AlertTriangle className="h-4 w-4 text-amber-500 shrink-0 mt-0.5" />
            <p className="text-xs text-amber-700 dark:text-amber-400">
              Only PDF files are accepted. Ensure the template has placeholder areas for: patient name, age, diagnosis, medications, doctor name, date, and signature block.
            </p>
          </div>

          <Button
            onClick={handleUpload}
            disabled={!selectedFile || !newName || uploading}
            className="gap-2"
          >
            {uploading ? (
              <><span className="animate-spin">⏳</span> Uploading...</>
            ) : (
              <><Upload className="h-4 w-4" /> Upload Template</>
            )}
          </Button>
        </CardContent>
      </Card>
    </div>
  );
}
