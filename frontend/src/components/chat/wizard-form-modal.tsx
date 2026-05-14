"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Badge } from "@/components/ui/badge";
import { PatientSearch } from "@/components/ui/patient-search";
import { cn } from "@/lib/utils";
import apiClient from "@/lib/api-client";
import {
  MessageSquare, ClipboardList, X, Loader2, ChevronRight,
  UserPlus, BedDouble, Pill, Stethoscope, CheckCircle2,
  Plus, Trash2, ChevronDown, ChevronUp,
} from "lucide-react";

// ── Types ─────────────────────────────────────────────────────────────────────

interface WizardField {
  key: string;
  label: string;
  type: "text" | "select" | "date" | "textarea" | "number" | "email" | "tel" | "patient_id" | "medicines";
  options?: string[];
  required?: boolean;
  placeholder?: string;
  group?: string;
}

interface WizardDef {
  title: string;
  description: string;
  icon: string;
  fields: WizardField[];
}

interface WizardFormModalProps {
  department: string;
  wizardDef: WizardDef;
  sessionId: string;
  firstMessage: string;
  onChooseChat: () => void;
  onFormSubmit: (message: string) => void;
  onClose: () => void;
}

// ── Medicine builder ───────────────────────────────────────────────────────────

interface Medicine {
  name: string;
  dosage: string;
  cycle: string;
  duration: string;
  with_food: string;
  notes: string;
}

const CYCLE_OPTIONS = [
  "Once a day (OD)", "Twice a day (BD)", "Thrice a day (TDS)",
  "Four times a day (QID)", "At bedtime (HS)", "As needed (SOS)",
  "Every 8 hours", "Every 12 hours", "Weekly",
];

const FOOD_OPTIONS = [
  "After meals", "Before meals", "With meals", "On empty stomach", "Any time",
];

const DURATION_OPTIONS = [
  "3 days", "5 days", "7 days", "10 days", "14 days", "1 month", "2 months", "Ongoing",
];

function MedicineRow({
  med, index, onChange, onRemove,
}: {
  med: Medicine;
  index: number;
  onChange: (i: number, field: keyof Medicine, val: string) => void;
  onRemove: (i: number) => void;
}) {
  const [expanded, setExpanded] = useState(true);
  return (
    <div className="border border-border rounded-xl overflow-hidden">
      {/* Header */}
      <div className="flex items-center gap-2 px-3 py-2 bg-muted/30 cursor-pointer" onClick={() => setExpanded(!expanded)}>
        <div className="h-5 w-5 rounded-full bg-primary/20 flex items-center justify-center shrink-0">
          <Pill className="h-3 w-3 text-primary" />
        </div>
        <span className="flex-1 text-xs font-medium truncate">
          {med.name || <span className="text-muted-foreground italic">Medicine {index + 1}</span>}
        </span>
        {med.dosage && <Badge variant="secondary" className="text-[9px] h-4">{med.dosage}</Badge>}
        {med.cycle && <Badge variant="outline" className="text-[9px] h-4 hidden sm:flex">{med.cycle}</Badge>}
        <button type="button" onClick={(e) => { e.stopPropagation(); onRemove(index); }} className="ml-1 text-muted-foreground hover:text-destructive transition-colors">
          <Trash2 className="h-3.5 w-3.5" />
        </button>
        {expanded ? <ChevronUp className="h-3.5 w-3.5 text-muted-foreground" /> : <ChevronDown className="h-3.5 w-3.5 text-muted-foreground" />}
      </div>

      {expanded && (
        <div className="p-3 grid grid-cols-2 gap-2.5">
          {/* Name */}
          <div className="col-span-2 space-y-1">
            <label className="text-[10px] font-medium text-muted-foreground uppercase tracking-wide">Medicine Name *</label>
            <Input
              value={med.name}
              onChange={(e) => onChange(index, "name", e.target.value)}
              placeholder="e.g. Paracetamol, Metformin, Amoxicillin"
              className="text-sm h-8"
            />
          </div>

          {/* Dosage */}
          <div className="space-y-1">
            <label className="text-[10px] font-medium text-muted-foreground uppercase tracking-wide">Dosage *</label>
            <Input
              value={med.dosage}
              onChange={(e) => onChange(index, "dosage", e.target.value)}
              placeholder="e.g. 500mg, 1 tablet, 5ml"
              className="text-sm h-8"
            />
          </div>

          {/* Frequency */}
          <div className="space-y-1">
            <label className="text-[10px] font-medium text-muted-foreground uppercase tracking-wide">Frequency *</label>
            <select
              value={med.cycle}
              onChange={(e) => onChange(index, "cycle", e.target.value)}
              className="w-full h-8 px-2 rounded-md border border-border bg-background text-sm"
            >
              <option value="">Select frequency...</option>
              {CYCLE_OPTIONS.map((o) => <option key={o} value={o}>{o}</option>)}
            </select>
          </div>

          {/* Duration */}
          <div className="space-y-1">
            <label className="text-[10px] font-medium text-muted-foreground uppercase tracking-wide">Duration *</label>
            <select
              value={med.duration}
              onChange={(e) => onChange(index, "duration", e.target.value)}
              className="w-full h-8 px-2 rounded-md border border-border bg-background text-sm"
            >
              <option value="">Select duration...</option>
              {DURATION_OPTIONS.map((o) => <option key={o} value={o}>{o}</option>)}
            </select>
          </div>

          {/* With food */}
          <div className="space-y-1">
            <label className="text-[10px] font-medium text-muted-foreground uppercase tracking-wide">With Food</label>
            <select
              value={med.with_food}
              onChange={(e) => onChange(index, "with_food", e.target.value)}
              className="w-full h-8 px-2 rounded-md border border-border bg-background text-sm"
            >
              <option value="">Select...</option>
              {FOOD_OPTIONS.map((o) => <option key={o} value={o}>{o}</option>)}
            </select>
          </div>

          {/* Notes */}
          <div className="col-span-2 space-y-1">
            <label className="text-[10px] font-medium text-muted-foreground uppercase tracking-wide">Special Notes</label>
            <Input
              value={med.notes}
              onChange={(e) => onChange(index, "notes", e.target.value)}
              placeholder="e.g. Avoid if allergic to penicillin (optional)"
              className="text-sm h-8"
            />
          </div>
        </div>
      )}
    </div>
  );
}

function MedicineBuilder({
  value,
  onChange,
}: {
  value: string;      // JSON string stored in form
  onChange: (v: string) => void;
}) {
  const parseMeds = (): Medicine[] => {
    try { return JSON.parse(value) || []; } catch { return []; }
  };

  const meds = parseMeds();

  const addMedicine = () => {
    const next = [...meds, { name: "", dosage: "", cycle: "", duration: "", with_food: "After meals", notes: "" }];
    onChange(JSON.stringify(next));
  };

  const updateMed = (i: number, field: keyof Medicine, val: string) => {
    const next = meds.map((m, idx) => idx === i ? { ...m, [field]: val } : m);
    onChange(JSON.stringify(next));
  };

  const removeMed = (i: number) => {
    const next = meds.filter((_, idx) => idx !== i);
    onChange(JSON.stringify(next));
  };

  return (
    <div className="space-y-2.5">
      {meds.length === 0 && (
        <div className="flex flex-col items-center gap-2 py-6 border border-dashed border-border rounded-xl text-muted-foreground">
          <Pill className="h-7 w-7 opacity-30" />
          <p className="text-xs">No medicines added yet</p>
        </div>
      )}
      {meds.map((med, i) => (
        <MedicineRow key={i} med={med} index={i} onChange={updateMed} onRemove={removeMed} />
      ))}
      <Button
        type="button"
        variant="outline"
        size="sm"
        className="w-full text-xs gap-1.5 border-dashed"
        onClick={addMedicine}
      >
        <Plus className="h-3.5 w-3.5" /> Add Medicine
      </Button>
    </div>
  );
}

// ── Icon map ──────────────────────────────────────────────────────────────────

const iconMap: Record<string, React.ElementType> = {
  "user-plus":   UserPlus,
  "bed-double":  BedDouble,
  "pill":        Pill,
  "stethoscope": Stethoscope,
};

function groupFields(fields: WizardField[]): Map<string, WizardField[]> {
  const groups = new Map<string, WizardField[]>();
  for (const f of fields) {
    const g = f.group || "Details";
    if (!groups.has(g)) groups.set(g, []);
    groups.get(g)!.push(f);
  }
  return groups;
}

// ── Main modal ────────────────────────────────────────────────────────────────

export function WizardFormModal({
  department, wizardDef, sessionId, firstMessage,
  onChooseChat, onFormSubmit, onClose,
}: WizardFormModalProps) {
  const [mode, setMode]           = useState<"choose" | "form" | "submitting" | "done">("choose");
  const [formValues, setFormValues] = useState<Record<string, string>>({});
  const [errors, setErrors]       = useState<Record<string, string>>({});
  const [result, setResult]       = useState("");

  const Icon   = iconMap[wizardDef.icon] || ClipboardList;
  const groups = groupFields(wizardDef.fields);

  const handleChange = (key: string, value: string) => {
    setFormValues((prev) => ({ ...prev, [key]: value }));
    if (errors[key]) setErrors((prev) => { const e = { ...prev }; delete e[key]; return e; });
  };

  const validate = () => {
    const newErrors: Record<string, string> = {};
    for (const field of wizardDef.fields) {
      if (field.required && !formValues[field.key]?.trim()) {
        if (field.type === "medicines") {
          try {
            const meds = JSON.parse(formValues[field.key] || "[]");
            if (!meds.length) newErrors[field.key] = "Add at least one medicine";
            else {
              for (const m of meds) {
                if (!m.name || !m.dosage || !m.cycle || !m.duration) {
                  newErrors[field.key] = "Complete all required fields for each medicine";
                  break;
                }
              }
            }
          } catch { newErrors[field.key] = "Invalid medicine data"; }
        } else {
          newErrors[field.key] = `${field.label} is required`;
        }
      }
    }
    setErrors(newErrors);
    return Object.keys(newErrors).length === 0;
  };

  const handleSubmit = async () => {
    if (!validate()) return;
    setMode("submitting");
    try {
      const { data } = await apiClient.post("/wizard/submit", { department, fields: formValues });
      const msg = data.message || "Form submitted successfully.";
      setResult(msg);
      setMode("done");
      onFormSubmit(msg);
    } catch (err: any) {
      const errMsg = err?.response?.data?.detail || err?.message || "Submission failed.";
      setResult(`❌ Error: ${errMsg}`);
      setMode("done");
      onFormSubmit(`❌ Form submission failed: ${errMsg}`);
    }
  };

  // ── Choose mode ──────────────────────────────────────────────────────────────
  if (mode === "choose") {
    return (
      <div className="fixed inset-0 z-[200] flex items-center justify-center p-4 bg-black/60 backdrop-blur-sm animate-fade-in">
        <div className="bg-card border border-border rounded-2xl shadow-2xl w-full max-w-md overflow-hidden animate-fade-in-up">
          <div className="flex items-center gap-3 p-5 border-b border-border bg-gradient-to-r from-primary/5 to-transparent">
            <div className="h-11 w-11 rounded-xl bg-primary/10 flex items-center justify-center">
              <Icon className="h-5 w-5 text-primary" />
            </div>
            <div className="flex-1 min-w-0">
              <p className="font-semibold text-sm">{wizardDef.title}</p>
              <p className="text-[11px] text-muted-foreground">{wizardDef.description}</p>
            </div>
            <Button variant="ghost" size="icon" className="h-7 w-7 shrink-0" onClick={onClose}>
              <X className="h-4 w-4" />
            </Button>
          </div>
          <div className="p-5 space-y-3">
            <p className="text-sm text-muted-foreground text-center pb-1">How would you like to proceed?</p>
            <div className="grid grid-cols-2 gap-3">
              <button
                onClick={onChooseChat}
                className="group flex flex-col items-center gap-2.5 p-4 rounded-xl border border-border hover:border-primary/50 hover:bg-primary/5 transition-all"
              >
                <div className="h-12 w-12 rounded-full bg-primary/10 flex items-center justify-center group-hover:bg-primary/20 transition-colors">
                  <MessageSquare className="h-5 w-5 text-primary" />
                </div>
                <div className="text-center">
                  <p className="text-sm font-medium">Chat</p>
                  <p className="text-[10px] text-muted-foreground">Step-by-step guided</p>
                </div>
              </button>
              <button
                onClick={() => setMode("form")}
                className="group flex flex-col items-center gap-2.5 p-4 rounded-xl border border-border hover:border-chart-2/50 hover:bg-chart-2/5 transition-all"
              >
                <div className="h-12 w-12 rounded-full bg-chart-2/10 flex items-center justify-center group-hover:bg-chart-2/20 transition-colors">
                  <ClipboardList className="h-5 w-5 text-chart-2" />
                </div>
                <div className="text-center">
                  <p className="text-sm font-medium">Form</p>
                  <p className="text-[10px] text-muted-foreground">Fill all fields at once</p>
                </div>
              </button>
            </div>
          </div>
        </div>
      </div>
    );
  }

  if (mode === "submitting") {
    return (
      <div className="fixed inset-0 z-[200] flex items-center justify-center p-4 bg-black/60 backdrop-blur-sm">
        <div className="bg-card border border-border rounded-2xl shadow-2xl p-8 flex flex-col items-center gap-4">
          <Loader2 className="h-10 w-10 animate-spin text-primary" />
          <p className="text-sm text-muted-foreground">Processing your form...</p>
        </div>
      </div>
    );
  }

  if (mode === "done") {
    return (
      <div className="fixed inset-0 z-[200] flex items-center justify-center p-4 bg-black/60 backdrop-blur-sm animate-fade-in">
        <div className="bg-card border border-border rounded-2xl shadow-2xl p-6 max-w-md w-full flex flex-col items-center gap-4 text-center animate-fade-in-up">
          <CheckCircle2 className="h-12 w-12 text-emerald-500" />
          <p className="text-sm font-medium">Submitted!</p>
          <p className="text-xs text-muted-foreground">Result has been added to the chat.</p>
          <Button size="sm" onClick={onClose}>Close</Button>
        </div>
      </div>
    );
  }

  // ── Form mode ────────────────────────────────────────────────────────────────
  return (
    <div className="fixed inset-0 z-[200] flex items-start justify-center p-4 pt-8 bg-black/60 backdrop-blur-sm overflow-y-auto animate-fade-in">
      <div className="bg-card border border-border rounded-2xl shadow-2xl w-full max-w-xl mb-8 animate-fade-in-up">
        {/* Header */}
        <div className="flex items-center gap-3 p-5 border-b border-border sticky top-0 bg-card rounded-t-2xl z-10">
          <div className="h-9 w-9 rounded-lg bg-chart-2/10 flex items-center justify-center">
            <Icon className="h-4 w-4 text-chart-2" />
          </div>
          <div className="flex-1 min-w-0">
            <p className="font-semibold text-sm">{wizardDef.title}</p>
            <p className="text-[10px] text-muted-foreground">Fill all required fields and submit</p>
          </div>
          <Button variant="ghost" size="icon" className="h-7 w-7 shrink-0" onClick={onClose}>
            <X className="h-4 w-4" />
          </Button>
        </div>

        {/* Form fields */}
        <div className="p-5 space-y-6">
          {Array.from(groups.entries()).map(([groupName, groupFields]) => (
            <div key={groupName} className="space-y-4">
              <div className="flex items-center gap-2">
                <div className="h-px flex-1 bg-border" />
                <span className="text-[10px] font-medium text-muted-foreground uppercase tracking-wider px-2">
                  {groupName}
                </span>
                <div className="h-px flex-1 bg-border" />
              </div>
              <div className="grid grid-cols-1 gap-3">
                {groupFields.map((field) => (
                  <div key={field.key} className="space-y-1.5">
                    <label className="text-xs font-medium flex items-center gap-1">
                      {field.label}
                      {field.required && <span className="text-red-400">*</span>}
                    </label>

                    {/* Patient ID — autocomplete */}
                    {field.type === "patient_id" ? (
                      <PatientSearch
                        value={formValues[field.key] || ""}
                        onSelect={(id) => handleChange(field.key, id)}
                        placeholder="Type patient name to search..."
                        error={errors[field.key]}
                        required={field.required}
                      />

                    ) : field.type === "medicines" ? (
                      // Medicine builder
                      <MedicineBuilder
                        value={formValues[field.key] || "[]"}
                        onChange={(v) => handleChange(field.key, v)}
                      />

                    ) : field.type === "select" ? (
                      <select
                        value={formValues[field.key] || ""}
                        onChange={(e) => handleChange(field.key, e.target.value)}
                        className={cn(
                          "w-full h-9 px-3 rounded-md border bg-background text-sm",
                          errors[field.key] ? "border-red-500/50" : "border-border"
                        )}
                      >
                        <option value="">Select {field.label}...</option>
                        {field.options?.map((opt) => (
                          <option key={opt} value={opt}>{opt}</option>
                        ))}
                      </select>

                    ) : field.type === "textarea" ? (
                      <Textarea
                        value={formValues[field.key] || ""}
                        onChange={(e) => handleChange(field.key, e.target.value)}
                        placeholder={field.placeholder}
                        className={cn("text-sm min-h-[80px]", errors[field.key] ? "border-red-500/50" : "")}
                        rows={3}
                      />

                    ) : (
                      <Input
                        type={field.type}
                        value={formValues[field.key] || ""}
                        onChange={(e) => handleChange(field.key, e.target.value)}
                        placeholder={field.placeholder}
                        className={cn("text-sm", errors[field.key] ? "border-red-500/50" : "")}
                      />
                    )}

                    {errors[field.key] && (
                      <p className="text-[10px] text-red-400">{errors[field.key]}</p>
                    )}
                  </div>
                ))}
              </div>
            </div>
          ))}
        </div>

        {/* Footer */}
        <div className="flex items-center justify-between p-5 border-t border-border bg-muted/20 rounded-b-2xl">
          <Button variant="ghost" size="sm" className="text-xs gap-1" onClick={() => setMode("choose")}>
            ← Back
          </Button>
          <div className="flex items-center gap-2">
            <Button variant="outline" size="sm" onClick={onClose} className="text-xs">Cancel</Button>
            <Button size="sm" className="text-xs gap-1.5" onClick={handleSubmit}>
              Submit Form <ChevronRight className="h-3.5 w-3.5" />
            </Button>
          </div>
        </div>
      </div>
    </div>
  );
}
