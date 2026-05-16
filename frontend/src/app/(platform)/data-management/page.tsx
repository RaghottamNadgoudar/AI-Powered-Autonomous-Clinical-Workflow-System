"use client";

import { useState, useCallback, useRef, useEffect } from "react";
import { useAuthStore } from "@/store/auth-store";
import { configService } from "@/services/config.service";
import { PageHeader } from "@/components/shared/page-header";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { cn } from "@/lib/utils";
import {
  Building2, Upload, CheckCircle2, XCircle, Loader2,
  Plus, RefreshCw, FileSpreadsheet, ChevronRight,
  Database, Trash2, FolderOpen, AlertTriangle, LayoutGrid,
  CloudUpload, FilePlus2,
} from "lucide-react";

// ── Types ─────────────────────────────────────────────────────────────────────
interface Dept { slug: string; display_name: string; agent_type: string }
interface UploadResult {
  status: string; department: string; table_name: string;
  row_count: number; columns: string[]; errors: string[]; message: string;
}

type Tab = "departments" | "import";

// ── Helpers ───────────────────────────────────────────────────────────────────
function toSlug(s: string) {
  return s.toLowerCase().trim().replace(/\s+/g, "_").replace(/[^a-z0-9_]/g, "");
}

// ── Sub-components ────────────────────────────────────────────────────────────
function TabBtn({ active, onClick, icon: Icon, label }: {
  active: boolean; onClick: () => void; icon: React.ElementType; label: string;
}) {
  return (
    <button
      onClick={onClick}
      className={cn(
        "flex items-center gap-2 px-5 py-2.5 rounded-lg text-sm font-medium transition-all",
        active
          ? "bg-primary text-primary-foreground shadow-md"
          : "text-muted-foreground hover:bg-accent hover:text-foreground"
      )}
    >
      <Icon className="h-4 w-4" />
      {label}
    </button>
  );
}

// ── Main Page ─────────────────────────────────────────────────────────────────
export default function DataManagementPage() {
  const token = useAuthStore((s) => s.token) ?? "";
  const [tab, setTab] = useState<Tab>("departments");

  // ── Departments state ─────────────────────────────────────────────────────
  const [depts, setDepts] = useState<Dept[]>([]);
  const [deptsLoading, setDeptsLoading] = useState(true);
  const [deptsError, setDeptsError] = useState<string | null>(null);

  const [newName, setNewName] = useState("");
  const [creating, setCreating] = useState(false);
  const [createMsg, setCreateMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [deletingSlug, setDeletingSlug] = useState<string | null>(null);

  // ── CSV Import state ───────────────────────────────────────────────────────
  const [selectedDept, setSelectedDept] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [uploading, setUploading] = useState(false);
  const [uploadProgress, setUploadProgress] = useState(0);
  const [uploadResult, setUploadResult] = useState<UploadResult | null>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const dropRef = useRef<HTMLDivElement>(null);

  // ── Load departments ───────────────────────────────────────────────────────
  const loadDepts = useCallback(async () => {
    setDeptsLoading(true);
    setDeptsError(null);
    try {
      const list = await configService.listDepartments(token);
      setDepts(list);
    } catch (e: any) {
      setDeptsError(e?.response?.data?.detail || e?.message || "Failed to load departments");
    } finally {
      setDeptsLoading(false);
    }
  }, [token]);

  useEffect(() => { loadDepts(); }, [loadDepts]);

  // ── Create department ──────────────────────────────────────────────────────
  const handleCreate = async () => {
    if (!newName.trim()) return;
    setCreating(true);
    setCreateMsg(null);
    try {
      const res = await configService.createDepartment(newName.trim(), token);
      const already = (res as any).status === "ok";
      setCreateMsg({
        ok: true,
        text: already
          ? `"${newName.trim()}" already exists.`
          : `Department "${newName.trim()}" created successfully.`,
      });
      setNewName("");
      await loadDepts();
    } catch (e: any) {
      setCreateMsg({ ok: false, text: e?.response?.data?.detail || e?.message || "Failed to create department" });
    } finally {
      setCreating(false);
    }
  };

  // ── Delete department ──────────────────────────────────────────────────────
  const handleDelete = async (slug: string) => {
    if (!window.confirm(`Delete department "${slug}"? This cannot be undone.`)) return;
    setDeletingSlug(slug);
    try {
      await configService.deleteDepartment(slug, token);
      await loadDepts();
    } catch (e: any) {
      alert(e?.response?.data?.detail || "Delete failed");
    } finally {
      setDeletingSlug(null);
    }
  };

  // ── CSV Upload ─────────────────────────────────────────────────────────────
  const handleFileSelect = (f: File | null) => {
    if (!f) return;
    if (!f.name.toLowerCase().endsWith(".csv")) {
      setUploadError("Only .csv files are accepted.");
      return;
    }
    setFile(f);
    setUploadResult(null);
    setUploadError(null);
  };

  const handleUpload = async () => {
    if (!file || !selectedDept) return;
    setUploading(true);
    setUploadProgress(0);
    setUploadResult(null);
    setUploadError(null);
    try {
      const result = await configService.uploadCsv(selectedDept, file, token, setUploadProgress);
      setUploadResult(result);
      setFile(null);
      if (fileInputRef.current) fileInputRef.current.value = "";
    } catch (e: any) {
      setUploadError(e?.response?.data?.detail || e?.message || "Upload failed");
    } finally {
      setUploading(false);
    }
  };

  // Drag-and-drop
  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    const f = e.dataTransfer.files?.[0];
    if (f) handleFileSelect(f);
  };

  // ── Render ─────────────────────────────────────────────────────────────────
  return (
    <div className="space-y-6 max-w-5xl mx-auto">
      {/* Header */}
      <div className="flex items-center justify-between">
        <PageHeader
          title="Data Management"
          description="Create departments and import CSV data — available anytime as Board"
        />
        <Badge variant="outline" className="gap-1.5 border-primary/30 bg-primary/5 text-primary text-xs px-3 py-1">
          <Building2 className="h-3 w-3" />
          Board Access
        </Badge>
      </div>

      {/* Tabs */}
      <div className="flex items-center gap-2 p-1 bg-muted/50 rounded-xl border border-border/50 w-fit">
        <TabBtn active={tab === "departments"} onClick={() => setTab("departments")} icon={Building2} label="Departments" />
        <TabBtn active={tab === "import"}      onClick={() => setTab("import")}      icon={Upload}    label="Import CSV Data" />
      </div>

      {/* ── TAB: Departments ── */}
      {tab === "departments" && (
        <div className="grid grid-cols-1 lg:grid-cols-5 gap-6">

          {/* Create new dept */}
          <Card className="lg:col-span-2 border-border/60">
            <CardHeader className="pb-3">
              <CardTitle className="text-base flex items-center gap-2">
                <FilePlus2 className="h-4 w-4 text-primary" />
                Create Department
              </CardTitle>
              <CardDescription className="text-xs">
                Add a new department to the hospital system
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="space-y-1.5">
                <Label htmlFor="dept-name" className="text-xs font-medium">Department Name</Label>
                <Input
                  id="dept-name"
                  placeholder="e.g. Cardiology, Oncology…"
                  value={newName}
                  onChange={(e) => { setNewName(e.target.value); setCreateMsg(null); }}
                  onKeyDown={(e) => e.key === "Enter" && handleCreate()}
                  disabled={creating}
                  className="h-9"
                />
                {newName.trim() && (
                  <p className="text-[10px] text-muted-foreground">
                    Slug: <span className="font-mono text-primary">{toSlug(newName)}</span>
                  </p>
                )}
              </div>

              <Button
                className="w-full gap-2"
                onClick={handleCreate}
                disabled={!newName.trim() || creating}
              >
                {creating
                  ? <><Loader2 className="h-4 w-4 animate-spin" /> Creating…</>
                  : <><Plus className="h-4 w-4" /> Create Department</>
                }
              </Button>

              {createMsg && (
                <div className={cn(
                  "flex items-start gap-2 rounded-lg p-3 text-xs",
                  createMsg.ok
                    ? "bg-emerald-500/10 text-emerald-600 border border-emerald-500/20"
                    : "bg-red-500/10 text-red-500 border border-red-500/20"
                )}>
                  {createMsg.ok
                    ? <CheckCircle2 className="h-3.5 w-3.5 shrink-0 mt-0.5" />
                    : <XCircle     className="h-3.5 w-3.5 shrink-0 mt-0.5" />}
                  {createMsg.text}
                </div>
              )}
            </CardContent>
          </Card>

          {/* Dept list */}
          <Card className="lg:col-span-3 border-border/60">
            <CardHeader className="pb-3">
              <div className="flex items-center justify-between">
                <CardTitle className="text-base flex items-center gap-2">
                  <LayoutGrid className="h-4 w-4 text-primary" />
                  Registered Departments
                  <Badge variant="outline" className="text-[10px] h-4 ml-1">{depts.length}</Badge>
                </CardTitle>
                <Button variant="ghost" size="sm" className="h-7 gap-1.5 text-xs" onClick={loadDepts} disabled={deptsLoading}>
                  {deptsLoading ? <Loader2 className="h-3 w-3 animate-spin" /> : <RefreshCw className="h-3 w-3" />}
                  Refresh
                </Button>
              </div>
            </CardHeader>
            <CardContent>
              {deptsError ? (
                <div className="flex items-center gap-2 text-xs text-red-500 py-4">
                  <AlertTriangle className="h-4 w-4" /> {deptsError}
                </div>
              ) : deptsLoading ? (
                <div className="flex items-center gap-2 py-8 text-muted-foreground text-sm">
                  <Loader2 className="h-4 w-4 animate-spin" /> Loading…
                </div>
              ) : depts.length === 0 ? (
                <div className="text-center py-10 text-muted-foreground">
                  <FolderOpen className="h-10 w-10 mx-auto mb-2 opacity-20" />
                  <p className="text-sm">No departments yet. Create one to get started.</p>
                </div>
              ) : (
                <div className="space-y-1.5 max-h-[340px] overflow-y-auto pr-1">
                  {depts.map((d) => (
                    <div key={d.slug}
                         className="flex items-center justify-between rounded-lg border border-border/50 bg-muted/30 px-3 py-2.5 hover:bg-accent/40 transition-colors group">
                      <div className="flex items-center gap-2.5 min-w-0">
                        <div className="h-7 w-7 rounded-md bg-primary/10 flex items-center justify-center shrink-0">
                          <Database className="h-3.5 w-3.5 text-primary" />
                        </div>
                        <div className="min-w-0">
                          <p className="text-sm font-medium truncate">{d.display_name}</p>
                          <p className="text-[10px] text-muted-foreground font-mono">{d.slug}</p>
                        </div>
                      </div>
                      <div className="flex items-center gap-2 shrink-0">
                        <Badge variant="outline" className="text-[10px] h-4 capitalize hidden sm:flex">
                          {d.agent_type}
                        </Badge>
                        <Button
                          variant="ghost" size="icon"
                          className="h-6 w-6 text-muted-foreground hover:text-red-500 opacity-0 group-hover:opacity-100 transition-opacity"
                          onClick={() => handleDelete(d.slug)}
                          disabled={deletingSlug === d.slug}
                          title="Delete department"
                        >
                          {deletingSlug === d.slug
                            ? <Loader2 className="h-3 w-3 animate-spin" />
                            : <Trash2 className="h-3 w-3" />}
                        </Button>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>
        </div>
      )}

      {/* ── TAB: Import CSV ── */}
      {tab === "import" && (
        <div className="grid grid-cols-1 lg:grid-cols-5 gap-6">

          {/* Upload form */}
          <Card className="lg:col-span-3 border-border/60">
            <CardHeader className="pb-3">
              <CardTitle className="text-base flex items-center gap-2">
                <CloudUpload className="h-4 w-4 text-primary" />
                Upload CSV File
              </CardTitle>
              <CardDescription className="text-xs">
                Import data for any department — overwrites existing table data
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-5">

              {/* Department selector */}
              <div className="space-y-1.5">
                <Label className="text-xs font-medium">Target Department</Label>
                {deptsLoading ? (
                  <div className="flex items-center gap-2 text-xs text-muted-foreground py-2">
                    <Loader2 className="h-3 w-3 animate-spin" /> Loading departments…
                  </div>
                ) : depts.length === 0 ? (
                  <p className="text-xs text-amber-600 flex items-center gap-1.5">
                    <AlertTriangle className="h-3.5 w-3.5" />
                    No departments found. Create one first.
                  </p>
                ) : (
                  <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
                    {depts.map((d) => (
                      <button
                        key={d.slug}
                        onClick={() => { setSelectedDept(d.slug); setUploadResult(null); setUploadError(null); }}
                        className={cn(
                          "flex items-center gap-2 rounded-lg border px-3 py-2 text-left text-xs font-medium transition-all",
                          selectedDept === d.slug
                            ? "border-primary bg-primary/10 text-primary"
                            : "border-border/60 bg-muted/20 text-foreground hover:bg-accent"
                        )}
                      >
                        <Database className="h-3 w-3 shrink-0" />
                        <span className="truncate">{d.display_name}</span>
                        {selectedDept === d.slug && <ChevronRight className="h-3 w-3 ml-auto shrink-0" />}
                      </button>
                    ))}
                  </div>
                )}
              </div>

              {/* Drop zone */}
              <div
                ref={dropRef}
                onDragOver={(e) => e.preventDefault()}
                onDrop={handleDrop}
                onClick={() => fileInputRef.current?.click()}
                className={cn(
                  "relative border-2 border-dashed rounded-xl p-8 text-center cursor-pointer transition-all",
                  file
                    ? "border-primary/50 bg-primary/5"
                    : "border-border/50 bg-muted/20 hover:bg-accent/30 hover:border-primary/30"
                )}
              >
                <input
                  ref={fileInputRef}
                  type="file"
                  accept=".csv"
                  className="hidden"
                  onChange={(e) => handleFileSelect(e.target.files?.[0] ?? null)}
                />
                {file ? (
                  <div className="space-y-2">
                    <FileSpreadsheet className="h-10 w-10 text-primary mx-auto" />
                    <p className="font-medium text-sm text-primary">{file.name}</p>
                    <p className="text-[11px] text-muted-foreground">
                      {(file.size / 1024).toFixed(1)} KB · Click to change
                    </p>
                  </div>
                ) : (
                  <div className="space-y-2">
                    <Upload className="h-10 w-10 text-muted-foreground/40 mx-auto" />
                    <p className="text-sm font-medium text-muted-foreground">
                      Drop a CSV file here
                    </p>
                    <p className="text-[11px] text-muted-foreground/60">or click to browse</p>
                  </div>
                )}
              </div>

              {/* Progress bar */}
              {uploading && (
                <div className="space-y-1.5">
                  <div className="flex justify-between text-[11px] text-muted-foreground">
                    <span>Uploading…</span>
                    <span>{uploadProgress}%</span>
                  </div>
                  <div className="w-full bg-muted rounded-full h-1.5 overflow-hidden">
                    <div
                      className="h-1.5 bg-primary rounded-full transition-all duration-300"
                      style={{ width: `${uploadProgress}%` }}
                    />
                  </div>
                </div>
              )}

              {/* Upload button */}
              <Button
                className="w-full gap-2"
                onClick={handleUpload}
                disabled={!file || !selectedDept || uploading}
              >
                {uploading
                  ? <><Loader2 className="h-4 w-4 animate-spin" /> Importing…</>
                  : <><CloudUpload className="h-4 w-4" /> Import CSV</>
                }
              </Button>

              {/* Error */}
              {uploadError && (
                <div className="flex items-start gap-2 rounded-lg bg-red-500/10 border border-red-500/20 p-3 text-xs text-red-500">
                  <XCircle className="h-3.5 w-3.5 shrink-0 mt-0.5" />
                  {uploadError}
                </div>
              )}
            </CardContent>
          </Card>

          {/* Result / instructions panel */}
          <div className="lg:col-span-2 space-y-4">
            {uploadResult ? (
              <Card className="border-emerald-500/30 bg-emerald-500/5">
                <CardHeader className="pb-2">
                  <CardTitle className="text-sm flex items-center gap-2 text-emerald-600">
                    <CheckCircle2 className="h-4 w-4" />
                    Import Successful
                  </CardTitle>
                </CardHeader>
                <CardContent className="space-y-3">
                  <div className="grid grid-cols-2 gap-2">
                    {[
                      { label: "Department", val: uploadResult.department },
                      { label: "Table",      val: uploadResult.table_name },
                      { label: "Rows",       val: uploadResult.row_count.toLocaleString() },
                      { label: "Columns",    val: uploadResult.columns.length },
                    ].map(({ label, val }) => (
                      <div key={label} className="rounded-lg bg-background/60 border border-emerald-500/20 px-3 py-2">
                        <p className="text-[10px] text-muted-foreground">{label}</p>
                        <p className="text-sm font-semibold truncate">{val}</p>
                      </div>
                    ))}
                  </div>
                  {uploadResult.columns.length > 0 && (
                    <div>
                      <p className="text-[10px] text-muted-foreground mb-1.5 font-medium uppercase tracking-wider">Columns</p>
                      <div className="flex flex-wrap gap-1">
                        {uploadResult.columns.map((c) => (
                          <Badge key={c} variant="outline" className="text-[10px] font-mono">{c}</Badge>
                        ))}
                      </div>
                    </div>
                  )}
                  {uploadResult.errors.length > 0 && (
                    <div className="rounded-lg bg-amber-500/10 border border-amber-500/20 p-3 space-y-1">
                      <p className="text-[10px] font-semibold text-amber-600 flex items-center gap-1">
                        <AlertTriangle className="h-3 w-3" /> Warnings
                      </p>
                      {uploadResult.errors.map((e, i) => (
                        <p key={i} className="text-[10px] text-amber-600">{e}</p>
                      ))}
                    </div>
                  )}
                  <Button variant="outline" size="sm" className="w-full text-xs gap-1.5"
                    onClick={() => { setUploadResult(null); setFile(null); setSelectedDept(""); }}>
                    <Plus className="h-3 w-3" /> Import Another File
                  </Button>
                </CardContent>
              </Card>
            ) : (
              <Card className="border-border/50 bg-muted/20">
                <CardHeader className="pb-2">
                  <CardTitle className="text-sm flex items-center gap-2 text-muted-foreground">
                    <FileSpreadsheet className="h-4 w-4" />
                    CSV Format Guide
                  </CardTitle>
                </CardHeader>
                <CardContent className="space-y-3 text-xs text-muted-foreground">
                  {[
                    { icon: CheckCircle2, text: "First row must be column headers" },
                    { icon: CheckCircle2, text: "UTF-8 encoded, comma-separated" },
                    { icon: CheckCircle2, text: "Each file creates/replaces a table" },
                    { icon: CheckCircle2, text: "Multiple CSVs per department allowed" },
                    { icon: CheckCircle2, text: "Agents will query the new table immediately" },
                  ].map(({ icon: Icon, text }, i) => (
                    <div key={i} className="flex items-center gap-2">
                      <Icon className="h-3.5 w-3.5 text-emerald-500 shrink-0" />
                      {text}
                    </div>
                  ))}
                </CardContent>
              </Card>
            )}

            {/* Quick dept summary */}
            {depts.length > 0 && (
              <Card className="border-border/50">
                <CardHeader className="pb-2">
                  <CardTitle className="text-sm text-muted-foreground">Available Departments</CardTitle>
                </CardHeader>
                <CardContent>
                  <div className="flex flex-wrap gap-1.5">
                    {depts.map((d) => (
                      <Badge
                        key={d.slug}
                        variant="outline"
                        className={cn(
                          "text-[10px] cursor-pointer transition-colors",
                          selectedDept === d.slug && "border-primary bg-primary/10 text-primary"
                        )}
                        onClick={() => { setTab("import"); setSelectedDept(d.slug); }}
                      >
                        {d.display_name}
                      </Badge>
                    ))}
                  </div>
                </CardContent>
              </Card>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
