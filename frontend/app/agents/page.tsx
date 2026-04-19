"use client";
import { useState, useEffect } from "react";
import AppShell from "@/components/layout/AppShell";
import Header from "@/components/layout/Header";
import { orchestrateAPI } from "@/lib/api";

interface AgentStatus {
  name: string;
  department: string;
  status: "online" | "offline" | "degraded";
  tasks_handled: number;
  capabilities: string[];
  model_tier: "high_reasoning" | "low_reasoning" | "both";
  phase: "active" | "planned";
}

const AGENTS: AgentStatus[] = [
  {
    name: "ICU Operations Agent",
    department: "ICU",
    status: "online",
    tasks_handled: 0,
    capabilities: ["Bed allocation", "Ventilator management", "Acuity scoring", "Escalation protocol (>85%)"],
    model_tier: "both",
    phase: "active",
  },
  {
    name: "ER Triage Agent",
    department: "Emergency",
    status: "offline",
    tasks_handled: 0,
    capabilities: ["NEWS2 score computation", "Bed assignment", "Doctor notification", "ICU escalation"],
    model_tier: "low_reasoning",
    phase: "planned",
  },
  {
    name: "Surgery Scheduler Agent",
    department: "Surgery",
    status: "offline",
    tasks_handled: 0,
    capabilities: ["OR time optimization", "Equipment prep", "Anesthesiologist scheduling", "Day-before checklist"],
    model_tier: "both",
    phase: "planned",
  },
  {
    name: "Pharmacy Safety Agent",
    department: "Pharmacy",
    status: "offline",
    tasks_handled: 0,
    capabilities: ["Drug-drug interaction check", "Allergy history lookup", "Dosage validation", "Inventory deduction"],
    model_tier: "low_reasoning",
    phase: "planned",
  },
  {
    name: "Radiology Triage Agent",
    department: "Radiology",
    status: "offline",
    tasks_handled: 0,
    capabilities: ["DICOM urgency routing", "Lab result interpretation", "PACS integration"],
    model_tier: "high_reasoning",
    phase: "planned",
  },
  {
    name: "Clinical Risk Engine",
    department: "General",
    status: "offline",
    tasks_handled: 0,
    capabilities: ["Sepsis alert scoring", "Fall risk prediction", "Readmission risk model", "Mortality index"],
    model_tier: "high_reasoning",
    phase: "planned",
  },
  {
    name: "HR & Staff Agent",
    department: "HR",
    status: "offline",
    tasks_handled: 0,
    capabilities: ["Shift scheduling", "License expiry alerts", "Credential portfolio", "Competency tracker"],
    model_tier: "low_reasoning",
    phase: "planned",
  },
  {
    name: "Finance & Billing Agent",
    department: "Finance",
    status: "offline",
    tasks_handled: 0,
    capabilities: ["Billing cycle automation", "Insurance claim processing", "Budget variance alerts"],
    model_tier: "low_reasoning",
    phase: "planned",
  },
];

const TIER_BADGES: Record<string, { label: string; style: string }> = {
  high_reasoning: { label: "🧠 DeepSeek-R1",      style: "bg-purple-100 text-purple-700" },
  low_reasoning:  { label: "⚡ Gemini Flash",      style: "bg-blue-100 text-blue-700" },
  both:           { label: "🔄 Dual-Model",         style: "bg-teal-100 text-teal-700" },
};

export default function AgentsPage() {
  const [taskCount, setTaskCount] = useState(0);
  const [testing, setTesting]     = useState(false);
  const [testResult, setTestResult] = useState<string>("");

  // Fetch live task count from ICU agent
  useEffect(() => {
    orchestrateAPI.process({ query: "show icu agent status", force_complex: false })
      .then((r) => {
        const tasks = (r.data.agent_result?.result as { count?: number })?.count;
        if (tasks !== undefined) setTaskCount(tasks);
      })
      .catch(() => null);
  }, []);

  async function runAgentTest() {
    setTesting(true);
    setTestResult("");
    try {
      const res = await orchestrateAPI.process({
        query: "ICU agent status check — show beds and ventilator summary",
        force_complex: false,
      });
      const msg = res.data.agent_result?.message || "Agent responded successfully";
      setTestResult(`✅ ICU Agent: ${msg}`);
    } catch {
      setTestResult("❌ Agent test failed — backend may be down");
    } finally {
      setTesting(false);
    }
  }

  const active  = AGENTS.filter((a) => a.phase === "active");
  const planned = AGENTS.filter((a) => a.phase === "planned");

  return (
    <AppShell>
      <Header title="Agent Status" subtitle="Departmental AI agents — active and planned modules" />

      <div className="flex-1 overflow-auto p-6 space-y-6 animate-fade-in">

        {/* Summary Cards */}
        <div className="grid grid-cols-4 gap-4">
          {[
            { label: "Active Agents",  value: active.length,  color: "text-emerald-600", bg: "bg-emerald-50", icon: "⚡" },
            { label: "Planned Agents", value: planned.length, color: "text-slate-500",   bg: "bg-slate-50",   icon: "🕐" },
            { label: "Departments Covered", value: "1 / 10",  color: "text-blue-600",    bg: "bg-blue-50",    icon: "🏥" },
            { label: "Tasks Handled",  value: taskCount,      color: "text-purple-600",  bg: "bg-purple-50",  icon: "📊" },
          ].map((s) => (
            <div key={s.label} className={`card ${s.bg} px-4 py-3 flex items-center gap-3`}>
              <span className="text-xl">{s.icon}</span>
              <div>
                <p className={`text-xl font-bold ${s.color}`}>{s.value}</p>
                <p className="text-xs text-slate-500">{s.label}</p>
              </div>
            </div>
          ))}
        </div>

        {/* Test Button */}
        <div className="card p-4 flex items-center gap-4">
          <div className="flex-1">
            <p className="text-sm font-semibold text-slate-900">Live Agent Test</p>
            <p className="text-xs text-slate-500">Send a test query to the ICU agent through the orchestrator pipeline</p>
            {testResult && (
              <p className="text-xs mt-2 font-medium text-slate-700">{testResult}</p>
            )}
          </div>
          <button
            onClick={runAgentTest}
            disabled={testing}
            className="flex items-center gap-2 bg-blue-600 hover:bg-blue-700 disabled:bg-slate-300 text-white text-sm font-medium px-4 py-2 rounded-lg transition"
          >
            {testing ? <span className="w-4 h-4 border-2 border-white border-t-transparent rounded-full animate-spin"/> : "▶"}
            {testing ? "Testing…" : "Run Test"}
          </button>
        </div>

        {/* Active Agents */}
        <div>
          <h2 className="text-sm font-semibold text-slate-700 mb-3 flex items-center gap-2">
            <span className="w-2 h-2 rounded-full bg-emerald-500"/>
            Active Agents ({active.length})
          </h2>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {active.map((agent) => (
              <AgentCard key={agent.name} agent={agent} liveTaskCount={taskCount} />
            ))}
          </div>
        </div>

        {/* Planned Agents */}
        <div>
          <h2 className="text-sm font-semibold text-slate-500 mb-3 flex items-center gap-2">
            <span className="w-2 h-2 rounded-full bg-slate-400"/>
            Planned Modules — Phase 2 (Weeks 7-16)
          </h2>
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
            {planned.map((agent) => (
              <AgentCard key={agent.name} agent={agent} liveTaskCount={0} />
            ))}
          </div>
        </div>

        {/* Architecture Reference */}
        <div className="card p-5">
          <h2 className="text-sm font-semibold text-slate-900 mb-3">Orchestration Architecture</h2>
          <div className="grid grid-cols-3 gap-4 text-xs">
            {[
              { tier: "Tier 1 — Intent Router", model: "Gemini Flash-Lite", use: "80-90% of queries: status, lookups, scheduling, formatting", color: "border-blue-200 bg-blue-50" },
              { tier: "Tier 2 — Orchestrator", model: "DeepSeek-R1",       use: "10-20% complex: diagnosis support, multi-dept coordination, anomaly detection", color: "border-purple-200 bg-purple-50" },
              { tier: "Tier 3 — Agents",       model: "Dept-specific",     use: "Execute actions: bed allocation, medication checks, escalation protocol", color: "border-teal-200 bg-teal-50" },
            ].map((t) => (
              <div key={t.tier} className={`rounded-lg border p-3 ${t.color}`}>
                <p className="font-semibold text-slate-800 mb-1">{t.tier}</p>
                <p className="text-slate-600 font-medium mb-1">Model: {t.model}</p>
                <p className="text-slate-500 leading-relaxed">{t.use}</p>
              </div>
            ))}
          </div>
        </div>
      </div>
    </AppShell>
  );
}

function AgentCard({ agent, liveTaskCount }: { agent: AgentStatus; liveTaskCount: number }) {
  const tier = TIER_BADGES[agent.model_tier];
  const isActive = agent.phase === "active";

  return (
    <div className={`card p-4 flex flex-col gap-3 ${!isActive ? "opacity-60" : ""}`}>
      <div className="flex items-start justify-between">
        <div>
          <p className="text-sm font-semibold text-slate-900">{agent.name}</p>
          <p className="text-xs text-slate-500">{agent.department} Department</p>
        </div>
        <span className={`flex items-center gap-1.5 text-xs font-medium px-2.5 py-1 rounded-full ${
          isActive ? "bg-emerald-100 text-emerald-700" : "bg-slate-100 text-slate-500"
        }`}>
          <span className={`w-1.5 h-1.5 rounded-full ${isActive ? "bg-emerald-500" : "bg-slate-400"}`}/>
          {isActive ? "Online" : "Planned"}
        </span>
      </div>

      {/* Model Tier */}
      <span className={`text-xs font-medium px-2.5 py-0.5 rounded-full w-fit ${tier.style}`}>
        {tier.label}
      </span>

      {/* Capabilities */}
      <div className="space-y-1">
        {agent.capabilities.map((cap) => (
          <div key={cap} className="flex items-center gap-2 text-xs text-slate-600">
            <span className="text-slate-300">→</span> {cap}
          </div>
        ))}
      </div>

      {isActive && (
        <div className="pt-2 border-t border-slate-100 flex items-center justify-between text-xs text-slate-500">
          <span>Tasks handled: <strong>{liveTaskCount}</strong></span>
          <span className="text-emerald-600 font-medium">● Live</span>
        </div>
      )}
    </div>
  );
}
