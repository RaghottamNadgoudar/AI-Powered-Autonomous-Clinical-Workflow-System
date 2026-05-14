"use client";

import { useState, useRef, useEffect, useCallback } from "react";
import { Input } from "@/components/ui/input";
import { Loader2, User, Search } from "lucide-react";
import { cn } from "@/lib/utils";
import apiClient from "@/lib/api-client";
import { useDebounce } from "@/hooks/use-debounce";

interface PatientResult {
  id: string;
  name: string;
  label: string;
  status: string;
  dob?: string;
  gender?: string;
}

interface PatientSearchProps {
  value: string;                        // currently selected patient_id
  onSelect: (id: string, name: string) => void;
  placeholder?: string;
  className?: string;
  disabled?: boolean;
  required?: boolean;
  error?: string;
}

export function PatientSearch({
  value,
  onSelect,
  placeholder = "Type patient name to search...",
  className,
  disabled,
  required,
  error,
}: PatientSearchProps) {
  const [query, setQuery]             = useState("");
  const [results, setResults]         = useState<PatientResult[]>([]);
  const [loading, setLoading]         = useState(false);
  const [open, setOpen]               = useState(false);
  const [selectedLabel, setSelectedLabel] = useState("");  // display text after selection
  const containerRef                  = useRef<HTMLDivElement>(null);
  const debouncedQuery                = useDebounce(query, 280);

  // Search when debounced query changes
  useEffect(() => {
    if (!debouncedQuery || debouncedQuery.length < 1) {
      setResults([]);
      setOpen(false);
      return;
    }
    let cancelled = false;
    setLoading(true);
    apiClient
      .get(`/patients/search?q=${encodeURIComponent(debouncedQuery)}&limit=8`)
      .then(({ data }) => {
        if (!cancelled) {
          setResults(data.results || []);
          setOpen(true);
        }
      })
      .catch(() => { if (!cancelled) setResults([]); })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, [debouncedQuery]);

  // Close on outside click
  useEffect(() => {
    const handler = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener("mousedown", handler);
    return () => document.removeEventListener("mousedown", handler);
  }, []);

  const handleSelect = (r: PatientResult) => {
    onSelect(r.id, r.name);
    setSelectedLabel(r.label);
    setQuery("");
    setOpen(false);
  };

  const handleClear = () => {
    onSelect("", "");
    setSelectedLabel("");
    setQuery("");
  };

  const statusColor = (s: string) =>
    s === "active" ? "text-emerald-400" : s === "discharged" ? "text-slate-400" : "text-yellow-400";

  return (
    <div ref={containerRef} className={cn("relative", className)}>
      {/* Selected state — show badge + clear */}
      {value && selectedLabel ? (
        <div className={cn(
          "flex items-center gap-2 h-9 px-3 rounded-md border bg-background text-sm",
          error ? "border-red-500/50" : "border-border"
        )}>
          <User className="h-3.5 w-3.5 text-primary shrink-0" />
          <span className="flex-1 truncate font-medium">{selectedLabel}</span>
          <button
            type="button"
            onClick={handleClear}
            className="text-muted-foreground hover:text-foreground text-[10px] shrink-0"
          >
            ✕
          </button>
        </div>
      ) : (
        <div className="relative">
          <Search className="absolute left-2.5 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-muted-foreground pointer-events-none" />
          {loading && (
            <Loader2 className="absolute right-2.5 top-1/2 -translate-y-1/2 h-3.5 w-3.5 animate-spin text-muted-foreground" />
          )}
          <Input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder={placeholder}
            disabled={disabled}
            className={cn("pl-8 text-sm", error ? "border-red-500/50" : "")}
            autoComplete="off"
          />
        </div>
      )}

      {/* Dropdown */}
      {open && results.length > 0 && (
        <div className="absolute top-full left-0 right-0 mt-1 z-50 rounded-lg border border-border bg-popover shadow-xl overflow-hidden">
          {results.map((r) => (
            <button
              key={r.id}
              type="button"
              onMouseDown={(e) => { e.preventDefault(); handleSelect(r); }}
              className="w-full flex items-center gap-3 px-3 py-2.5 hover:bg-accent text-left transition-colors"
            >
              <div className="h-7 w-7 rounded-full bg-primary/10 flex items-center justify-center shrink-0">
                <User className="h-3.5 w-3.5 text-primary" />
              </div>
              <div className="flex-1 min-w-0">
                <p className="text-sm font-medium truncate">{r.name}</p>
                <p className="text-[10px] text-muted-foreground">{r.id} · {r.gender} · {r.dob}</p>
              </div>
              <span className={cn("text-[10px] font-medium shrink-0", statusColor(r.status))}>
                {r.status}
              </span>
            </button>
          ))}
        </div>
      )}

      {open && results.length === 0 && !loading && debouncedQuery.length > 0 && (
        <div className="absolute top-full left-0 right-0 mt-1 z-50 rounded-lg border border-border bg-popover shadow-xl px-3 py-3 text-[11px] text-muted-foreground">
          No patients found for &quot;{debouncedQuery}&quot;
        </div>
      )}
    </div>
  );
}
