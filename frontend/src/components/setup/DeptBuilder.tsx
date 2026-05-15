"use client";

import { useState, useRef, useEffect } from "react";
import { Send, X, Building2, Sparkles, CheckCircle2, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { configService } from "@/services/config.service";
import type { Department } from "@/services/config.service";

interface Message {
  role: "user" | "agent";
  content: string;
  depts?: Department[];
}

interface DeptBuilderProps {
  token: string;
  departments: Department[];
  onDeptsUpdated: (depts: Department[]) => void;
  onFinalize: () => void;
}

// Neutral, hospital-type-based starters — no specific dept names
const HOSPITAL_STARTERS = [
  "We are a multi-specialty hospital with emergency care, surgery, and oncology",
  "Small rural clinic with general medicine, pharmacy, and maternity ward",
  "Specialty cardiac center with cardiology, cardiac ICU, cath lab, and cardiac rehab",
  "Children's hospital with pediatrics, NICU, pediatric surgery, and child psychiatry",
];

export function DeptBuilder({ token, departments, onDeptsUpdated, onFinalize }: DeptBuilderProps) {
  const [messages, setMessages] = useState<Message[]>([
    {
      role: "agent",
      content:
        "Welcome! Describe your hospital and I'll configure all your departments as dedicated AI agents.\n\n" +
        "Just tell me naturally — what type of facility you are and what departments you run. " +
        "Every department you mention will get its own AI agent, data tables, and dashboard.\n\n" +
        "Example: 'We are a 200-bed general hospital with emergency, ICU, surgery, pharmacy, and a dialysis unit'",
    },
  ]);
  const [input, setInput] = useState("");
  const [isSending, setIsSending] = useState(false);
  const [deletingSlug, setDeletingSlug] = useState<string | null>(null);
  const [localDepts, setLocalDepts] = useState<Department[]>(departments);
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => { bottomRef.current?.scrollIntoView({ behavior: "smooth" }); }, [messages]);
  useEffect(() => { setLocalDepts(departments); }, [departments]);

  const send = async (text: string) => {
    if (!text.trim() || isSending) return;
    const userMsg = text.trim();
    setInput("");
    setMessages((m) => [...m, { role: "user", content: userMsg }]);
    setIsSending(true);
    try {
      const res = await configService.chat(userMsg, token);
      const agentContent = res.message ?? "Departments processed.";
      const newDepts = (res.result as { registered?: Department[] })?.registered ?? [];
      if (newDepts.length > 0) {
        const merged = [...localDepts, ...newDepts.filter((nd) => !localDepts.find((d) => d.slug === nd.slug))];
        setLocalDepts(merged);
        onDeptsUpdated(merged);
      }
      setMessages((m) => [...m, { role: "agent", content: agentContent, depts: newDepts }]);
    } catch {
      setMessages((m) => [...m, { role: "agent", content: "Sorry, something went wrong. Please try again." }]);
    } finally {
      setIsSending(false);
    }
  };

  const handleDelete = async (slug: string) => {
    setDeletingSlug(slug);
    try {
      await configService.deleteDepartment(slug, token);
      const updated = localDepts.filter((d) => d.slug !== slug);
      setLocalDepts(updated);
      onDeptsUpdated(updated);
      setMessages((m) => [...m, {
        role: "agent",
        content: `Removed department '${slug}'. You can add it back anytime.`,
      }]);
    } catch {
      setMessages((m) => [...m, { role: "agent", content: "Failed to remove department. Try again." }]);
    } finally {
      setDeletingSlug(null);
    }
  };

  return (
    <div className="flex flex-col gap-4">
      {/* Registered dept chips with delete */}
      {localDepts.length > 0 && (
        <div className="rounded-xl border border-border/60 bg-muted/30 p-3">
          <p className="text-xs font-medium text-muted-foreground mb-2">
            <Building2 className="inline h-3.5 w-3.5 mr-1" />
            Registered departments ({localDepts.length}) — hover to remove
          </p>
          <div className="flex flex-wrap gap-1.5">
            {localDepts.map((d) => (
              <Badge key={d.slug} variant="secondary" className="text-xs gap-1 group pr-1">
                <Sparkles className="h-2.5 w-2.5 text-primary" />
                {d.display_name}
                <button
                  onClick={() => handleDelete(d.slug)}
                  disabled={deletingSlug === d.slug}
                  className="ml-1 rounded-full opacity-0 group-hover:opacity-100 hover:bg-destructive/20 hover:text-destructive transition-all p-0.5"
                  title={`Remove ${d.display_name}`}
                >
                  {deletingSlug === d.slug
                    ? <span className="h-2.5 w-2.5 animate-spin inline-block border border-current rounded-full border-t-transparent" />
                    : <X className="h-2.5 w-2.5" />}
                </button>
              </Badge>
            ))}
          </div>
        </div>
      )}

      {/* Chat window */}
      <div className="rounded-xl border border-border/60 bg-card overflow-hidden">
        <div className="max-h-64 overflow-y-auto p-3 space-y-3">
          {messages.map((msg, i) => (
            <div key={i} className={`flex gap-2 ${msg.role === "user" ? "justify-end" : "justify-start"}`}>
              {msg.role === "agent" && (
                <div className="h-6 w-6 rounded-full bg-primary/10 flex items-center justify-center shrink-0 mt-0.5">
                  <Sparkles className="h-3 w-3 text-primary" />
                </div>
              )}
              <div className={[
                "max-w-[80%] rounded-xl px-3 py-2 text-xs leading-relaxed whitespace-pre-wrap",
                msg.role === "user" ? "bg-primary text-primary-foreground" : "bg-muted text-foreground",
              ].join(" ")}>
                {msg.content}
                {msg.depts && msg.depts.length > 0 && (
                  <div className="flex flex-wrap gap-1 mt-2">
                    {msg.depts.map((d) => (
                      <span key={d.slug} className="inline-flex items-center gap-0.5 rounded-md bg-green-500/10 text-green-600 px-1.5 py-0.5 text-[10px] font-medium">
                        <CheckCircle2 className="h-2.5 w-2.5" /> {d.display_name}
                      </span>
                    ))}
                  </div>
                )}
              </div>
            </div>
          ))}
          {isSending && (
            <div className="flex gap-2">
              <div className="h-6 w-6 rounded-full bg-primary/10 flex items-center justify-center">
                <Sparkles className="h-3 w-3 text-primary animate-pulse" />
              </div>
              <div className="rounded-xl bg-muted px-3 py-2 text-xs text-muted-foreground">
                Configuring departments…
              </div>
            </div>
          )}
          <div ref={bottomRef} />
        </div>

        {/* Input */}
        <div className="border-t border-border/60 p-2 flex gap-2">
          <input
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && !e.shiftKey && send(input)}
            placeholder="Describe your hospital departments naturally…"
            className="flex-1 bg-transparent text-xs outline-none placeholder:text-muted-foreground px-1"
            disabled={isSending}
          />
          <Button size="sm" className="h-7 w-7 p-0 shrink-0" onClick={() => send(input)} disabled={!input.trim() || isSending}>
            <Send className="h-3 w-3" />
          </Button>
        </div>
      </div>

      {/* Hospital type starters */}
      <div>
        <p className="text-[10px] text-muted-foreground mb-1.5">Hospital type examples:</p>
        <div className="flex flex-col gap-1.5">
          {HOSPITAL_STARTERS.map((s) => (
            <button
              key={s}
              onClick={() => send(s)}
              disabled={isSending}
              className="text-left text-[10px] rounded-lg border border-border/60 px-2.5 py-1.5 hover:bg-accent/50 transition-colors text-muted-foreground hover:text-foreground"
            >
              {s}
            </button>
          ))}
        </div>
      </div>

      {/* Clear all */}
      {localDepts.length > 0 && (
        <div className="flex gap-2">
          <Button onClick={onFinalize} className="flex-1 gap-2">
            <CheckCircle2 className="h-4 w-4" />
            Lock Departments & Continue to Data Import
          </Button>
          <Button
            variant="outline"
            size="sm"
            className="gap-1 text-destructive hover:text-destructive"
            onClick={() => send("Remove all departments and start over")}
            disabled={isSending}
            title="Start over"
          >
            <Trash2 className="h-3.5 w-3.5" />
          </Button>
        </div>
      )}
    </div>
  );
}
