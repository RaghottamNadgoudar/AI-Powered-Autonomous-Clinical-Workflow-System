"use client";

import { useMemo } from "react";
import { Check, X } from "lucide-react";

const RULES = [
  { label: "At least 8 characters", test: (p: string) => p.length >= 8 },
  { label: "One uppercase letter (A–Z)", test: (p: string) => /[A-Z]/.test(p) },
  { label: "One lowercase letter (a–z)", test: (p: string) => /[a-z]/.test(p) },
  { label: "One digit (0–9)", test: (p: string) => /[0-9]/.test(p) },
  { label: "One special character (!@#$%^&*)", test: (p: string) => /[!@#$%^&*]/.test(p) },
];

const STRENGTH_LABELS = ["", "Very Weak", "Weak", "Fair", "Strong", "Very Strong"];
const STRENGTH_COLORS = ["", "#ef4444", "#f97316", "#eab308", "#22c55e", "#10b981"];

interface PasswordStrengthMeterProps {
  password: string;
  /** If true, shows the checklist of individual rules */
  showRules?: boolean;
}

export function PasswordStrengthMeter({
  password,
  showRules = true,
}: PasswordStrengthMeterProps) {
  const results = useMemo(() => RULES.map((r) => r.test(password)), [password]);
  const score = results.filter(Boolean).length;

  if (!password) return null;

  const color = STRENGTH_COLORS[score];
  const label = STRENGTH_LABELS[score];

  return (
    <div className="mt-2 space-y-2">
      {/* Progress bar */}
      <div className="flex items-center gap-2">
        <div className="flex-1 h-1.5 rounded-full bg-muted overflow-hidden">
          <div
            className="h-full rounded-full transition-all duration-300"
            style={{
              width: `${(score / RULES.length) * 100}%`,
              backgroundColor: color,
            }}
          />
        </div>
        <span
          className="text-xs font-medium w-20 text-right transition-colors duration-300"
          style={{ color }}
        >
          {label}
        </span>
      </div>

      {/* Checklist */}
      {showRules && (
        <ul className="space-y-1">
          {RULES.map((rule, i) => (
            <li key={rule.label} className="flex items-center gap-2 text-xs">
              {results[i] ? (
                <Check className="h-3.5 w-3.5 text-emerald-500 shrink-0" />
              ) : (
                <X className="h-3.5 w-3.5 text-muted-foreground shrink-0" />
              )}
              <span className={results[i] ? "text-emerald-600" : "text-muted-foreground"}>
                {rule.label}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** Returns true when all password rules pass */
export function isPasswordStrong(password: string): boolean {
  return RULES.every((r) => r.test(password));
}
