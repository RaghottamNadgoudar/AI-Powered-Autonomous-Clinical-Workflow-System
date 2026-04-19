"use client";
import { useState, useEffect } from "react";
import AppShell from "@/components/layout/AppShell";
import Header from "@/components/layout/Header";
import { auditAPI } from "@/lib/api";
import { formatRelativeTime } from "@/lib/utils";
import type { AuditLog } from "@/types";

const EVENT_COLORS: Record<string, { bg: string; text: string; dot: string }> = {
  LLM_CALL:     { bg: "bg-purple-100", text: "text-purple-700", dot: "bg-purple-500" },
  API_CALL:     { bg: "bg-blue-100",   text: "text-blue-700",   dot: "bg-blue-500" },
  AUTH_EVENT:   { bg: "bg-green-100",  text: "text-green-700",  dot: "bg-green-500" },
  AGENT_ACTION: { bg: "bg-orange-100", text: "text-orange-700", dot: "bg-orange-500" },
  SYSTEM_EVENT: { bg: "bg-slate-100",  text: "text-slate-700",  dot: "bg-slate-500" },
  DATA_ACCESS:  { bg: "bg-teal-100",   text: "text-teal-700",   dot: "bg-teal-500" },
  USER_ACTION:  { bg: "bg-yellow-100", text: "text-yellow-700", dot: "bg-yellow-500" },
};

const EVENT_TYPES = [
  "ALL", "LLM_CALL", "API_CALL", "AUTH_EVENT", "AGENT_ACTION", "SYSTEM_EVENT"
];

export default function AuditPage() {
  const [logs, setLogs]           = useState<AuditLog[]>([]);
  const [loading, setLoading]     = useState(true);
  const [filter, setFilter]       = useState("ALL");
  const [search, setSearch]       = useState("");
  const [limit, setLimit]         = useState(100);
  const [selected, setSelected]   = useState<AuditLog | null>(null);
  const [error, setError]         = useState("");

  useEffect(() => {
    fetchLogs();
  }, [limit]);

  async function fetchLogs() {
    setLoading(true);
    try {
      const res = await auditAPI.getLogs(limit);
      setLogs(res.data.logs || []);
    } catch {
      setError("Cannot reach audit endpoint — is the backend running?");
    } finally {
      setLoading(false);
    }
  }

  const filtered = logs.filter((l) => {
    const matchType   = filter === "ALL" || l.event_type === filter;
    const matchSearch = !search || [l.action, l.actor_id, l.department, l.model_used].some(
      (f) => f?.toLowerCase().includes(search.toLowerCase())
    );
    return matchType && matchSearch;
  });

  const evStyle = (type: string) => EVENT_COLORS[type] || { bg: "bg-slate-100", text: "text-slate-600", dot: "bg-slate-400" };

  return (
    <AppShell>
      <Header title="Audit Trail" subtitle="Immutable SHA-256 hash-chained system log — 7-year HIPAA retention" />

      <div className="flex-1 overflow-hidden flex flex-col p-6 gap-4 animate-fade-in">

        {/* Stats Row */}
        <div className="grid grid-cols-4 gap-4">
          {[
            { label: "Total Events", value: logs.length, icon: "📋", color: "text-slate-700" },
            { label: "LLM Calls",       value: logs.filter(l => l.event_type === "LLM_CALL").length,    icon: "🤖", color: "text-purple-600" },
            { label: "Auth Events",     value: logs.filter(l => l.event_type === "AUTH_EVENT").length,   icon: "🔒", color: "text-green-600" },
            { label: "Agent Actions",   value: logs.filter(l => l.event_type === "AGENT_ACTION").length, icon: "⚡", color: "text-orange-600" },
          ].map((s) => (
            <div key={s.label} className="card px-4 py-3 flex items-center gap-3">
              <span className="text-xl">{s.icon}</span>
              <div>
                <p className={`text-xl font-bold ${s.color}`}>{s.value}</p>
                <p className="text-xs text-slate-500">{s.label}</p>
              </div>
            </div>
          ))}
        </div>

        {/* Filters */}
        <div className="card p-3 flex flex-wrap items-center gap-3">
          {/* Search */}
          <div className="flex items-center gap-2 flex-1 min-w-48">
            <span className="text-slate-400 text-sm">🔍</span>
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search actions, actors, departments…"
              className="flex-1 text-sm border-0 focus:outline-none bg-transparent text-slate-700 placeholder-slate-400"
            />
          </div>

          <div className="h-5 w-px bg-slate-200"/>

          {/* Event type filter */}
          <div className="flex items-center gap-1.5 flex-wrap">
            {EVENT_TYPES.map((t) => (
              <button
                key={t}
                onClick={() => setFilter(t)}
                className={`text-xs font-medium px-2.5 py-1 rounded-full border transition ${
                  filter === t
                    ? "bg-blue-600 text-white border-blue-600"
                    : "bg-white text-slate-600 border-slate-200 hover:border-slate-300"
                }`}
              >
                {t}
              </button>
            ))}
          </div>

          <div className="h-5 w-px bg-slate-200"/>

          {/* Limit */}
          <select
            value={limit}
            onChange={(e) => setLimit(Number(e.target.value))}
            className="text-xs border border-slate-200 rounded-lg px-2 py-1 text-slate-600 focus:outline-none"
          >
            {[50, 100, 200, 500].map((v) => (
              <option key={v} value={v}>Last {v}</option>
            ))}
          </select>

          <button
            onClick={fetchLogs}
            className="text-xs font-medium border border-slate-200 px-3 py-1.5 rounded-lg hover:bg-slate-50 transition flex items-center gap-1.5"
          >
            🔄 Refresh
          </button>
        </div>

        {error && (
          <div className="bg-amber-50 border border-amber-200 text-amber-800 text-sm rounded-lg px-4 py-3">
            ⚠️ {error}
          </div>
        )}

        {/* Table + Detail Panel */}
        <div className="flex flex-1 overflow-hidden gap-4">
          {/* Log Table */}
          <div className="flex-1 card overflow-hidden flex flex-col">
            {loading ? (
              <div className="flex-1 flex items-center justify-center gap-2 text-slate-400">
                <span className="w-5 h-5 border-2 border-slate-300 border-t-transparent rounded-full animate-spin"/>
                <span className="text-sm">Loading audit trail…</span>
              </div>
            ) : filtered.length === 0 ? (
              <div className="flex-1 flex flex-col items-center justify-center text-slate-400">
                <span className="text-4xl mb-3">📭</span>
                <p className="text-sm font-medium">No audit events found</p>
                <p className="text-xs mt-1">Make API calls to generate audit log entries</p>
              </div>
            ) : (
              <div className="overflow-y-auto">
                <table className="w-full text-xs">
                  <thead className="sticky top-0 bg-slate-50 border-b border-slate-200 z-10">
                    <tr>
                      <th className="text-left py-2.5 px-4 text-slate-500 font-medium w-32">Time</th>
                      <th className="text-left py-2.5 px-3 text-slate-500 font-medium w-32">Event Type</th>
                      <th className="text-left py-2.5 px-3 text-slate-500 font-medium">Action</th>
                      <th className="text-left py-2.5 px-3 text-slate-500 font-medium w-24">Actor</th>
                      <th className="text-left py-2.5 px-3 text-slate-500 font-medium w-20">Dept</th>
                      <th className="text-left py-2.5 px-3 text-slate-500 font-medium w-20">Model</th>
                      <th className="text-left py-2.5 px-3 text-slate-500 font-medium w-16">Latency</th>
                    </tr>
                  </thead>
                  <tbody>
                    {filtered.map((log) => {
                      const s = evStyle(log.event_type);
                      const isSelected = selected?.id === log.id;
                      return (
                        <tr
                          key={log.id}
                          onClick={() => setSelected(isSelected ? null : log)}
                          className={`border-b border-slate-100 cursor-pointer transition ${
                            isSelected ? "bg-blue-50" : "hover:bg-slate-50"
                          }`}
                        >
                          <td className="py-2 px-4 font-mono text-slate-500 whitespace-nowrap">
                            {formatRelativeTime(log.timestamp)}
                          </td>
                          <td className="py-2 px-3">
                            <span className={`inline-flex items-center gap-1 text-[11px] font-medium px-2 py-0.5 rounded-full ${s.bg} ${s.text}`}>
                              <span className={`w-1.5 h-1.5 rounded-full ${s.dot}`}/>
                              {log.event_type}
                            </span>
                          </td>
                          <td className="py-2 px-3 text-slate-700 max-w-xs truncate">{log.action}</td>
                          <td className="py-2 px-3 text-slate-500 font-mono truncate">{log.actor_id || "—"}</td>
                          <td className="py-2 px-3 text-slate-500 uppercase text-[11px]">{log.department || "—"}</td>
                          <td className="py-2 px-3 text-[11px] text-slate-500 truncate">
                            {log.model_used ? log.model_used.split("/").pop()?.slice(0, 12) : "—"}
                          </td>
                          <td className="py-2 px-3 text-slate-500 font-mono">
                            {log.latency_ms != null ? `${log.latency_ms.toFixed(0)}ms` : "—"}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {/* Detail Panel */}
          {selected && (
            <div className="w-72 shrink-0 card p-4 overflow-y-auto space-y-4">
              <div className="flex items-center justify-between">
                <h3 className="text-sm font-semibold text-slate-900">Event Detail</h3>
                <button onClick={() => setSelected(null)} className="text-slate-400 hover:text-slate-600 text-lg">×</button>
              </div>

              <div className={`text-xs font-medium px-2 py-1 rounded-full inline-flex items-center gap-1.5 ${evStyle(selected.event_type).bg} ${evStyle(selected.event_type).text}`}>
                <span className={`w-2 h-2 rounded-full ${evStyle(selected.event_type).dot}`}/>
                {selected.event_type}
              </div>

              <DetailRow label="Action"     value={selected.action} />
              <DetailRow label="Timestamp"  value={new Date(selected.timestamp).toLocaleString("en-IN")} />
              <DetailRow label="Actor"      value={selected.actor_id || "system"} />
              <DetailRow label="Role"       value={selected.actor_role || "—"} />
              <DetailRow label="Department" value={selected.department || "—"} />
              <DetailRow label="Model"      value={selected.model_used || "—"} />
              <DetailRow label="Tier"       value={selected.model_tier || "—"} />
              <DetailRow label="Latency"    value={selected.latency_ms != null ? `${selected.latency_ms.toFixed(1)}ms` : "—"} />

              {/* Details JSON */}
              {Object.keys(selected.details || {}).length > 0 && (
                <div>
                  <p className="text-xs font-medium text-slate-500 mb-1.5">Details</p>
                  <pre className="text-[10px] bg-slate-50 rounded-lg p-2 overflow-x-auto text-slate-700 leading-relaxed">
                    {JSON.stringify(selected.details, null, 2)}
                  </pre>
                </div>
              )}

              {/* Hash Chain */}
              <div>
                <p className="text-xs font-medium text-slate-500 mb-1.5">🔐 Hash Chain</p>
                <div className="space-y-1.5">
                  <div>
                    <p className="text-[9px] text-slate-400">Entry Hash</p>
                    <p className="font-mono text-[9px] text-slate-600 break-all bg-slate-50 rounded p-1.5">{selected.entry_hash}</p>
                  </div>
                </div>
                <p className="text-[9px] text-slate-400 mt-1.5 italic">
                  SHA-256 chained to previous entry. Tamper-proof by design.
                </p>
              </div>
            </div>
          )}
        </div>
      </div>
    </AppShell>
  );
}

function DetailRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex flex-col gap-0.5">
      <span className="text-[10px] font-medium text-slate-400 uppercase tracking-wide">{label}</span>
      <span className="text-xs text-slate-800 break-words">{value}</span>
    </div>
  );
}
