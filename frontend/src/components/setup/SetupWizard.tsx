"use client";

import { useState, useEffect } from "react";
import { useRouter } from "next/navigation";
import {
  HeartPulse, LogIn, Eye, EyeOff, Loader2, ArrowRight,
  CheckCircle2, Users, Database, Building2, Sparkles, Globe,
  ShieldCheck, KeyRound
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { SetupProgressBar } from "./SetupProgressBar";
import { DeptBuilder } from "./DeptBuilder";
import { CsvUploadPanel } from "./CsvUploadPanel";
import { StaffBuilder } from "./StaffBuilder";
import { configService } from "@/services/config.service";
import { authService } from "@/services/auth.service";
import { useSetupStore, type SetupPhase } from "@/store/setup-store";
import { useAuthStore } from "@/store/auth-store";
import type { Department } from "@/services/config.service";

// ── Board Login sub-panel ─────────────────────────────────────────────────────
function BoardLoginPanel({
  boardEmail,
  onLogin,
}: {
  boardEmail: string | null;
  onLogin: (token: string) => void;
}) {
  const [email, setEmail] = useState(boardEmail ?? "board@hospital.com");
  const [password, setPassword] = useState("Board@1234");
  const [showPass, setShowPass] = useState(false);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const { login } = useAuthStore();

  const submit = async () => {
    if (!email || !password) return;
    setLoading(true);
    setError("");
    try {
      const res = await authService.login({ email, password });
      login(res.user, res.access_token);
      onLogin(res.access_token);
    } catch {
      setError("Invalid credentials. Use the credentials shown above.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-4">
      {/* Credentials card */}
      <div className="rounded-xl border border-primary/30 bg-primary/5 p-4 space-y-2">
        <div className="flex items-center gap-2 text-primary">
          <Sparkles className="h-4 w-4" />
          <p className="text-sm font-semibold">Your Board Credentials</p>
        </div>
        <div className="space-y-1 font-mono text-xs bg-background/80 rounded-lg p-3 border border-border/60">
          <p><span className="text-muted-foreground">Email:    </span><span className="text-foreground font-medium">{boardEmail ?? "board@hospital.com"}</span></p>
          <p><span className="text-muted-foreground">Password: </span><span className="text-foreground font-medium">Board@1234</span></p>
        </div>
        <p className="text-[10px] text-muted-foreground">
          ⚠️ Please change your password after completing the initial setup.
        </p>
      </div>

      {/* Login form */}
      <div className="space-y-3">
        <div>
          <label className="text-xs font-medium text-muted-foreground">Email</label>
          <input
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            className="mt-1 w-full rounded-lg border border-border bg-background px-3 py-2 text-sm outline-none focus:ring-2 focus:ring-primary/40"
          />
        </div>
        <div>
          <label className="text-xs font-medium text-muted-foreground">Password</label>
          <div className="mt-1 relative">
            <input
              type={showPass ? "text" : "password"}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && submit()}
              className="w-full rounded-lg border border-border bg-background px-3 py-2 pr-10 text-sm outline-none focus:ring-2 focus:ring-primary/40"
            />
            <button
              type="button"
              onClick={() => setShowPass((v) => !v)}
              className="absolute right-3 top-2.5 text-muted-foreground"
            >
              {showPass ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
            </button>
          </div>
        </div>
        {error && <p className="text-xs text-destructive">{error}</p>}
        <Button className="w-full gap-2" onClick={submit} disabled={loading}>
          {loading ? <Loader2 className="h-4 w-4 animate-spin" /> : <LogIn className="h-4 w-4" />}
          Sign In as Board
        </Button>
      </div>
    </div>
  );
}

// ── Board Password Change Panel ───────────────────────────────────────────────
function BoardPasswordChangePanel({ token, onChanged }: { token: string; onChanged: () => void }) {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [show, setShow] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  /** Safely extract a human-readable string from any FastAPI error shape */
  const extractErrorMsg = (e: unknown): string => {
    const detail = (e as { response?: { data?: { detail?: unknown } } })
      ?.response?.data?.detail;
    if (!detail) return "Password change failed. Check your current password.";
    // Plain string error
    if (typeof detail === "string") return detail;
    // Password strength dict: {message, unmet_rules}
    if (typeof detail === "object" && !Array.isArray(detail) && detail !== null) {
      const d = detail as Record<string, unknown>;
      if (d.message) {
        const rules = Array.isArray(d.unmet_rules) ? ` (${(d.unmet_rules as string[]).join(", ")})` : "";
        return `${d.message}${rules}`;
      }
      return JSON.stringify(detail);
    }
    // Pydantic v2 validation array: [{type, loc, msg, input}]
    if (Array.isArray(detail)) {
      return detail
        .map((d) => (typeof d === "object" && d !== null && "msg" in d ? String((d as {msg: unknown}).msg) : JSON.stringify(d)))
        .join("; ");
    }
    return String(detail);
  };

  const handleChange = async () => {
    setError("");
    if (!current || !next || !confirm) { setError("All fields are required."); return; }
    if (next.length < 8) { setError("New password must be at least 8 characters."); return; }
    if (next !== confirm) { setError("Passwords do not match."); return; }
    if (next === "Board@1234") { setError("Please choose a different password from the default."); return; }
    setLoading(true);
    try {
      await authService.changePassword({ current_password: current, new_password: next }, token);
      await configService.confirmPasswordChanged(token);
      onChanged();
    } catch (e: unknown) {
      setError(extractErrorMsg(e));
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-5">
      <div className="rounded-xl border border-amber-500/30 bg-amber-500/5 p-4 space-y-1">
        <p className="text-sm font-semibold text-amber-600 flex items-center gap-2">
          <ShieldCheck className="h-4 w-4" /> Default Password Active
        </p>
        <p className="text-xs text-muted-foreground">
          Your current password is the system default. Set a strong password before configuring your hospital.
        </p>
      </div>
      <div className="space-y-3">
        {[
          { label: "Current Password (Board@1234)", val: current, set: setCurrent },
          { label: "New Password", val: next, set: setNext },
          { label: "Confirm New Password", val: confirm, set: setConfirm },
        ].map(({ label, val, set }) => (
          <div key={label}>
            <label className="text-xs font-medium text-muted-foreground">{label}</label>
            <input
              type={show ? "text" : "password"}
              value={val}
              onChange={(e) => set(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && handleChange()}
              className="mt-1 w-full rounded-lg border border-border bg-background px-3 py-2 text-sm outline-none focus:ring-2 focus:ring-primary/40"
            />
          </div>
        ))}
        <button type="button" onClick={() => setShow((v) => !v)} className="text-xs text-muted-foreground flex items-center gap-1">
          {show ? <EyeOff className="h-3 w-3" /> : <Eye className="h-3 w-3" />} {show ? "Hide" : "Show"} passwords
        </button>
        {error && <p className="text-xs text-destructive">{error}</p>}
        <Button className="w-full gap-2" onClick={handleChange} disabled={loading}>
          {loading ? <Loader2 className="h-4 w-4 animate-spin" /> : <KeyRound className="h-4 w-4" />}
          Change Password & Continue
        </Button>
      </div>
    </div>
  );
}

// ── Hospital Name Setup Panel ─────────────────────────────────────────────────
function HospitalSetupPanel({
  token,
  onSaved,
}: {
  token: string;
  onSaved: (name: string, domain: string) => void;
}) {
  const [name, setName] = useState("");
  const [domain, setDomain] = useState("");
  const [autoFilled, setAutoFilled] = useState(false);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  // Auto-suggest domain from name
  const handleNameChange = (v: string) => {
    setName(v);
    if (!autoFilled || domain === "") {
      const slug = v.toLowerCase().replace(/\s+/g, "").replace(/[^a-z0-9]/g, "");
      setDomain(slug ? `${slug}.com` : "");
      setAutoFilled(false);
    }
  };

  const handleSave = async () => {
    setError("");
    if (!name.trim()) { setError("Hospital name is required."); return; }
    if (!domain.trim() || !domain.includes(".")) {
      setError("Please enter a valid domain (e.g. aiims.gov.in or myhospital.com).");
      return;
    }
    setLoading(true);
    try {
      await configService.setHospital(name.trim(), domain.trim().toLowerCase(), token);
      onSaved(name.trim(), domain.trim().toLowerCase());
    } catch (e: unknown) {
      const msg = (e as { response?: { data?: { detail?: string } } })?.response?.data?.detail;
      setError(msg ?? "Failed to save hospital info. Try again.");
    } finally {
      setLoading(false);
    }
  };

  const emailPreview = name
    ? `${name.toLowerCase().replace(/\s+/g, "").replace(/[^a-z0-9]/g, "")}doctor@${domain || "yourdomain.com"}`
    : "staffname@yourdomain.com";

  return (
    <div className="space-y-5">
      <div className="rounded-xl border border-primary/20 bg-primary/5 p-4 space-y-1">
        <p className="text-sm font-semibold text-primary flex items-center gap-2">
          <Globe className="h-4 w-4" /> Hospital Identity
        </p>
        <p className="text-xs text-muted-foreground">
          This sets the branded login email for all staff accounts.
          e.g. <span className="font-mono">rajathkumar@aiims.gov.in</span>
        </p>
      </div>

      <div className="space-y-4">
        <div>
          <label className="text-xs font-medium text-muted-foreground">Hospital Name</label>
          <input
            value={name}
            onChange={(e) => handleNameChange(e.target.value)}
            placeholder="e.g. AIIMS, City General Hospital"
            className="mt-1 w-full rounded-lg border border-border bg-background px-3 py-2 text-sm outline-none focus:ring-2 focus:ring-primary/40"
          />
        </div>
        <div>
          <label className="text-xs font-medium text-muted-foreground">
            Email Domain
            <span className="ml-1 text-muted-foreground/60">(staff login emails will use this)</span>
          </label>
          <div className="mt-1 relative">
            <span className="absolute left-3 top-2.5 text-xs text-muted-foreground">@</span>
            <input
              value={domain}
              onChange={(e) => { setDomain(e.target.value); setAutoFilled(true); }}
              placeholder="aiims.gov.in"
              className="w-full rounded-lg border border-border bg-background pl-7 pr-3 py-2 text-sm font-mono outline-none focus:ring-2 focus:ring-primary/40"
            />
          </div>
        </div>

        {/* Live preview */}
        <div className="rounded-lg bg-muted/40 border border-border/60 p-3 space-y-1">
          <p className="text-[10px] font-medium text-muted-foreground uppercase tracking-wide">Login email preview</p>
          <p className="text-sm font-mono text-primary">{emailPreview}</p>
          <p className="text-[10px] text-muted-foreground">All staff login emails will follow this pattern</p>
        </div>

        {error && <p className="text-xs text-destructive">{error}</p>}

        <Button className="w-full gap-2" onClick={handleSave} disabled={loading}>
          {loading ? <Loader2 className="h-4 w-4 animate-spin" /> : <ArrowRight className="h-4 w-4" />}
          Save & Continue to Departments
        </Button>
      </div>
    </div>
  );
}

// ── Role-setup panel ──────────────────────────────────────────────────────────
function RoleSetupPanel({
  token,
  onFinalize,
}: {
  token: string;
  onFinalize: () => void;
}) {
  const [isLoading, setIsLoading] = useState(false);

  const handleFinalize = async () => {
    setIsLoading(true);
    try {
      await configService.finalizeSetup(token);
      onFinalize();
    } catch {
      setIsLoading(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="rounded-xl border border-border/60 bg-muted/20 p-4 space-y-3">
        <div className="flex items-center gap-2">
          <Users className="h-5 w-5 text-primary" />
          <p className="text-sm font-semibold">Create Staff via HR Agent</p>
        </div>
        <p className="text-xs text-muted-foreground leading-relaxed">
          Use the main chat interface to create staff accounts for each department.
          The HR Agent will guide you through setting up each employee's role,
          department, and access permissions.
        </p>
        <div className="rounded-lg bg-background border border-border/60 p-3 space-y-1.5">
          <p className="text-xs font-medium">Example HR Agent commands:</p>
          <ul className="space-y-1">
            {[
              "Create a new doctor for ICU department",
              "Add an ICU Head with full department access",
              "Hire 3 nurses for the Emergency Room",
              "Create a Pharmacy department head",
            ].map((cmd) => (
              <li key={cmd} className="text-[11px] text-muted-foreground flex items-start gap-1.5">
                <ArrowRight className="h-3 w-3 mt-0.5 shrink-0 text-primary" />
                {cmd}
              </li>
            ))}
          </ul>
        </div>
      </div>

      <StaffBuilder token={token} />

      <div className="rounded-xl border border-border/60 bg-muted/20 p-4">
        <p className="text-xs text-muted-foreground">
          Once you've created the staff roles you need, click the button below
          to complete setup and launch the system in operational mode.
        </p>
      </div>

      <Button className="w-full gap-2" onClick={handleFinalize} disabled={isLoading}>
        {isLoading ? (
          <Loader2 className="h-4 w-4 animate-spin" />
        ) : (
          <CheckCircle2 className="h-4 w-4" />
        )}
        Complete Setup & Launch System
      </Button>
    </div>
  );
}

// ── Main SetupWizard ──────────────────────────────────────────────────────────
export function SetupWizard({ initialPhase }: { initialPhase: SetupPhase }) {
  const router = useRouter();
  const { setConfigStatus, setPhase, setDepartments, setIsConfigured } = useSetupStore();
  const [phase, setLocalPhase] = useState<SetupPhase>(initialPhase);
  const [token, setToken] = useState<string | null>(null);
  const [departments, setLocalDepts] = useState<Department[]>([]);
  const [boardEmail, setBoardEmail] = useState<string | null>(null);
  const [boardPassword, setBoardPassword] = useState<string | null>(null);
  const [isTransitioning, setIsTransitioning] = useState(false);
  const [hospitalSaved, setHospitalSaved] = useState(false);
  const [hospitalName, setHospitalName] = useState("");
  const [mustChangePassword, setMustChangePassword] = useState(false);
  const [passwordChanged, setPasswordChanged] = useState(false);
  const [isBootstrapping, setIsBootstrapping] = useState(false);
  const [bootstrapError, setBootstrapError] = useState<string | null>(null);

  // On mount: fetch status, then auto-bootstrap if needed
  useEffect(() => {
    const init = async () => {
      let currentPhase = initialPhase;
      try {
        const status = await configService.getStatus();
        setConfigStatus(status);
        currentPhase = status.phase;
        setLocalPhase(status.phase);
        setLocalDepts(status.departments ?? []);
        if (status.board_email) setBoardEmail(status.board_email);
        if (status.hospital_name) {
          setHospitalSaved(true);
          setHospitalName(status.hospital_name);
        }
      } catch {
        // Tables missing or backend unreachable — assume bootstrap needed
        currentPhase = "bootstrap";
      }

      // Auto-trigger bootstrap if still in bootstrap phase
      if (currentPhase === "bootstrap") {
        setIsBootstrapping(true);
        try {
          const result = await configService.triggerBootstrap();
          setBoardEmail(result.board_email ?? "board@hospital.com");
          setBoardPassword(result.board_password ?? "Board@1234");
          setLocalPhase("dept_setup");
        } catch (err: unknown) {
          const msg = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail;
          setBootstrapError(msg ?? "Bootstrap failed. Please refresh the page and try again.");
        } finally {
          setIsBootstrapping(false);
        }
      }
    };
    init();
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleLogin = async (tok: string) => {
    setToken(tok);
    if (phase === "bootstrap") {
      setLocalPhase("dept_setup");
    }
    try {
      const fresh = await configService.getStatus();
      setLocalDepts(fresh.departments ?? []);
      if (fresh.hospital_name) {
        setHospitalSaved(true);
        setHospitalName(fresh.hospital_name);
      }
      if (phase === "bootstrap" && fresh.phase !== "bootstrap") {
        // keep dept_setup that we just set
      } else if (fresh.phase !== "bootstrap") {
        setLocalPhase(fresh.phase);
      }
      // Check if board password was already changed
      const configRow = (fresh as unknown as { board_password_changed?: boolean });
      if (!configRow.board_password_changed) {
        setMustChangePassword(true);
      } else {
        setPasswordChanged(true);
      }
    } catch {
      // Proceed with whatever state we have
      setMustChangePassword(true); // default to requiring change
    }
  };

  const handleHospitalSaved = (name: string, domain: string) => {
    setHospitalSaved(true);
    setHospitalName(name);
    // update store
    setConfigStatus({
      is_configured: false,
      phase,
      hospital_name: name,
      hospital_domain: domain,
      departments,
    });
  };

  const handleFinalizeDepts = async () => {
    if (!token) return;
    setIsTransitioning(true);
    try {
      await configService.finalizeDepartments(token);
      // Re-fetch the full status to get the authoritative department list from DB
      const fresh = await configService.getStatus();
      setLocalDepts(fresh.departments ?? []);
      setLocalPhase("data_import");
      setPhase("data_import");
    } finally {
      setIsTransitioning(false);
    }
  };

  const handleDeptsUpdated = (depts: Department[]) => {
    setLocalDepts(depts);
    setDepartments(depts);
  };

  const handleSetupComplete = () => {
    setIsConfigured(true);
    setIsTransitioning(true);
    // Short delay so user sees success state
    setTimeout(() => router.replace("/dashboard"), 1500);
  };

  // Phase display label
  const phaseLabel: Record<SetupPhase, string> = {
    bootstrap:   "System Initialization",
    dept_setup:  hospitalSaved ? "Department Setup" : "Hospital Identity",
    data_import: "Data Import",
    role_setup:  "Staff & Roles",
    complete:    "Complete",
  };

  return (
    <div className="min-h-screen bg-background flex flex-col">
      {/* Ambient background */}
      <div className="fixed inset-0 -z-10 pointer-events-none">
        <div className="absolute -top-40 -left-40 h-[600px] w-[600px] rounded-full bg-primary/6 blur-[150px]" />
        <div className="absolute -bottom-40 -right-40 h-[500px] w-[500px] rounded-full bg-chart-2/6 blur-[120px]" />
      </div>

      {/* Header */}
      <header className="flex items-center justify-between px-6 py-4 border-b border-border/50 bg-background/80 backdrop-blur-md">
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-primary/10">
            <HeartPulse className="h-5 w-5 text-primary" />
          </div>
          <div>
            <p className="font-bold text-sm">Agentic Clinical OS</p>
            <p className="text-[10px] text-muted-foreground">First-Time Hospital Setup</p>
          </div>
        </div>
        <Badge variant="outline" className="text-xs gap-1.5">
          <Sparkles className="h-3 w-3 text-primary" />
          {phaseLabel[phase]}
        </Badge>
      </header>

      {/* Main content */}
      <main className="flex-1 flex items-start justify-center px-4 py-8">
        <div className="w-full max-w-2xl space-y-6">

          {/* Progress bar */}
          <div className="rounded-2xl border border-border/60 bg-card/80 backdrop-blur-sm p-6">
            <div className="mb-1">
              <h1 className="text-lg font-bold">Hospital Setup Wizard</h1>
              <p className="text-xs text-muted-foreground">
                Complete each phase to configure your hospital's AI clinical system
              </p>
            </div>
            <div className="mt-5">
              <SetupProgressBar currentPhase={phase} />
            </div>
          </div>

          {/* Phase content */}
          <div className="rounded-2xl border border-border/60 bg-card/80 backdrop-blur-sm p-6 space-y-4">

          {/* BOOTSTRAPPING: show spinner while creating board account */}
            {isBootstrapping && (
              <div className="flex flex-col items-center gap-4 py-8">
                <div className="h-12 w-12 rounded-2xl bg-primary/10 flex items-center justify-center">
                  <Sparkles className="h-6 w-6 text-primary animate-pulse" />
                </div>
                <Loader2 className="h-6 w-6 animate-spin text-muted-foreground" />
                <div className="text-center">
                  <p className="text-sm font-medium">Initializing hospital system…</p>
                  <p className="text-xs text-muted-foreground mt-1">Creating Board administrator account</p>
                </div>
              </div>
            )}

            {/* BOOTSTRAP ERROR */}
            {bootstrapError && !isBootstrapping && (
              <div className="rounded-xl border border-destructive/30 bg-destructive/5 p-4 space-y-2">
                <p className="text-sm font-semibold text-destructive">Initialization Failed</p>
                <p className="text-xs text-muted-foreground">{bootstrapError}</p>
                <Button size="sm" variant="outline" onClick={() => window.location.reload()}>Retry</Button>
              </div>
            )}

            {/* PHASE: login gate — show when not bootstrapping and user not yet logged in */}
            {!isBootstrapping && !bootstrapError && !token && phase !== "complete" && (
              <>
                <div className="space-y-1">
                  <h2 className="text-base font-semibold flex items-center gap-2">
                    <LogIn className="h-4 w-4 text-primary" />
                    Board Administrator Sign-In
                  </h2>
                  <p className="text-xs text-muted-foreground">
                    {phase === "dept_setup" && boardPassword
                      ? "System initialized. Sign in with the credentials below to begin configuring your hospital."
                      : `Setup is at the ${phase.replace("_", " ")} phase. Sign in to continue.`}
                  </p>
                </div>
                {/* Show auto-generated credentials after bootstrap */}
                {boardEmail && boardPassword && (
                  <div className="rounded-xl border border-primary/20 bg-primary/5 p-4 space-y-2">
                    <p className="text-xs font-semibold text-primary flex items-center gap-1.5">
                      <ShieldCheck className="h-3.5 w-3.5" /> Auto-generated Board Credentials
                    </p>
                    <div className="grid grid-cols-2 gap-2 text-xs">
                      <div>
                        <span className="text-muted-foreground">Email:</span>
                        <code className="ml-1 font-mono text-foreground">{boardEmail}</code>
                      </div>
                      <div>
                        <span className="text-muted-foreground">Password:</span>
                        <code className="ml-1 font-mono text-foreground">{boardPassword}</code>
                      </div>
                    </div>
                    <p className="text-[10px] text-amber-600">⚠ You will be required to change this password after login.</p>
                  </div>
                )}
                <BoardLoginPanel boardEmail={boardEmail} onLogin={handleLogin} />
              </>
            )}

            {/* PHASE: dept_setup — password change gate (enforced before anything else) */}
            {phase === "dept_setup" && token && mustChangePassword && !passwordChanged && (
              <>
                <div className="space-y-1">
                  <h2 className="text-base font-semibold flex items-center gap-2">
                    <ShieldCheck className="h-4 w-4 text-amber-500" />
                    Secure Your Board Account
                  </h2>
                  <p className="text-xs text-muted-foreground">
                    Change the default password before configuring your hospital system.
                  </p>
                </div>
                <BoardPasswordChangePanel
                  token={token}
                  onChanged={() => { setMustChangePassword(false); setPasswordChanged(true); }}
                />
              </>
            )}

            {/* PHASE: dept_setup — hospital name step (after password is changed) */}
            {phase === "dept_setup" && token && !mustChangePassword && !hospitalSaved && (
              <>
                <div className="space-y-1">
                  <h2 className="text-base font-semibold flex items-center gap-2">
                    <Globe className="h-4 w-4 text-primary" />
                    Set Hospital Name &amp; Email Domain
                  </h2>
                  <p className="text-xs text-muted-foreground">
                    This branding will appear across all dashboards and be used to generate staff login emails.
                  </p>
                </div>
                <HospitalSetupPanel token={token} onSaved={handleHospitalSaved} />
              </>
            )}

            {/* PHASE: dept_setup — department builder (after password + hospital name) */}
            {phase === "dept_setup" && token && !mustChangePassword && hospitalSaved && (
              <>
                <div className="space-y-1">
                  <h2 className="text-base font-semibold flex items-center gap-2">
                    <Building2 className="h-4 w-4 text-primary" />
                    Configure Hospital Departments
                  </h2>
                  <p className="text-xs text-muted-foreground">
                    Describe your hospital and every department will get its own AI agent, data tables, and dashboard.
                  </p>
                </div>
                <DeptBuilder
                  token={token}
                  departments={departments}
                  onDeptsUpdated={handleDeptsUpdated}
                  onFinalize={handleFinalizeDepts}
                />
              </>
            )}

            {/* PHASE: data_import */}
            {phase === "data_import" && token && (
              <>
                <div className="space-y-1">
                  <h2 className="text-base font-semibold flex items-center gap-2">
                    <Database className="h-4 w-4 text-primary" />
                    Import Existing Department Data
                  </h2>
                  <p className="text-xs text-muted-foreground">
                    Upload CSV files containing your hospital's existing data. Each CSV becomes a
                    queryable table accessible to that department's AI agent.
                  </p>
                </div>
                <CsvUploadPanel departments={departments} token={token} />
                <div className="pt-2 border-t border-border/50">
                  <Button
                    variant="outline"
                    className="w-full gap-2"
                    onClick={() => {
                      setLocalPhase("role_setup");
                      setPhase("role_setup");
                    }}
                    disabled={isTransitioning}
                  >
                    <ArrowRight className="h-4 w-4" />
                    Skip / Continue to Staff Setup
                  </Button>
                </div>
              </>
            )}

            {/* PHASE: role_setup */}
            {phase === "role_setup" && token && (
              <>
                <div className="space-y-1">
                  <h2 className="text-base font-semibold flex items-center gap-2">
                    <Users className="h-4 w-4 text-primary" />
                    Create Staff & Roles
                  </h2>
                  <p className="text-xs text-muted-foreground">
                    Use the HR Agent to onboard staff. Head to the chat interface, then return here to finalize.
                  </p>
                </div>
                <RoleSetupPanel token={token} onFinalize={handleSetupComplete} />
              </>
            )}

            {/* PHASE: complete */}
            {phase === "complete" && (
              <div className="flex flex-col items-center gap-4 py-6 text-center">
                <div className="h-16 w-16 rounded-full bg-green-500/10 flex items-center justify-center">
                  <CheckCircle2 className="h-8 w-8 text-green-500" />
                </div>
                <div>
                  <h2 className="text-lg font-bold">Setup Complete!</h2>
                  <p className="text-sm text-muted-foreground mt-1">
                    Your hospital AI system is now operational. Redirecting to dashboard…
                  </p>
                </div>
                <Loader2 className="h-5 w-5 animate-spin text-muted-foreground" />
              </div>
            )}
          </div>

          {/* Footer note */}
          <p className="text-center text-[10px] text-muted-foreground">
            Agentic Clinical OS · Hospital Configuration · AI-Orchestrated Autonomous Clinical Workflow System
          </p>
        </div>
      </main>
    </div>
  );
}
