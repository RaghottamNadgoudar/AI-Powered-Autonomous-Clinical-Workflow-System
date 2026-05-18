"use client";

import { useAuthStore } from "@/store/auth-store";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  BookOpen, ShieldCheck, Stethoscope, UserCog, Users, DollarSign,
  CheckCircle2, XCircle, AlertTriangle, ChevronRight, Zap,
  MessageSquare, ClipboardList, HeartPulse, FileText, Phone,
  Building2, CreditCard,
} from "lucide-react";

// ─── Role Guide Data ──────────────────────────────────────────────────────────
const PERSONA_GUIDE: Record<string, {
  color: string;
  icon: React.ElementType;
  headline: string;
  description: string;
  can: string[];
  cannot: string[];
  workflows: { title: string; steps: string[] }[];
  keywords: { category: string; examples: string[] }[];
  emergencyNote?: string;
}> = {
  board: {
    color: "from-violet-600 to-purple-700",
    icon: ShieldCheck,
    headline: "Hospital Board",
    description: "Full governance access — financial oversight, staff management, custom roles, and prescription templates. Cannot perform direct clinical actions.",
    can: [
      "View all departments, finances, and audit logs",
      "Create and manage staff accounts via the HR wizard",
      "Create custom roles (e.g. Physician Assistant)",
      "Add/manage prescription PDF templates",
      "Generate invoices and submit insurance claims",
      "Grant emergency access overrides",
      "View and approve budgets",
    ],
    cannot: [
      "Prescribe medications (clinical function)",
      "Directly modify patient diagnoses",
      "Create clinical encounters",
    ],
    workflows: [
      {
        title: "Add New Staff Member",
        steps: [
          "Type: Create a new ICU Doctor",
          "Wizard asks: full name, contact email",
          "Wizard asks: role → 'doctor'",
          "Wizard asks: department → 'icu'",
          "Wizard asks: access and restrictions",
          "Confirm with 'yes' — credentials emailed automatically",
        ],
      },
      {
        title: "Full Billing Lifecycle",
        steps: [
          "add charge 99213 $150 to ENC-[ID]",
          "generate invoice for ENC-[ID]",
          "submit claim for ENC-[ID]",
          "post payment $150 to CLM-[ID]",
        ],
      },
      {
        title: "Emergency RBAC Override",
        steps: [
          "Go to Settings → Emergency Overrides",
          "Select the staff member needing access",
          "Choose the target department",
          "Set duration (1–48 hours) and justification",
          "Confirm — override is logged in audit trail",
        ],
      },
    ],
    keywords: [
      { category: "Finance", examples: ["show budget", "show hospital finance", "how many paid claims", "generate invoice for ENC-XXXX", "post payment $200 to CLM-XXXX"] },
      { category: "Staff", examples: ["add new doctor", "create new nurse", "list all staff", "create physician assistant role"] },
      { category: "Insurance", examples: ["show insurance for P-1001", "add insurance Aetna policy AET-001 for P-1001", "submit claim for ENC-XXXX"] },
      { category: "Override", examples: ["grant emergency access", "show audit logs", "list active overrides"] },
    ],
  },

  cmo: {
    color: "from-blue-600 to-cyan-600",
    icon: HeartPulse,
    headline: "Chief Medical Officer (CMO)",
    description: "Full clinical authority across all departments, plus governance oversight. Can grant emergency overrides and view all patient data.",
    can: [
      "Access all clinical departments (ICU, ER, Surgery, Pharmacy)",
      "View all patient records hospital-wide",
      "Prescribe medications including controlled substances",
      "Grant emergency overrides to any staff",
      "View budgets (read-only)",
      "View staff information (no salary data)",
      "Create staff accounts via HR wizard",
    ],
    cannot: [
      "Approve or modify budgets",
      "Hire or fire staff (Board only)",
      "Modify salary records",
    ],
    workflows: [
      {
        title: "Grant Emergency Override",
        steps: [
          "Go to Settings → Emergency Overrides",
          "Select the doctor needing cross-dept access",
          "Enter justification (e.g. 'Code Blue in ICU')",
          "Set duration up to 48 hours",
          "Override is active immediately and expires automatically",
        ],
      },
      {
        title: "Cross-Department Patient Check",
        steps: [
          "show patients in ICU",
          "show patients in ER",
          "who is attending to P-1001",
          "show encounter ENC-XXXX",
        ],
      },
    ],
    keywords: [
      { category: "Clinical", examples: ["show patients in ICU", "who is attending to P-1001", "prescribe amoxicillin for P-1001", "order chest X-ray for P-1001"] },
      { category: "Finance", examples: ["show billing for ENC-XXXX", "how many claims are pending"] },
      { category: "Operations", examples: ["show ICU bed status", "how many ventilators available", "list all doctors in ER"] },
    ],
  },

  dept_head: {
    color: "from-indigo-600 to-blue-600",
    icon: Building2,
    headline: "Department Head",
    description: "Scoped leadership — full visibility into your department's patients, staff, and operations. Can approve overrides within your department.",
    can: [
      "View all patients in your department",
      "View staff schedules and assignments for your department",
      "View encounter summaries and clinical notes",
      "Request or approve emergency access for department staff",
      "View department-level billing summaries",
    ],
    cannot: [
      "Access other departments' patient data",
      "Create or finalize invoices (Admin only)",
      "Prescribe medications",
      "Modify staff salaries or fire staff",
    ],
    workflows: [
      {
        title: "Department Status Check",
        steps: [
          "show patients in [your department]",
          "show my department staff",
          "ICU bed status",
          "how many staff on duty today",
        ],
      },
      {
        title: "Request Emergency Access",
        steps: [
          "Contact CMO or Board for cross-department override",
          "They grant access via Settings → Emergency Overrides",
        ],
      },
    ],
    keywords: [
      { category: "Department", examples: ["show patients in icu", "show staff in icu", "how many beds available", "show department summary"] },
      { category: "Clinical", examples: ["show encounter ENC-XXXX", "who is attending to P-1001", "show today's schedule"] },
      { category: "Capacity", examples: ["ICU bed status", "how many ventilators equipped", "show equipment inventory"] },
    ],
    emergencyNote: "If you need cross-department access for a clinical emergency, contact the CMO or Board to grant an emergency override. This is logged in the audit trail.",
  },

  doctor: {
    color: "from-emerald-600 to-teal-600",
    icon: Stethoscope,
    headline: "Doctor",
    description: "Full clinical access for your patients. You drive the encounter lifecycle — from creating a visit to adding diagnoses. Billing finalization is handled by Admin.",
    can: [
      "Create and manage encounters (the multi-step wizard)",
      "Add and update diagnoses (ICD-10 codes)",
      "Close encounters (triggers admin billing workflow)",
      "Add charges (CPT codes) to encounters",
      "View billing summaries for your patients",
      "Prescribe medications",
      "View ICU/ER bed availability",
      "Order lab and radiology tests",
    ],
    cannot: [
      "Generate or finalize invoices (Admin only)",
      "Submit insurance claims (Admin only)",
      "Post payments (Admin only)",
      "Access HR or financial management data",
    ],
    workflows: [
      {
        title: "Create a Patient Encounter",
        steps: [
          "Type: create encounter for P-1001",
          "Wizard asks: encounter type → 'outpatient'",
          "Wizard asks: department → 'general'",
          "Wizard asks: chief complaint → 'Routine checkup'",
          "Wizard asks: diagnoses → 'Z00.00'",
          "Confirm → note the ENC-XXXXXXXX ID",
        ],
      },
      {
        title: "Update Diagnoses",
        steps: [
          "add diagnosis I10 to ENC-[YOUR_ID]",
          "add diagnosis J18.9 to ENC-[YOUR_ID]",
        ],
      },
      {
        title: "Close Encounter",
        steps: [
          "close encounter ENC-[YOUR_ID]",
          "This marks the visit complete",
          "Admin is notified to finalize billing",
        ],
      },
    ],
    keywords: [
      { category: "Encounters", examples: ["create encounter for P-1001", "close encounter ENC-XXXX", "show encounter ENC-XXXX", "add diagnosis J18.9 to ENC-XXXX"] },
      { category: "Charges", examples: ["add charge 99213 $150 to ENC-XXXX", "add charge 71020 $200 to ENC-XXXX"] },
      { category: "Clinical", examples: ["show patients in ICU", "ICU bed status", "order chest X-ray for P-1001"] },
    ],
    emergencyNote: "If you need cross-department access in an emergency, ask your Department Head or CMO to grant an override. This is logged in the audit trail.",
  },

  nurse: {
    color: "from-pink-600 to-rose-600",
    icon: Users,
    headline: "Nurse",
    description: "Department-focused clinical access. You can view patient and bed status, document care, and mark medications administered. You cannot create or finalize encounters.",
    can: [
      "View patients in your assigned department",
      "View ICU/ER bed availability",
      "Mark medications as administered",
      "View staff schedules",
      "View encounter summaries (read-only)",
    ],
    cannot: [
      "Create or close encounters",
      "Add diagnoses",
      "Add charges or billing data",
      "Access financial or HR data",
      "Grant emergency overrides",
    ],
    workflows: [
      {
        title: "Check Patient Status",
        steps: [
          "show patients in ICU",
          "show encounter ENC-XXXX",
          "who is attending to P-1001",
        ],
      },
      {
        title: "Bed & Capacity Check",
        steps: [
          "how many ICU beds are available",
          "ICU bed status",
          "how many ventilators equipped",
        ],
      },
    ],
    keywords: [
      { category: "Patients", examples: ["show patients in ICU", "show my assigned patients", "who is attending to P-1001"] },
      { category: "Capacity", examples: ["how many ICU beds free", "ICU bed status", "how many ventilators available"] },
      { category: "Medications", examples: ["mark medication administered for P-1001"] },
    ],
    emergencyNote: "If you urgently need access to a patient outside your ward, contact your Department Head or Charge Nurse to request an emergency override.",
  },

  admin: {
    color: "from-amber-600 to-orange-600",
    icon: UserCog,
    headline: "Admin Staff",
    description: "Administrative backbone of the hospital. You finalize the financial lifecycle — generating invoices, submitting claims, and posting payments after doctors close encounters.",
    can: [
      "Add charges (CPT codes) to encounters",
      "Generate and finalize invoices",
      "Submit insurance claims",
      "Post payments against claims",
      "Add insurance policies for patients",
      "View all billing summaries",
      "View bed capacity and equipment inventory",
      "Update staff schedules",
    ],
    cannot: [
      "Create clinical encounters (Doctor only)",
      "Add diagnoses (Doctor only)",
      "Access patient medical records",
      "Approve budgets or hire staff",
    ],
    workflows: [
      {
        title: "Complete Revenue Cycle",
        steps: [
          "add insurance Aetna policy AET-001 for P-1001",
          "add charge 99213 $150 to ENC-[ID]",
          "add charge 71020 $200 to ENC-[ID]",
          "show billing for ENC-[ID]  ← verify total",
          "generate invoice for ENC-[ID]",
          "submit claim for ENC-[ID]",
          "post payment $350 to CLM-[ID]",
        ],
      },
      {
        title: "Check Insurance Coverage",
        steps: [
          "show insurance for P-1001",
          "If no policy: add insurance [Provider] policy [No] for P-1001",
          "Then: submit claim for ENC-[ID]",
        ],
      },
    ],
    keywords: [
      { category: "Billing", examples: ["add charge 99213 $150 to ENC-XXXX", "generate invoice for ENC-XXXX", "show billing for ENC-XXXX"] },
      { category: "Claims", examples: ["submit claim for ENC-XXXX", "post payment $200 to CLM-XXXX", "how many claims are pending"] },
      { category: "Insurance", examples: ["add insurance Aetna policy AET-001 for P-1001", "show insurance for P-1001"] },
      { category: "Operations", examples: ["show bed occupancy", "show equipment inventory", "show today's schedule"] },
    ],
  },

  receptionist: {
    color: "from-sky-600 to-blue-500",
    icon: Phone,
    headline: "Receptionist",
    description: "Front-desk operations — patient registration, encounter creation, and basic billing charges. You are the first point of contact for patients.",
    can: [
      "Register new patients",
      "Create new patient encounters (registration only)",
      "Add basic billing charges (CPT codes)",
      "View patient appointment schedules",
      "View bed availability",
      "Look up patient insurance policies",
    ],
    cannot: [
      "Add clinical diagnoses",
      "Access patient medical records",
      "Generate or submit invoices",
      "Post payments",
      "Access HR or financial management data",
      "Prescribe medications",
    ],
    workflows: [
      {
        title: "Register a New Patient",
        steps: [
          "Type: register new patient",
          "Provide: full name, date of birth, contact info",
          "System generates patient ID (e.g. P-XXXX)",
          "Note the ID for the clinical team",
        ],
      },
      {
        title: "Check-In a Patient",
        steps: [
          "create encounter for P-[ID]",
          "Set type to 'outpatient'",
          "Add chief complaint",
          "Notify the attending doctor",
        ],
      },
    ],
    keywords: [
      { category: "Patients", examples: ["show patient P-1001", "show today's appointments", "who is scheduled for today"] },
      { category: "Encounters", examples: ["create encounter for P-1001", "show encounter ENC-XXXX"] },
      { category: "Insurance", examples: ["show insurance for P-1001", "check coverage for P-1001"] },
    ],
  },

  billing_staff: {
    color: "from-green-600 to-emerald-600",
    icon: DollarSign,
    headline: "Billing Coordinator",
    description: "End-to-end revenue cycle management. You manage charges, claims, and patient financial interactions. You work closely with doctors and insurance providers.",
    can: [
      "Add and review charges (CPT codes) on encounters",
      "Generate and review invoices",
      "Submit insurance claims and track their status",
      "Add and update patient insurance policies",
      "View all billing data hospital-wide",
      "Request prior authorizations",
    ],
    cannot: [
      "Post final payments (Billing Manager only)",
      "Write off denied claims (Billing Manager only)",
      "Access patient medical/clinical records",
      "Create clinical encounters",
      "Access HR or staff salary data",
    ],
    workflows: [
      {
        title: "Process a Claim",
        steps: [
          "show insurance for P-[ID]  ← verify coverage",
          "show billing for ENC-[ID]  ← verify charges",
          "generate invoice for ENC-[ID]",
          "submit claim for ENC-[ID]",
          "Track status: how many claims are pending",
        ],
      },
      {
        title: "Add Insurance Policy",
        steps: [
          "add insurance [Provider] policy [Number] for P-[ID]",
          "Confirm: show insurance for P-[ID]",
        ],
      },
    ],
    keywords: [
      { category: "Billing", examples: ["add charge 99213 $150 to ENC-XXXX", "show billing for ENC-XXXX", "generate invoice for ENC-XXXX"] },
      { category: "Claims", examples: ["submit claim for ENC-XXXX", "how many claims are pending", "show denied claims"] },
      { category: "Insurance", examples: ["add insurance Aetna policy AET-001 for P-1001", "show insurance for P-1001"] },
      { category: "Reports", examples: ["show revenue this month", "how many paid invoices", "show outstanding balances"] },
    ],
  },

  billing_admin: {
    color: "from-teal-600 to-green-700",
    icon: CreditCard,
    headline: "Billing Manager",
    description: "Financial authority over the billing department. You approve write-offs, post payments, and manage claim denials. You have full billing visibility.",
    can: [
      "All Billing Coordinator permissions",
      "Post payments against claims",
      "Approve claim write-offs and adjustments",
      "Manage claim denials and appeals",
      "View and export financial reports",
      "Approve payment plans for patients",
    ],
    cannot: [
      "Access patient medical/clinical records",
      "Create clinical encounters or diagnoses",
      "Modify staff records or salaries",
      "Approve hospital budgets (Board only)",
    ],
    workflows: [
      {
        title: "Post a Payment",
        steps: [
          "submit claim for ENC-[ID]  ← if not already submitted",
          "post payment $[AMOUNT] to CLM-[ID]",
          "Confirm: show billing for ENC-[ID]",
        ],
      },
      {
        title: "Handle a Denied Claim",
        steps: [
          "show denied claims",
          "Review denial reason",
          "Correct and resubmit: submit claim for ENC-[ID]",
          "Or write off: approve write-off for CLM-[ID]",
        ],
      },
    ],
    keywords: [
      { category: "Payments", examples: ["post payment $200 to CLM-XXXX", "show payment history for CLM-XXXX"] },
      { category: "Claims", examples: ["show denied claims", "resubmit claim for ENC-XXXX", "how many claims pending"] },
      { category: "Reports", examples: ["show total revenue", "show outstanding balances", "show monthly billing summary"] },
    ],
  },

  billing_readonly: {
    color: "from-slate-600 to-gray-600",
    icon: FileText,
    headline: "Billing Auditor",
    description: "Read-only financial access for compliance and auditing. You can view all billing records but cannot create, modify, or submit any financial data.",
    can: [
      "View all invoices, claims, and payments",
      "View patient insurance policies",
      "View billing summaries and reports",
      "View charge codes and CPT details",
      "Export billing data for compliance reports",
    ],
    cannot: [
      "Create, modify, or submit claims",
      "Post or adjust payments",
      "Add or modify insurance policies",
      "Access patient clinical records",
      "Create encounters or diagnoses",
      "Modify any data in the system",
    ],
    workflows: [
      {
        title: "Audit Billing Records",
        steps: [
          "show billing for ENC-[ID]",
          "show all invoices this month",
          "show payment history for CLM-[ID]",
          "show denied claims",
        ],
      },
    ],
    keywords: [
      { category: "Invoices", examples: ["show billing for ENC-XXXX", "show all invoices", "show unpaid invoices"] },
      { category: "Claims", examples: ["show all claims", "show denied claims", "show pending claims"] },
      { category: "Reports", examples: ["show revenue this month", "show total paid claims", "show outstanding balances"] },
    ],
  },
};

// Map any unmapped role slug to the closest guide
const ROLE_GUIDE_MAP: Record<string, string> = {
  board: "board",
  cmo: "cmo",
  dept_head: "dept_head",
  doctor: "doctor",
  nurse: "nurse",
  admin: "admin",
  receptionist: "receptionist",
  billing_staff: "billing_staff",
  billing_admin: "billing_admin",
  billing_readonly: "billing_readonly",
};

// ─── Component ────────────────────────────────────────────────────────────────
export default function GuidePage() {
  const user = useAuthStore((s) => s.user);
  const rawRole = user?.role ?? "doctor";
  const guideKey = ROLE_GUIDE_MAP[rawRole] ?? "doctor";
  const guide = PERSONA_GUIDE[guideKey];
  const Icon = guide.icon;

  return (
    <div className="max-w-5xl mx-auto space-y-8 pb-12">
      {/* Header */}
      <div className={`rounded-2xl bg-gradient-to-r ${guide.color} p-6 text-white shadow-lg`}>
        <div className="flex items-center gap-4">
          <div className="h-14 w-14 rounded-xl bg-white/20 flex items-center justify-center">
            <Icon className="h-7 w-7 text-white" />
          </div>
          <div>
            <div className="flex items-center gap-2 mb-1">
              <BookOpen className="h-4 w-4 opacity-80" />
              <span className="text-sm opacity-80 font-medium">Role Guide</span>
            </div>
            <h1 className="text-2xl font-bold">{guide.headline}</h1>
            <p className="text-sm opacity-90 mt-1 max-w-2xl">{guide.description}</p>
          </div>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* What you CAN do */}
        <Card className="border-green-500/30 bg-green-500/5">
          <CardHeader className="pb-3">
            <CardTitle className="text-base flex items-center gap-2 text-green-600">
              <CheckCircle2 className="h-4 w-4" /> What You Can Do
            </CardTitle>
          </CardHeader>
          <CardContent>
            <ul className="space-y-2">
              {guide.can.map((item, i) => (
                <li key={i} className="flex items-start gap-2 text-sm">
                  <ChevronRight className="h-3.5 w-3.5 mt-0.5 text-green-500 shrink-0" />
                  <span>{item}</span>
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>

        {/* What you CANNOT do */}
        <Card className="border-red-500/30 bg-red-500/5">
          <CardHeader className="pb-3">
            <CardTitle className="text-base flex items-center gap-2 text-red-500">
              <XCircle className="h-4 w-4" /> What You Cannot Do
            </CardTitle>
          </CardHeader>
          <CardContent>
            <ul className="space-y-2">
              {guide.cannot.map((item, i) => (
                <li key={i} className="flex items-start gap-2 text-sm">
                  <XCircle className="h-3.5 w-3.5 mt-0.5 text-red-400 shrink-0" />
                  <span className="text-muted-foreground">{item}</span>
                </li>
              ))}
            </ul>
            {guide.emergencyNote && (
              <div className="mt-4 p-3 rounded-lg bg-amber-500/10 border border-amber-500/30 flex items-start gap-2">
                <AlertTriangle className="h-4 w-4 text-amber-500 shrink-0 mt-0.5" />
                <p className="text-xs text-amber-700 dark:text-amber-400">{guide.emergencyNote}</p>
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Workflows */}
      <div>
        <h2 className="text-lg font-semibold flex items-center gap-2 mb-4">
          <ClipboardList className="h-5 w-5 text-primary" /> Step-by-Step Workflows
        </h2>
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {guide.workflows.map((wf, i) => (
            <Card key={i} className="hover:border-primary/40 transition-colors">
              <CardHeader className="pb-2">
                <CardTitle className="text-sm font-semibold">{wf.title}</CardTitle>
              </CardHeader>
              <CardContent>
                <ol className="space-y-1.5">
                  {wf.steps.map((step, j) => (
                    <li key={j} className="flex items-start gap-2 text-xs">
                      <span className="shrink-0 h-4 w-4 rounded-full bg-primary/10 text-primary flex items-center justify-center text-[10px] font-bold mt-0.5">
                        {j + 1}
                      </span>
                      <span className={step.startsWith("→") || step.includes("←") ? "font-mono text-primary" : "text-muted-foreground"}>
                        {step}
                      </span>
                    </li>
                  ))}
                </ol>
              </CardContent>
            </Card>
          ))}
        </div>
      </div>

      {/* AI Chat Keywords */}
      <div>
        <h2 className="text-lg font-semibold flex items-center gap-2 mb-4">
          <MessageSquare className="h-5 w-5 text-primary" /> AI Chat Keywords & Examples
        </h2>
        <p className="text-sm text-muted-foreground mb-4">
          Type these prompts in the chat assistant to trigger the right action:
        </p>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {guide.keywords.map((group, i) => (
            <Card key={i}>
              <CardHeader className="pb-2">
                <CardTitle className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                  {group.category}
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-1.5">
                {group.examples.map((ex, j) => (
                  <div key={j} className="flex items-center gap-2 p-2 rounded-md bg-muted/50 hover:bg-muted transition-colors cursor-default">
                    <Zap className="h-3 w-3 text-primary shrink-0" />
                    <code className="text-xs">{ex}</code>
                  </div>
                ))}
              </CardContent>
            </Card>
          ))}
        </div>
      </div>

      {/* Footer */}
      <Card className="border-muted bg-muted/30">
        <CardContent className="pt-4 pb-4">
          <p className="text-xs text-muted-foreground text-center">
            Logged in as <strong>{user?.full_name}</strong> &mdash; Role:{" "}
            <Badge variant="outline" className="text-xs">{rawRole}</Badge>.{" "}
            This guide automatically updates based on your current role.
          </p>
        </CardContent>
      </Card>
    </div>
  );
}
