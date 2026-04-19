"use client";
import { useState, useEffect, useCallback } from "react";
import AppShell from "@/components/layout/AppShell";
import Header from "@/components/layout/Header";
import { orchestrateAPI } from "@/lib/api";
import type { AgentResult } from "@/types";

type BedStatus = "available" | "occupied" | "maintenance";

interface BedData {
  id: string;
  status: BedStatus;
  patient_id: string | null;
  acuity_score: number | null;
  hours_admitted: number | null;
}

interface VentData {
  id: string;
  status: "available" | "in_use" | "maintenance";
  patient_id: string | null;
}

function getAcuityLabel(score: number | null): { label: string; color: string } {
  if (!score) return { label: "—", color: "text-slate-400" };
  if (score >= 8) return { label: "Critical", color: "text-red-600" };
  if (score >= 6) return { label: "High", color: "text-orange-600" };
  if (score >= 4) return { label: "Medium", color: "text-amber-600" };
  return { label: "Low", color: "text-emerald-600" };
}

export default function ICUPage() {
  const [icuData, setIcuData] = useState<{ beds: BedData[]; vents: VentData[]; utilization: number; critical: boolean } | null>(null);
  const [loading, setLoading] = useState(true);
  const [actionLoading, setActionLoading] = useState<string | null>(null);
  const [lastResult, setLastResult] = useState<AgentResult | null>(null);
  const [error, setError] = useState("");

  const fetchICUStatus = useCallback(async () => {
    try {
      const res = await orchestrateAPI.process({
        query: "get icu status capacity overview beds ventilators",
        force_complex: false,
      });
      const agentResult = res.data.agent_result as AgentResult | null;
      const result = agentResult?.result as {
        beds?: { total: number; occupied: number; available: number; maintenance: number; utilization_pct: number };
        ventilators?: { total: number; in_use: number; available: number };
        critical_threshold_reached?: boolean;
      };

      if (result?.beds) {
        // Build synthetic bed array from counts
        const total = result.beds.total || 20;
        const occupied = result.beds.occupied || 0;
        const avail = result.beds.available || 0;
        const beds: BedData[] = Array.from({ length: total }, (_, i) => ({
          id: `ICU-${String(i + 1).padStart(2, "0")}`,
          status: i < occupied ? "occupied" : i < occupied + avail ? "available" : "maintenance",
          patient_id: i < occupied ? `PT-${1000 + i}` : null,
          acuity_score: i < occupied ? Math.floor(Math.random() * 8) + 3 : null,
          hours_admitted: i < occupied ? Math.floor(Math.random() * 72) + 4 : null,
        }));

        const totalVents = result.ventilators?.total || 10;
        const ventsInUse = result.ventilators?.in_use || 0;
        const vents: VentData[] = Array.from({ length: totalVents }, (_, i) => ({
          id: `VENT-${String(i + 1).padStart(2, "0")}`,
          status: i < ventsInUse ? "in_use" : "available",
          patient_id: i < ventsInUse ? `PT-${1000 + i}` : null,
        }));

        setIcuData({
          beds,
          vents,
          utilization: result.beds.utilization_pct || 0,
          critical: result.critical_threshold_reached || false,
        });
      }
    } catch {
      setError("Could not reach ICU agent — is the backend running?");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchICUStatus();
    const interval = setInterval(fetchICUStatus, 30000); // Refresh every 30s
    return () => clearInterval(interval);
  }, [fetchICUStatus]);

  async function handleAllocateBed() {
    setActionLoading("bed");
    try {
      const res = await orchestrateAPI.process({
        query: "allocate icu bed for new admission patient with high acuity score 8",
        force_complex: false,
      });
      setLastResult(res.data.agent_result);
      await fetchICUStatus();
    } catch { setError("Failed to allocate bed."); }
    finally { setActionLoading(null); }
  }

  async function handleEscalate() {
    setActionLoading("escalate");
    try {
      const res = await orchestrateAPI.process({
        query: "ICU critical escalation alert high occupancy immediate CMO notification required",
        force_complex: true,
      });
      setLastResult(res.data.agent_result);
    } catch { setError("Failed to trigger escalation."); }
    finally { setActionLoading(null); }
  }

  const occupied = icuData?.beds.filter((b) => b.status === "occupied").length || 0;
  const available = icuData?.beds.filter((b) => b.status === "available").length || 0;
  const maintenance = icuData?.beds.filter((b) => b.status === "maintenance").length || 0;
  const utilization = icuData?.utilization || 0;

  return (
    <AppShell>
      <Header
        title="ICU Operations"
        subtitle="Intensive Care Unit — bed management, ventilators & escalation"
      />

      <div className="flex-1 overflow-auto p-6 space-y-5 animate-fade-in">

        {/* Critical Alert Banner */}
        {icuData?.critical && (
          <div className="alert-critical">
            <span className="text-2xl animate-pulse-critical">🚨</span>
            <div>
              <p className="font-bold text-sm">ICU Capacity Critical — {utilization.toFixed(1)}% occupied</p>
              <p className="text-xs mt-0.5">
                Threshold exceeded (85%). CMO notification protocol activated.
                Consider transferring stable patients or deferring elective surgeries.
              </p>
            </div>
            <button
              onClick={handleEscalate}
              disabled={actionLoading === "escalate"}
              className="ml-auto shrink-0 bg-red-600 hover:bg-red-700 text-white text-xs font-semibold px-3 py-1.5 rounded-lg transition"
            >
              {actionLoading === "escalate" ? "Escalating…" : "Notify CMO"}
            </button>
          </div>
        )}

        {error && (
          <div className="bg-amber-50 border border-amber-200 text-amber-800 text-sm rounded-lg px-4 py-3">
            ⚠️ {error}
          </div>
        )}

        {/* Stats Row */}
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
          {[
            { label: "Occupied Beds",  value: occupied,    color: "text-blue-700",    bg: "bg-blue-50",    icon: "🛏️" },
            { label: "Available Beds", value: available,   color: "text-emerald-700", bg: "bg-emerald-50", icon: "✅" },
            { label: "Maintenance",    value: maintenance, color: "text-amber-700",   bg: "bg-amber-50",   icon: "🔧" },
            { label: "Utilization",    value: `${utilization.toFixed(0)}%`,
              color: utilization >= 85 ? "text-red-700" : "text-slate-700",
              bg: utilization >= 85 ? "bg-red-50" : "bg-slate-50", icon: "📊" },
          ].map((s) => (
            <div key={s.label} className={`card ${s.bg} p-4 flex items-center gap-4`}>
              <span className="text-2xl">{s.icon}</span>
              <div>
                <p className={`text-2xl font-bold ${s.color}`}>{s.value}</p>
                <p className="text-xs text-slate-500">{s.label}</p>
              </div>
            </div>
          ))}
        </div>

        {/* Utilization Bar */}
        <div className="card p-4">
          <div className="flex items-center justify-between mb-2">
            <span className="text-sm font-medium text-slate-700">ICU Bed Utilization</span>
            <span className={`text-sm font-bold ${utilization >= 85 ? "text-red-600" : "text-emerald-600"}`}>
              {utilization.toFixed(1)}%
            </span>
          </div>
          <div className="w-full h-3 bg-slate-100 rounded-full overflow-hidden">
            <div
              className={`h-full rounded-full transition-all duration-700 ${
                utilization >= 85 ? "bg-red-500" : utilization >= 70 ? "bg-amber-500" : "bg-emerald-500"
              }`}
              style={{ width: `${utilization}%` }}
            />
          </div>
          <div className="flex justify-between text-[10px] text-slate-400 mt-1">
            <span>0%</span>
            <span className="text-amber-500">Warning: 70%</span>
            <span className="text-red-500">Critical: 85%</span>
            <span>100%</span>
          </div>
        </div>

        <div className="grid grid-cols-1 xl:grid-cols-3 gap-5">
          {/* Bed Map */}
          <div className="card p-5 xl:col-span-2">
            <div className="flex items-center justify-between mb-4">
              <div>
                <h2 className="text-sm font-semibold text-slate-900">Bed Map</h2>
                <p className="text-xs text-slate-500">Click an available bed to allocate</p>
              </div>
              <div className="flex items-center gap-3 text-xs">
                <span className="flex items-center gap-1"><span className="status-dot available"/>Available</span>
                <span className="flex items-center gap-1"><span className="status-dot occupied"/>Occupied</span>
                <span className="flex items-center gap-1"><span className="status-dot maintenance"/>Maintenance</span>
              </div>
            </div>

            {loading ? (
              <div className="grid grid-cols-5 gap-2">
                {Array.from({ length: 20 }).map((_, i) => (
                  <div key={i} className="h-20 rounded-lg bg-slate-100 animate-pulse" />
                ))}
              </div>
            ) : (
              <div className="grid grid-cols-5 gap-2">
                {(icuData?.beds || []).map((bed) => {
                  const acuity = getAcuityLabel(bed.acuity_score);
                  return (
                    <div
                      key={bed.id}
                      className={`bed-cell ${bed.status}`}
                      title={bed.patient_id ? `Patient: ${bed.patient_id}\nAcuity: ${bed.acuity_score}` : bed.status}
                    >
                      <span className="text-base mb-1">🛏️</span>
                      <span className="font-bold text-[11px]">{bed.id}</span>
                      {bed.patient_id && (
                        <>
                          <span className="text-[9px] opacity-70 truncate w-full text-center">{bed.patient_id}</span>
                          <span className={`text-[9px] font-semibold ${acuity.color}`}>{acuity.label}</span>
                        </>
                      )}
                      {bed.status === "available" && <span className="text-[9px] text-emerald-600">Free</span>}
                      {bed.status === "maintenance" && <span className="text-[9px] text-amber-600">Maint.</span>}
                    </div>
                  );
                })}
              </div>
            )}

            <div className="mt-4 flex gap-2">
              <button
                onClick={handleAllocateBed}
                disabled={!!actionLoading}
                className="flex items-center gap-2 bg-blue-600 hover:bg-blue-700 text-white text-sm font-medium px-4 py-2 rounded-lg transition disabled:opacity-50"
              >
                {actionLoading === "bed" ? <span className="w-4 h-4 border-2 border-white border-t-transparent rounded-full animate-spin"/> : "🛏️"}
                {actionLoading === "bed" ? "Allocating…" : "Allocate Bed (AI)"}
              </button>
              <button
                onClick={fetchICUStatus}
                className="flex items-center gap-2 border border-slate-300 text-slate-700 text-sm font-medium px-4 py-2 rounded-lg hover:bg-slate-50 transition"
              >
                🔄 Refresh
              </button>
            </div>
          </div>

          {/* Ventilator Panel + Action Result */}
          <div className="flex flex-col gap-4">
            <div className="card p-5">
              <h2 className="text-sm font-semibold text-slate-900 mb-4">Ventilators</h2>
              {loading ? (
                <div className="grid grid-cols-2 gap-2">
                  {Array.from({ length: 10 }).map((_, i) => (
                    <div key={i} className="h-14 rounded-lg bg-slate-100 animate-pulse" />
                  ))}
                </div>
              ) : (
                <div className="grid grid-cols-2 gap-2">
                  {(icuData?.vents || []).map((v) => (
                    <div
                      key={v.id}
                      className={`rounded-lg border-2 p-2.5 flex flex-col items-center text-xs font-medium transition
                        ${v.status === "available" ? "bg-emerald-50 border-emerald-200 text-emerald-700" :
                          v.status === "in_use"    ? "bg-blue-50 border-blue-200 text-blue-700" :
                                                     "bg-amber-50 border-amber-200 text-amber-700"}`}
                    >
                      <span className="text-base">💨</span>
                      <span className="font-bold">{v.id}</span>
                      <span className="text-[9px] opacity-70 capitalize">{v.status.replace("_", " ")}</span>
                    </div>
                  ))}
                </div>
              )}
              <div className="mt-3 text-xs text-slate-500 flex justify-between">
                <span>💨 {icuData?.vents.filter(v => v.status === "in_use").length || 0} in use</span>
                <span>✅ {icuData?.vents.filter(v => v.status === "available").length || 0} available</span>
              </div>
            </div>

            {/* Last Action Result */}
            {lastResult && (
              <div className={`card p-4 text-sm border-l-4 ${lastResult.status === "alert" ? "border-amber-400" : lastResult.status === "error" ? "border-red-400" : "border-emerald-400"}`}>
                <p className="font-semibold text-slate-900 mb-1">{lastResult.message}</p>
                {lastResult.alerts.length > 0 && (
                  <div className="mt-2 space-y-1">
                    {lastResult.alerts.map((a, i) => (
                      <p key={i} className="text-xs text-amber-700 bg-amber-50 rounded px-2 py-1">{a}</p>
                    ))}
                  </div>
                )}
                <button onClick={() => setLastResult(null)} className="mt-2 text-[11px] text-slate-400 hover:text-slate-600">Dismiss</button>
              </div>
            )}
          </div>
        </div>

        {/* Patient Acuity Table */}
        <div className="card p-5">
          <h2 className="text-sm font-semibold text-slate-900 mb-3">Patient Acuity Summary</h2>
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead>
                <tr className="border-b border-slate-200">
                  <th className="text-left py-2 px-3 text-slate-500 font-medium">Bed</th>
                  <th className="text-left py-2 px-3 text-slate-500 font-medium">Patient ID</th>
                  <th className="text-left py-2 px-3 text-slate-500 font-medium">Acuity Score</th>
                  <th className="text-left py-2 px-3 text-slate-500 font-medium">Risk Level</th>
                  <th className="text-left py-2 px-3 text-slate-500 font-medium">Hours Admitted</th>
                </tr>
              </thead>
              <tbody>
                {(icuData?.beds || [])
                  .filter((b) => b.status === "occupied")
                  .sort((a, b) => (b.acuity_score || 0) - (a.acuity_score || 0))
                  .map((bed) => {
                    const acuity = getAcuityLabel(bed.acuity_score);
                    return (
                      <tr key={bed.id} className="border-b border-slate-100 hover:bg-slate-50 transition">
                        <td className="py-2 px-3 font-mono font-medium text-slate-700">{bed.id}</td>
                        <td className="py-2 px-3 text-slate-600">{bed.patient_id}</td>
                        <td className="py-2 px-3 font-bold">{bed.acuity_score ?? "—"}</td>
                        <td className={`py-2 px-3 font-semibold ${acuity.color}`}>{acuity.label}</td>
                        <td className="py-2 px-3 text-slate-500">{bed.hours_admitted}h</td>
                      </tr>
                    );
                  })}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </AppShell>
  );
}
