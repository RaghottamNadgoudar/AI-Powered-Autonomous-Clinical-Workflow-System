"use client";

import { CheckCircle2, Circle, Loader2 } from "lucide-react";
import type { SetupPhase } from "@/store/setup-store";

const PHASES: { id: SetupPhase; label: string; description: string }[] = [
  { id: "bootstrap",   label: "System Init",    description: "Database & Board account created" },
  { id: "dept_setup",  label: "Departments",    description: "Define your hospital's departments" },
  { id: "data_import", label: "Import Data",    description: "Upload CSV data per department" },
  { id: "role_setup",  label: "Staff & Roles",  description: "Create staff accounts via HR Agent" },
  { id: "complete",    label: "Complete",        description: "System operational" },
];

const PHASE_ORDER: SetupPhase[] = ["bootstrap", "dept_setup", "data_import", "role_setup", "complete"];

interface SetupProgressBarProps {
  currentPhase: SetupPhase;
}

export function SetupProgressBar({ currentPhase }: SetupProgressBarProps) {
  const currentIdx = PHASE_ORDER.indexOf(currentPhase);

  return (
    <div className="w-full">
      <div className="flex items-start justify-between relative">
        {/* Connecting line */}
        <div className="absolute top-4 left-4 right-4 h-0.5 bg-border/60 -z-10" />
        <div
          className="absolute top-4 left-4 h-0.5 bg-primary transition-all duration-700 -z-10"
          style={{ width: `${Math.min(100, (currentIdx / (PHASES.length - 1)) * 100)}%` }}
        />

        {PHASES.map((phase, idx) => {
          const done    = idx < currentIdx;
          const active  = idx === currentIdx;
          const pending = idx > currentIdx;

          return (
            <div key={phase.id} className="flex flex-col items-center gap-2 flex-1">
              {/* Icon */}
              <div
                className={[
                  "w-8 h-8 rounded-full flex items-center justify-center border-2 transition-all duration-300 bg-background",
                  done    ? "border-primary bg-primary text-primary-foreground" : "",
                  active  ? "border-primary text-primary ring-4 ring-primary/20" : "",
                  pending ? "border-border text-muted-foreground" : "",
                ].join(" ")}
              >
                {done ? (
                  <CheckCircle2 className="w-4 h-4" />
                ) : active ? (
                  <Loader2 className="w-4 h-4 animate-spin" />
                ) : (
                  <Circle className="w-4 h-4" />
                )}
              </div>

              {/* Label */}
              <div className="text-center">
                <p className={[
                  "text-xs font-semibold",
                  done || active ? "text-foreground" : "text-muted-foreground",
                ].join(" ")}>
                  {phase.label}
                </p>
                <p className="text-[10px] text-muted-foreground leading-tight max-w-[80px]">
                  {phase.description}
                </p>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
