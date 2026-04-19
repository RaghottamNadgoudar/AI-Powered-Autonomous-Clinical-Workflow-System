"use client";
import { useState, useRef, useEffect } from "react";
import AppShell from "@/components/layout/AppShell";
import Header from "@/components/layout/Header";
import { orchestrateAPI } from "@/lib/api";
import type { OrchestrateResponse, Priority } from "@/types";

interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  response?: OrchestrateResponse;
  timestamp: Date;
  loading?: boolean;
}

const QUICK_QUERIES = [
  { label: "ICU Status",         query: "Show current ICU bed and ventilator status",                     icon: "🏥" },
  { label: "Bed Allocation",     query: "Allocate an ICU bed for a new high-acuity patient admission",   icon: "🛏️" },
  { label: "Escalation",         query: "ICU occupancy is at 90%, trigger critical escalation to CMO",   icon: "🚨" },
  { label: "Acuity Review",      query: "List all ICU patients sorted by acuity score for discharge review", icon: "📊" },
  { label: "Ventilator Request", query: "Assign a ventilator to patient PT-1042 in ICU-07",              icon: "💨" },
  { label: "Medication Safety",  query: "Doctor ordered metformin 1000mg, check drug interaction with patient's current regimen", icon: "💊" },
];

const PRIORITY_STYLES: Record<Priority, string> = {
  critical: "bg-red-100 text-red-700 border-red-200",
  high:     "bg-orange-100 text-orange-700 border-orange-200",
  medium:   "bg-yellow-100 text-yellow-700 border-yellow-200",
  low:      "bg-green-100 text-green-700 border-green-200",
};

export default function OrchestratePage() {
  const [messages, setMessages] = useState<ChatMessage[]>([
    {
      id: "welcome",
      role: "assistant",
      content: "**ClinicalOS AI Orchestrator** is ready.\n\nI use **DeepSeek-R1** for complex clinical reasoning and **Gemini Flash-Lite** for routine lookups. Ask me anything about ICU operations, patient management, scheduling, or resource allocation.",
      timestamp: new Date(),
    },
  ]);
  const [input, setInput] = useState("");
  const [forceComplex, setForceComplex] = useState(false);
  const scrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: "smooth" });
  }, [messages]);

  async function sendMessage(query: string) {
    if (!query.trim()) return;

    const userMsg: ChatMessage = {
      id: Date.now().toString(),
      role: "user",
      content: query,
      timestamp: new Date(),
    };

    const loadingMsg: ChatMessage = {
      id: Date.now().toString() + "_loading",
      role: "assistant",
      content: "",
      timestamp: new Date(),
      loading: true,
    };

    setMessages((prev) => [...prev, userMsg, loadingMsg]);
    setInput("");

    try {
      const res = await orchestrateAPI.process({ query, force_complex: forceComplex });
      const data = res.data;

      const assistantMsg: ChatMessage = {
        id: loadingMsg.id,
        role: "assistant",
        content: data.response || data.plan?.plan_summary || "Task processed by agent.",
        response: data,
        timestamp: new Date(),
      };

      setMessages((prev) =>
        prev.map((m) => (m.id === loadingMsg.id ? assistantMsg : m))
      );
    } catch (err: unknown) {
      const errMsg = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail || "Backend unreachable. Start the FastAPI server.";
      setMessages((prev) =>
        prev.map((m) =>
          m.id === loadingMsg.id
            ? { ...m, loading: false, content: `❌ Error: ${errMsg}` }
            : m
        )
      );
    }
  }

  return (
    <AppShell>
      <Header
        title="AI Orchestrator"
        subtitle="DeepSeek-R1 (complex reasoning) · Gemini Flash-Lite (routine tasks)"
      />

      <div className="flex flex-1 overflow-hidden">
        {/* Sidebar: Quick Queries */}
        <div className="w-56 shrink-0 bg-white border-r border-slate-200 flex flex-col p-3 gap-1 overflow-y-auto">
          <p className="text-xs font-semibold text-slate-500 uppercase tracking-wider px-2 mb-1">Quick Queries</p>
          {QUICK_QUERIES.map((q) => (
            <button
              key={q.label}
              onClick={() => sendMessage(q.query)}
              className="flex items-start gap-2 text-left px-3 py-2.5 rounded-lg hover:bg-slate-50 border border-transparent hover:border-slate-200 transition text-xs"
            >
              <span className="text-base shrink-0 mt-0.5">{q.icon}</span>
              <div>
                <div className="font-medium text-slate-800">{q.label}</div>
                <div className="text-slate-400 text-[10px] leading-tight mt-0.5 line-clamp-2">{q.query.slice(0, 60)}…</div>
              </div>
            </button>
          ))}

          <div className="mt-auto pt-3 border-t border-slate-200">
            <label className="flex items-center gap-2 px-2 text-xs text-slate-600 cursor-pointer">
              <input
                type="checkbox"
                checked={forceComplex}
                onChange={(e) => setForceComplex(e.target.checked)}
                className="rounded border-slate-300 text-purple-600 focus:ring-purple-500"
              />
              <span>Force DeepSeek-R1</span>
            </label>
            <p className="text-[10px] text-slate-400 px-2 mt-1">Always use high-reasoning model</p>
          </div>
        </div>

        {/* Chat Area */}
        <div className="flex-1 flex flex-col overflow-hidden">
          <div ref={scrollRef} className="flex-1 overflow-y-auto p-6 space-y-4">
            {messages.map((msg) => (
              <MessageBubble key={msg.id} message={msg} />
            ))}
          </div>

          {/* Input */}
          <div className="border-t border-slate-200 bg-white p-4">
            <form
              onSubmit={(e) => { e.preventDefault(); sendMessage(input); }}
              className="flex gap-3"
            >
              <input
                type="text"
                value={input}
                onChange={(e) => setInput(e.target.value)}
                placeholder="Ask about ICU beds, medications, scheduling, escalations…"
                className="flex-1 px-4 py-2.5 rounded-lg border border-slate-300 focus:outline-none focus:ring-2 focus:ring-blue-500 text-sm"
              />
              <button
                type="submit"
                disabled={!input.trim()}
                className="bg-blue-600 hover:bg-blue-700 disabled:bg-slate-300 text-white font-medium px-5 py-2.5 rounded-lg text-sm transition"
              >
                Send
              </button>
            </form>
            <p className="text-[11px] text-slate-400 mt-2 px-1">
              🔒 All queries are RBAC-scoped to your role and department. Every interaction is audit-logged.
            </p>
          </div>
        </div>
      </div>
    </AppShell>
  );
}

function MessageBubble({ message }: { message: ChatMessage }) {
  const r = message.response;

  if (message.loading) {
    return (
      <div className="flex gap-3">
        <div className="w-8 h-8 rounded-full bg-blue-600 flex items-center justify-center text-white text-sm shrink-0">AI</div>
        <div className="bg-white border border-slate-200 rounded-2xl rounded-tl-sm px-4 py-3">
          <div className="flex items-center gap-2 text-slate-500 text-sm">
            <span className="w-4 h-4 border-2 border-blue-500 border-t-transparent rounded-full animate-spin shrink-0"/>
            <span>Processing with {false ? "DeepSeek-R1" : "AI"} — analyzing intent…</span>
          </div>
        </div>
      </div>
    );
  }

  if (message.role === "user") {
    return (
      <div className="flex justify-end">
        <div className="max-w-xl bg-blue-600 text-white rounded-2xl rounded-tr-sm px-4 py-3 text-sm">
          {message.content}
        </div>
      </div>
    );
  }

  return (
    <div className="flex gap-3 max-w-3xl">
      <div className="w-8 h-8 rounded-full bg-blue-600 flex items-center justify-center text-white text-xs font-bold shrink-0">AI</div>
      <div className="flex-1 space-y-2">
        <div className="bg-white border border-slate-200 rounded-2xl rounded-tl-sm px-4 py-3">
          <p className="text-sm text-slate-800 whitespace-pre-wrap">{message.content}</p>

          {/* Model Used Badge */}
          {r && (
            <div className="flex items-center gap-2 mt-3 pt-2 border-t border-slate-100">
              {r.tier === "high_reasoning" ? (
                <span className="model-badge-high">🧠 DeepSeek-R1 · High Reasoning</span>
              ) : (
                <span className="model-badge-low">⚡ Gemini Flash-Lite · Low Complexity</span>
              )}
              {r.complexity_score !== undefined && (
                <span className="text-xs text-slate-400">Complexity: {(r.complexity_score * 100).toFixed(0)}%</span>
              )}
              {r.latency_ms !== undefined && (
                <span className="text-xs text-slate-400">{Math.round(r.latency_ms as unknown as number)}ms</span>
              )}
            </div>
          )}
        </div>

        {/* Orchestration Plan */}
        {r?.plan && (
          <div className="bg-slate-50 border border-slate-200 rounded-xl px-4 py-3 text-xs space-y-2">
            <div className="flex items-center gap-2 font-semibold text-slate-700">
              <span>🗺️</span> Orchestration Plan
            </div>
            <div className="grid grid-cols-2 gap-x-4 gap-y-1 text-slate-600">
              <span className="text-slate-400">Department</span>
              <span className="font-medium capitalize">{r.plan.department}</span>
              <span className="text-slate-400">Action</span>
              <span className="font-medium">{r.plan.action}</span>
              <span className="text-slate-400">Priority</span>
              <span className={`font-medium capitalize inline-flex items-center px-2 py-0.5 rounded border w-fit ${PRIORITY_STYLES[r.plan.priority as Priority]}`}>
                {r.plan.priority}
              </span>
              <span className="text-slate-400">Escalation</span>
              <span className={r.plan.requires_escalation ? "font-bold text-red-600" : "text-emerald-600"}>
                {r.plan.requires_escalation ? "⚠️ Required" : "Not needed"}
              </span>
            </div>
          </div>
        )}

        {/* Agent Result */}
        {r?.agent_result && (
          <div className={`rounded-xl px-4 py-3 text-xs border ${
            r.agent_result.status === "alert" ? "bg-amber-50 border-amber-200" :
            r.agent_result.status === "error" ? "bg-red-50 border-red-200" :
            "bg-emerald-50 border-emerald-200"
          }`}>
            <div className="font-semibold text-slate-700 mb-1">
              {r.agent_result.status === "alert" ? "⚠️" : r.agent_result.status === "error" ? "❌" : "✅"} {r.agent_result.message}
            </div>
            {r.agent_result.alerts.length > 0 && (
              <div className="space-y-1 mt-2">
                {r.agent_result.alerts.map((a, i) => (
                  <div key={i} className="flex items-start gap-1.5 text-amber-700">
                    <span className="mt-0.5">→</span><span>{a}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        <p className="text-[10px] text-slate-400 pl-2">
          {message.timestamp.toLocaleTimeString("en-IN", { hour12: false })}
        </p>
      </div>
    </div>
  );
}
