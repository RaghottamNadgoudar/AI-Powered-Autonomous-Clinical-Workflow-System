"use client";
import { useState, useEffect } from "react";
import AppShell from "@/components/layout/AppShell";
import Header from "@/components/layout/Header";
import { healthAPI, auditAPI } from "@/lib/api";
import { formatRelativeTime } from "@/lib/utils";
import type { HealthResponse, AuditLog } from "@/types";
import {
  AreaChart, Area, XAxis, YAxis, Tooltip, ResponsiveContainer, PieChart, Pie, Cell
} from "recharts";

const MOCK_LOAD = [
  { t: "00:00", gemini: 12, deepseek: 2 },
  { t: "04:00", gemini: 8, deepseek: 1 },
  { t: "08:00", gemini: 45, deepseek: 8 },
  { t: "12:00", gemini: 78, deepseek: 14 },
  { t: "16:00", gemini: 92, deepseek: 18 },
  { t: "20:00", gemini: 61, deepseek: 11 },
  { t: "Now",   gemini: 34, deepseek: 6 },
];

const MOCK_PIE = [
  { name: "Gemini Flash (Simple)", value: 83, color: "#2E7CF6" },
  { name: "DeepSeek-R1 (Complex)", value: 17, color: "#7C3AED" },
];

const KPI_CARDS = [
  { label: "ICU Occupancy",       value: "73%",  sub: "14 / 20 beds",         trend: "+2%",  color: "text-amber-600",   bg: "bg-amber-50",   icon: "🏥" },
  { label: "Active Agents",       value: "1",    sub: "ICU Agent online",      trend: "—",    color: "text-emerald-600", bg: "bg-emerald-50", icon: "⚡" },
  { label: "AI Calls Today",      value: "247",  sub: "83% via Gemini Flash",  trend: "+12%", color: "text-blue-600",    bg: "bg-blue-50",    icon: "🤖" },
  { label: "Audit Events",        value: "1,204",sub: "Last 24 hours",         trend: "+8%",  color: "text-slate-600",   bg: "bg-slate-50",   icon: "📋" },
  { label: "Avg Response (LLM)",  value: "142ms",sub: "P95 target: <500ms",   trend: "-5ms", color: "text-emerald-600", bg: "bg-emerald-50", icon: "⚡" },
  { label: "Cost Saved",          value: "~68%", sub: "vs naive LLM routing",  trend: "↑",    color: "text-purple-600",  bg: "bg-purple-50",  icon: "💰" },
];

export default function DashboardPage() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [logs, setLogs] = useState<AuditLog[]>([]);
  const [loadingHealth, setLoadingHealth] = useState(true);

  useEffect(() => {
    healthAPI.check().then((r) => setHealth(r.data)).catch(() => null).finally(() => setLoadingHealth(false));
    auditAPI.getLogs(10).then((r) => setLogs(r.data.logs)).catch(() => null);
  }, []);

  const eventTypes = [
    { label: "LLM_CALL",     color: "bg-purple-500" },
    { label: "API_CALL",     color: "bg-blue-500" },
    { label: "AUTH_EVENT",   color: "bg-green-500" },
    { label: "AGENT_ACTION", color: "bg-orange-500" },
  ];

  return (
    <AppShell>
      <Header title="Command Center" subtitle="Real-time hospital operations overview" />

      <div className="flex-1 overflow-auto p-6 space-y-6 animate-fade-in">

        {/* System Alert Banner (conditional) */}
        {health && !health.supabase_configured && (
          <div className="alert-critical">
            <span className="text-lg">⚠️</span>
            <div>
              <p className="font-semibold text-sm">Supabase not configured</p>
              <p className="text-xs mt-0.5">Audit logging is disabled. Set SUPABASE_URL and SUPABASE_ANON_KEY in your .env file.</p>
            </div>
          </div>
        )}

        {/* KPI Cards */}
        <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-4">
          {KPI_CARDS.map((card) => (
            <div key={card.label} className="kpi-card">
              <div className={`w-9 h-9 rounded-lg ${card.bg} flex items-center justify-center text-lg`}>
                {card.icon}
              </div>
              <div>
                <p className={`text-2xl font-bold ${card.color}`}>{card.value}</p>
                <p className="text-xs text-slate-500 mt-0.5">{card.sub}</p>
              </div>
              <div className="flex items-center justify-between mt-auto pt-2 border-t border-slate-100">
                <span className="text-xs text-slate-400">{card.label}</span>
                <span className="text-xs font-medium text-emerald-600">{card.trend}</span>
              </div>
            </div>
          ))}
        </div>

        <div className="grid grid-cols-1 xl:grid-cols-3 gap-4">
          {/* AI Load Chart */}
          <div className="card p-5 xl:col-span-2">
            <div className="flex items-center justify-between mb-4">
              <div>
                <h2 className="text-sm font-semibold text-slate-900">AI Model Load — 24h</h2>
                <p className="text-xs text-slate-500">Dual-model routing distribution</p>
              </div>
              <div className="flex items-center gap-4 text-xs text-slate-500">
                <span className="flex items-center gap-1"><span className="w-2 h-2 rounded-full bg-blue-500"/>Gemini Flash</span>
                <span className="flex items-center gap-1"><span className="w-2 h-2 rounded-full bg-purple-500"/>DeepSeek-R1</span>
              </div>
            </div>
            <ResponsiveContainer width="100%" height={180}>
              <AreaChart data={MOCK_LOAD} margin={{ top: 5, right: 10, left: -20, bottom: 0 }}>
                <defs>
                  <linearGradient id="gemini" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#2E7CF6" stopOpacity={0.2} />
                    <stop offset="95%" stopColor="#2E7CF6" stopOpacity={0} />
                  </linearGradient>
                  <linearGradient id="deepseek" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#7C3AED" stopOpacity={0.2} />
                    <stop offset="95%" stopColor="#7C3AED" stopOpacity={0} />
                  </linearGradient>
                </defs>
                <XAxis dataKey="t" tick={{ fontSize: 10, fill: "#94a3b8" }} axisLine={false} tickLine={false} />
                <YAxis tick={{ fontSize: 10, fill: "#94a3b8" }} axisLine={false} tickLine={false} />
                <Tooltip contentStyle={{ fontSize: 12, borderRadius: 8, border: "1px solid #e2e8f0" }} />
                <Area type="monotone" dataKey="gemini" stroke="#2E7CF6" fill="url(#gemini)" strokeWidth={2} dot={false} />
                <Area type="monotone" dataKey="deepseek" stroke="#7C3AED" fill="url(#deepseek)" strokeWidth={2} dot={false} />
              </AreaChart>
            </ResponsiveContainer>
          </div>

          {/* Cost Optimization Pie */}
          <div className="card p-5">
            <h2 className="text-sm font-semibold text-slate-900 mb-1">Routing Distribution</h2>
            <p className="text-xs text-slate-500 mb-4">Simple vs. complex path splits</p>
            <ResponsiveContainer width="100%" height={140}>
              <PieChart>
                <Pie data={MOCK_PIE} cx="50%" cy="50%" innerRadius={42} outerRadius={62} dataKey="value" strokeWidth={0}>
                  {MOCK_PIE.map((entry, i) => (
                    <Cell key={i} fill={entry.color} />
                  ))}
                </Pie>
                <Tooltip formatter={(value) => [`${value}%`, ""]} />
              </PieChart>
            </ResponsiveContainer>
            <div className="space-y-2 mt-2">
              {MOCK_PIE.map((e) => (
                <div key={e.name} className="flex items-center justify-between text-xs">
                  <span className="flex items-center gap-2">
                    <span className="w-2 h-2 rounded-full" style={{ backgroundColor: e.color }}/>
                    <span className="text-slate-600">{e.name}</span>
                  </span>
                  <span className="font-semibold text-slate-800">{e.value}%</span>
                </div>
              ))}
            </div>
          </div>
        </div>

        <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
          {/* System Health */}
          <div className="card p-5">
            <h2 className="text-sm font-semibold text-slate-900 mb-3">System Health</h2>
            {loadingHealth ? (
              <div className="flex items-center gap-2 text-slate-400 text-sm">
                <span className="w-4 h-4 border-2 border-slate-300 border-t-transparent rounded-full animate-spin"/> Checking backend…
              </div>
            ) : health ? (
              <div className="space-y-3">
                <HealthRow label="FastAPI Backend" value="Operational" ok />
                <HealthRow label="High Reasoning (DeepSeek-R1)" value={health.models.high_reasoning} ok />
                <HealthRow label="Low Reasoning (Gemini Flash)" value={health.models.low_reasoning} ok />
                <HealthRow label="Supabase Audit DB" value={health.supabase_configured ? "Connected" : "Not Configured"} ok={health.supabase_configured} />
                <HealthRow label="ICU Agent" value="Online — 20 beds, 10 vents" ok />
              </div>
            ) : (
              <div className="text-red-500 text-sm flex items-center gap-2">⚠️ Backend unreachable — start FastAPI server</div>
            )}
          </div>

          {/* Recent Audit Events */}
          <div className="card p-5">
            <div className="flex items-center justify-between mb-3">
              <h2 className="text-sm font-semibold text-slate-900">Recent Activity</h2>
              <a href="/audit" className="text-xs text-blue-600 hover:underline">View all →</a>
            </div>
            {logs.length === 0 ? (
              <p className="text-slate-400 text-xs">No logs yet — make an API call to see activity.</p>
            ) : (
              <div className="space-y-2">
                {logs.slice(0, 8).map((log) => {
                  const evColor = eventTypes.find((e) => e.label === log.event_type)?.color || "bg-slate-400";
                  return (
                    <div key={log.id} className="flex items-start gap-2.5">
                      <span className={`w-1.5 h-1.5 rounded-full mt-1.5 shrink-0 ${evColor}`}/>
                      <div className="flex-1 min-w-0">
                        <p className="text-xs text-slate-700 truncate">{log.action}</p>
                        <p className="text-[10px] text-slate-400">{formatRelativeTime(log.timestamp)}</p>
                      </div>
                      <span className="text-[10px] bg-slate-100 text-slate-500 px-1.5 py-0.5 rounded shrink-0">
                        {log.event_type}
                      </span>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </div>

        {/* Module Status Grid */}
        <div className="card p-5">
          <h2 className="text-sm font-semibold text-slate-900 mb-4">Module Deployment Status</h2>
          <div className="grid grid-cols-2 md:grid-cols-4 lg:grid-cols-5 gap-3">
            {[
              { name: "Core Platform",      status: "active",   icon: "🔒" },
              { name: "ICU Agent",          status: "active",   icon: "🏥" },
              { name: "Audit Logger",       status: "active",   icon: "📋" },
              { name: "LLM Router",         status: "active",   icon: "🤖" },
              { name: "Auth & RBAC",        status: "active",   icon: "🛡️" },
              { name: "ER Agent",           status: "planned",  icon: "🚨" },
              { name: "Pharmacy Agent",     status: "planned",  icon: "💊" },
              { name: "Surgery Agent",      status: "planned",  icon: "🔬" },
              { name: "Radiology Agent",    status: "planned",  icon: "🩻" },
              { name: "Finance Agent",      status: "planned",  icon: "💰" },
            ].map((m) => (
              <div key={m.name} className={`flex items-center gap-2 p-3 rounded-lg border text-xs font-medium
                ${m.status === "active" ? "border-emerald-200 bg-emerald-50 text-emerald-800" : "border-slate-200 bg-slate-50 text-slate-500"}`}>
                <span className="text-base">{m.icon}</span>
                <div>
                  <div>{m.name}</div>
                  <div className={`text-[10px] capitalize ${m.status === "active" ? "text-emerald-600" : "text-slate-400"}`}>
                    {m.status}
                  </div>
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>
    </AppShell>
  );
}

function HealthRow({ label, value, ok }: { label: string; value: string; ok: boolean }) {
  return (
    <div className="flex items-center justify-between py-1.5 border-b border-slate-100 last:border-0">
      <span className="text-xs text-slate-600">{label}</span>
      <span className={`flex items-center gap-1.5 text-xs font-medium ${ok ? "text-emerald-600" : "text-red-500"}`}>
        <span className={`w-1.5 h-1.5 rounded-full ${ok ? "bg-emerald-500" : "bg-red-500"}`}/>
        {value}
      </span>
    </div>
  );
}
