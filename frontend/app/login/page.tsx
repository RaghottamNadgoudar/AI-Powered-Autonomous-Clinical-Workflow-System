"use client";
import { useState, useEffect } from "react";
import { useRouter } from "next/navigation";
import { useAuthStore } from "@/lib/store";
import { authAPI } from "@/lib/api";
import { getRoleLabel } from "@/lib/utils";
import type { HospitalRole } from "@/types";

const DEMO_ACCOUNTS: { email: string; password: string; role: HospitalRole; label: string }[] = [
  { email: "cmo@hospital.com",      password: "CMO@1234",      role: "cmo",       label: "Chief Medical Officer" },
  { email: "doctor@hospital.com",   password: "Doctor@1234",   role: "doctor",    label: "ICU Doctor" },
  { email: "nurse@hospital.com",    password: "Nurse@1234",    role: "nurse",     label: "ICU Nurse" },
  { email: "icu.head@hospital.com", password: "ICUHead@1234",  role: "dept_head", label: "ICU Department Head" },
  { email: "admin@hospital.com",    password: "Admin@1234",    role: "admin",     label: "Admin Staff" },
  { email: "board@hospital.com",    password: "Board@1234",    role: "board",     label: "Board Director" },
];

const ROLE_ICONS: Record<string, string> = {
  cmo: "🏥", doctor: "👨‍⚕️", nurse: "👩‍⚕️", dept_head: "🔬", admin: "📋", board: "🏛️",
};

export default function LoginPage() {
  const router = useRouter();
  const { login, isAuthenticated, hydrate } = useAuthStore();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    hydrate();
  }, []);

  useEffect(() => {
    if (isAuthenticated) router.replace("/dashboard");
  }, [isAuthenticated]);

  async function handleLogin(e: React.FormEvent) {
    e.preventDefault();
    setLoading(true);
    setError("");
    try {
      const res = await authAPI.login(email, password);
      login(res.data.access_token, res.data.user);
      router.push("/dashboard");
    } catch (err: unknown) {
      const msg = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail;
      setError(msg || "Login failed. Check your credentials.");
    } finally {
      setLoading(false);
    }
  }

  function fillDemo(acc: typeof DEMO_ACCOUNTS[0]) {
    setEmail(acc.email);
    setPassword(acc.password);
    setError("");
  }

  return (
    <div className="min-h-screen bg-gradient-to-br from-navy-900 via-navy-800 to-slate-900 flex">
      {/* Left Branding Panel */}
      <div className="hidden lg:flex flex-col justify-between w-[480px] p-12 bg-navy-900/80 border-r border-white/10">
        <div>
          <div className="flex items-center gap-3 mb-12">
            <div className="w-10 h-10 rounded-lg bg-blue-600 flex items-center justify-center text-white font-bold text-lg">C</div>
            <span className="text-white font-bold text-xl tracking-tight">ClinicalOS</span>
          </div>
          <h1 className="text-3xl font-bold text-white leading-snug mb-4">
            Agentic AI-Orchestrated<br />Clinical Workflow System
          </h1>
          <p className="text-slate-400 text-sm leading-relaxed mb-10">
            Autonomous hospital operations powered by dual-model AI routing.
            DeepSeek-R1 handles complex clinical reasoning while Gemini Flash manages
            high-volume routine tasks — cutting AI costs by 60-80%.
          </p>
          <div className="space-y-3">
            {[
              { icon: "🤖", label: "Dual-model AI routing (DeepSeek-R1 + Gemini Flash)" },
              { icon: "🏥", label: "ICU bed management & ventilator allocation" },
              { icon: "⚡", label: "Real-time escalation alerts to CMO" },
              { icon: "🔒", label: "Zero-trust RBAC with immutable audit trail" },
              { icon: "📊", label: "Live KPI dashboards across all departments" },
            ].map((f) => (
              <div key={f.label} className="flex items-center gap-3 text-sm text-slate-300">
                <span className="text-lg">{f.icon}</span>
                <span>{f.label}</span>
              </div>
            ))}
          </div>
        </div>
        <div className="text-slate-600 text-xs">
          © 2026 Unisys — Phase 1 POC · Confidential
        </div>
      </div>

      {/* Right Login Panel */}
      <div className="flex-1 flex items-center justify-center p-6">
        <div className="w-full max-w-md">
          {/* Mobile logo */}
          <div className="lg:hidden flex items-center gap-3 mb-8">
            <div className="w-8 h-8 rounded-lg bg-blue-600 flex items-center justify-center text-white font-bold">C</div>
            <span className="text-white font-bold text-lg">ClinicalOS</span>
          </div>

          <div className="bg-white rounded-2xl shadow-2xl p-8">
            <div className="mb-6">
              <h2 className="text-2xl font-bold text-slate-900">Sign in to your portal</h2>
              <p className="text-slate-500 text-sm mt-1">Hospital credentials required</p>
            </div>

            {error && (
              <div className="mb-4 bg-red-50 border border-red-200 text-red-700 text-sm rounded-lg px-4 py-3 flex items-center gap-2">
                <span>⚠️</span> {error}
              </div>
            )}

            <form onSubmit={handleLogin} className="space-y-4">
              <div>
                <label className="block text-sm font-medium text-slate-700 mb-1.5">Email / Hospital ID</label>
                <input
                  type="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  required
                  placeholder="your.name@hospital.com"
                  className="w-full px-3.5 py-2.5 rounded-lg border border-slate-300 focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-transparent text-sm transition"
                />
              </div>
              <div>
                <label className="block text-sm font-medium text-slate-700 mb-1.5">Password</label>
                <input
                  type="password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  required
                  placeholder="••••••••"
                  className="w-full px-3.5 py-2.5 rounded-lg border border-slate-300 focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-transparent text-sm transition"
                />
              </div>
              <button
                type="submit"
                disabled={loading}
                className="w-full bg-blue-600 hover:bg-blue-700 disabled:bg-blue-400 text-white font-semibold py-2.5 rounded-lg transition-colors text-sm mt-2 flex items-center justify-center gap-2"
              >
                {loading ? (
                  <><span className="w-4 h-4 border-2 border-white border-t-transparent rounded-full animate-spin" /> Authenticating…</>
                ) : "Sign In"}
              </button>
            </form>

            {/* Demo Quick Login */}
            <div className="mt-6 pt-6 border-t border-slate-100">
              <p className="text-xs font-semibold text-slate-500 uppercase tracking-wider mb-3">
                Quick Login — Demo Accounts
              </p>
              <div className="grid grid-cols-2 gap-2">
                {DEMO_ACCOUNTS.map((acc) => (
                  <button
                    key={acc.email}
                    onClick={() => fillDemo(acc)}
                    className="flex items-center gap-2 px-3 py-2 rounded-lg border border-slate-200 hover:border-blue-300 hover:bg-blue-50 transition text-left text-xs"
                  >
                    <span className="text-base">{ROLE_ICONS[acc.role]}</span>
                    <div>
                      <div className="font-medium text-slate-800 truncate">{acc.label}</div>
                      <div className="text-slate-400 text-[10px]">{acc.role}</div>
                    </div>
                  </button>
                ))}
              </div>
              <p className="text-[11px] text-slate-400 mt-3 text-center">
                Click any account to auto-fill credentials
              </p>
            </div>
          </div>

          {/* Security notice */}
          <p className="text-center text-white/30 text-xs mt-4">
            🔒 Zero-trust authentication · All sessions audit-logged
          </p>
        </div>
      </div>
    </div>
  );
}
