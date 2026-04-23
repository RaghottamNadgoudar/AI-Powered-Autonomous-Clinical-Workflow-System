"use client";

import { useState, useEffect } from "react";
import { useRouter } from "next/navigation";
import {
  HeartPulse, LogIn, Eye, EyeOff, Loader2, ArrowRight,
  CheckCircle2, Users, Database, Building2, Sparkles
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
  const [isTransitioning, setIsTransitioning] = useState(false);

  // Fetch full status on mount
  useEffect(() => {
    configService.getStatus().then((status) => {
      setConfigStatus(status);
      setLocalPhase(status.phase);
      setLocalDepts(status.departments ?? []);
      setBoardEmail(status.board_email ?? null);
    });
  }, [setConfigStatus]);

  const handleLogin = async (tok: string) => {
    setToken(tok);
    // Only advance to dept_setup if we're still at the initial bootstrap phase.
    // For data_import, role_setup, etc., preserve the phase from the DB.
    if (phase === "bootstrap") {
      setLocalPhase("dept_setup");
    }
    // Re-fetch status after login to get the latest departments from the DB.
    // This prevents an empty dropdown if the initial mount fetch was stale.
    try {
      const fresh = await configService.getStatus();
      setLocalDepts(fresh.departments ?? []);
      // If the DB says we're at a later phase, respect it
      if (phase === "bootstrap" && fresh.phase !== "bootstrap") {
        // keep dept_setup that we just set
      } else if (fresh.phase !== "bootstrap") {
        setLocalPhase(fresh.phase);
      }
    } catch {
      // Ignore — proceed with whatever state we have
    }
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
    dept_setup:  "Department Setup",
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

            {/* PHASE: login gate — show whenever user is not authenticated, regardless of phase */}
            {!token && phase !== "complete" && (
              <>
                <div className="space-y-1">
                  <h2 className="text-base font-semibold flex items-center gap-2">
                    <LogIn className="h-4 w-4 text-primary" />
                    Board Administrator Sign-In
                  </h2>
                  <p className="text-xs text-muted-foreground">
                    {phase === "bootstrap"
                      ? "Your Board account was created automatically. Sign in to begin setting up departments."
                      : `Setup is at the ${phase.replace("_", " ")} phase. Sign in to continue.`}
                  </p>
                </div>
                <BoardLoginPanel boardEmail={boardEmail} onLogin={handleLogin} />
              </>
            )}

            {/* PHASE: dept_setup (logged in) */}
            {phase === "dept_setup" && token && (
              <>
                <div className="space-y-1">
                  <h2 className="text-base font-semibold flex items-center gap-2">
                    <Building2 className="h-4 w-4 text-primary" />
                    Define Hospital Departments
                  </h2>
                  <p className="text-xs text-muted-foreground">
                    Tell the AI which departments your hospital operates. Both standard and custom departments are supported.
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
