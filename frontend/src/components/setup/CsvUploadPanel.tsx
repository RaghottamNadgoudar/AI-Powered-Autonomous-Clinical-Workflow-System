"use client";

import { useState, useCallback } from "react";
import { Upload, FileText, X, Loader2, CheckCircle2, AlertCircle, ChevronDown } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { configService, type CsvUploadResult } from "@/services/config.service";
import type { Department } from "@/services/config.service";
import { useSetupStore } from "@/store/setup-store";

interface PendingFile {
  file: File;
  deptSlug: string;
  status: "idle" | "uploading" | "done" | "error";
  progress: number;
  result?: CsvUploadResult;
  error?: string;
}

interface CsvUploadPanelProps {
  departments: Department[];
  token: string;
}

export function CsvUploadPanel({ departments, token }: CsvUploadPanelProps) {
  const [pendingFiles, setPendingFiles] = useState<PendingFile[]>([]);
  const [isDragging, setIsDragging] = useState(false);
  const [selectedDept, setSelectedDept] = useState<string>(departments[0]?.slug ?? "");
  const [expandedResult, setExpandedResult] = useState<number | null>(null);
  const addUploadedFile = useSetupStore((s) => s.addUploadedFile);

  const addFiles = useCallback(
    (files: File[]) => {
      const csvFiles = files.filter((f) => f.name.toLowerCase().endsWith(".csv"));
      const newItems: PendingFile[] = csvFiles.map((f) => ({
        file: f,
        deptSlug: selectedDept,
        status: "idle",
        progress: 0,
      }));
      setPendingFiles((prev) => [...prev, ...newItems]);
    },
    [selectedDept]
  );

  const onDrop = useCallback(
    (e: React.DragEvent) => {
      e.preventDefault();
      setIsDragging(false);
      addFiles(Array.from(e.dataTransfer.files));
    },
    [addFiles]
  );

  const onFileInput = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files) addFiles(Array.from(e.target.files));
    e.target.value = "";
  };

  const updateFile = (idx: number, patch: Partial<PendingFile>) =>
    setPendingFiles((prev) => prev.map((f, i) => (i === idx ? { ...f, ...patch } : f)));

  const uploadFile = async (idx: number) => {
    const item = pendingFiles[idx];
    if (!item || item.status === "uploading" || item.status === "done") return;

    updateFile(idx, { status: "uploading", progress: 0 });
    try {
      const result = await configService.uploadCsv(
        item.deptSlug,
        item.file,
        token,
        (pct) => updateFile(idx, { progress: pct })
      );
      updateFile(idx, { status: "done", result, progress: 100 });
      addUploadedFile({
        fileName: item.file.name,
        tableName: result.table_name,
        rowCount: result.row_count,
        columns: result.columns,
        deptSlug: item.deptSlug,
      });
    } catch (err: unknown) {
      // Extract actual backend error detail from axios response
      type AxiosErr = { response?: { data?: { detail?: string } }; message?: string };
      const axiosErr = err as AxiosErr;
      const msg =
        axiosErr?.response?.data?.detail ||
        axiosErr?.message ||
        "Upload failed";
      updateFile(idx, { status: "error", error: String(msg) });
    }
  };

  const uploadAll = async () => {
    for (let i = 0; i < pendingFiles.length; i++) {
      if (pendingFiles[i].status === "idle") await uploadFile(i);
    }
  };

  const removeFile = (idx: number) =>
    setPendingFiles((prev) => prev.filter((_, i) => i !== idx));

  const idleCount = pendingFiles.filter((f) => f.status === "idle").length;
  const doneCount  = pendingFiles.filter((f) => f.status === "done").length;

  return (
    <div className="space-y-5">
      {/* Department selector */}
      <div className="flex items-center gap-3">
        <label className="text-sm font-medium text-muted-foreground whitespace-nowrap">
          Uploading for:
        </label>
        <div className="relative flex-1 max-w-xs">
          <select
            value={selectedDept}
            onChange={(e) => setSelectedDept(e.target.value)}
            className="w-full appearance-none rounded-lg border border-border bg-background px-3 py-2 pr-8 text-sm focus:outline-none focus:ring-2 focus:ring-primary/40"
          >
            {departments.map((d) => (
              <option key={d.slug} value={d.slug}>
                {d.display_name}
              </option>
            ))}
          </select>
          <ChevronDown className="pointer-events-none absolute right-2.5 top-2.5 h-4 w-4 text-muted-foreground" />
        </div>
        <Badge variant="secondary" className="text-xs">
          {departments.find((d) => d.slug === selectedDept)?.agent_type ?? ""}
        </Badge>
      </div>

      {/* Drop zone */}
      <div
        onDragOver={(e) => { e.preventDefault(); setIsDragging(true); }}
        onDragLeave={() => setIsDragging(false)}
        onDrop={onDrop}
        className={[
          "relative flex flex-col items-center justify-center gap-3 rounded-xl border-2 border-dashed p-8 transition-all cursor-pointer",
          isDragging
            ? "border-primary bg-primary/5 scale-[1.01]"
            : "border-border/60 hover:border-primary/50 hover:bg-accent/30",
        ].join(" ")}
        onClick={() => document.getElementById("csv-file-input")?.click()}
      >
        <input
          id="csv-file-input"
          type="file"
          accept=".csv"
          multiple
          className="hidden"
          onChange={onFileInput}
        />
        <div className="flex h-12 w-12 items-center justify-center rounded-xl bg-primary/10">
          <Upload className="h-6 w-6 text-primary" />
        </div>
        <div className="text-center">
          <p className="text-sm font-semibold">Drop CSV files here</p>
          <p className="text-xs text-muted-foreground mt-1">
            or click to browse — multiple CSVs per department supported
          </p>
        </div>
        <Badge variant="outline" className="text-xs">
          .csv only · unlimited size · streaming import
        </Badge>
      </div>

      {/* File list */}
      {pendingFiles.length > 0 && (
        <div className="space-y-2">
          <div className="flex items-center justify-between">
            <p className="text-sm font-medium">
              {pendingFiles.length} file{pendingFiles.length !== 1 ? "s" : ""} queued
              {doneCount > 0 && ` · ${doneCount} done`}
            </p>
            {idleCount > 0 && (
              <Button size="sm" onClick={uploadAll} className="gap-1.5 h-7 text-xs">
                <Upload className="h-3 w-3" />
                Upload All ({idleCount})
              </Button>
            )}
          </div>

          <div className="space-y-2 max-h-64 overflow-y-auto pr-1">
            {pendingFiles.map((item, idx) => {
              const dept = departments.find((d) => d.slug === item.deptSlug);
              return (
                <div
                  key={idx}
                  className="rounded-lg border border-border/60 bg-card p-3 space-y-2"
                >
                  <div className="flex items-center gap-3">
                    <FileText className="h-4 w-4 text-muted-foreground shrink-0" />
                    <div className="flex-1 min-w-0">
                      <p className="text-xs font-medium truncate">{item.file.name}</p>
                      <p className="text-[10px] text-muted-foreground">
                        {dept?.display_name} · {(item.file.size / 1024).toFixed(1)} KB
                      </p>
                    </div>

                    {/* Status icon */}
                    {item.status === "done" && (
                      <button
                        onClick={() => setExpandedResult(expandedResult === idx ? null : idx)}
                        className="flex items-center gap-1"
                      >
                        <CheckCircle2 className="h-4 w-4 text-green-500" />
                      </button>
                    )}
                    {item.status === "error" && (
                      <div className="flex flex-col items-end gap-0.5">
                        <AlertCircle className="h-4 w-4 text-destructive shrink-0" />
                        {item.error && (
                          <p className="text-[9px] text-destructive max-w-[140px] text-right leading-tight">{item.error}</p>
                        )}
                      </div>
                    )}
                    {item.status === "uploading" && (
                      <Loader2 className="h-4 w-4 animate-spin text-primary shrink-0" />
                    )}

                    {/* Actions */}
                    {item.status === "idle" && (
                      <Button
                        size="sm"
                        variant="outline"
                        className="h-6 text-[10px] px-2"
                        onClick={() => uploadFile(idx)}
                      >
                        Upload
                      </Button>
                    )}
                    {item.status !== "uploading" && (
                      <button
                        onClick={() => removeFile(idx)}
                        className="text-muted-foreground hover:text-destructive transition-colors"
                      >
                        <X className="h-3.5 w-3.5" />
                      </button>
                    )}
                  </div>

                  {/* Progress bar */}
                  {item.status === "uploading" && (
                    <div className="w-full h-1 bg-border rounded-full overflow-hidden">
                      <div
                        className="h-full bg-primary transition-all duration-200"
                        style={{ width: `${item.progress}%` }}
                      />
                    </div>
                  )}

                  {/* Result details */}
                  {item.status === "done" && expandedResult === idx && item.result && (
                    <div className="pt-1 border-t border-border/50 space-y-1">
                      <p className="text-[10px] text-green-600 font-medium">
                        ✓ {item.result.row_count.toLocaleString()} rows → table: <code className="bg-muted px-1 rounded">{item.result.table_name}</code>
                      </p>
                      <div className="flex flex-wrap gap-1">
                        {item.result.columns.slice(0, 6).map((col) => (
                          <Badge key={col} variant="secondary" className="text-[9px] px-1.5 py-0">
                            {col}
                          </Badge>
                        ))}
                        {item.result.columns.length > 6 && (
                          <Badge variant="secondary" className="text-[9px] px-1.5 py-0">
                            +{item.result.columns.length - 6} more
                          </Badge>
                        )}
                      </div>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}
