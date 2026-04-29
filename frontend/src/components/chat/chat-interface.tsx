"use client";

import { useState, useRef, useEffect } from "react";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { chatService } from "@/services/chat.service";
import { orchestratorService } from "@/services/orchestrator.service";
import { cn } from "@/lib/utils";
import { Bot, User, Send, Loader2, X, MessageSquare, Zap, Brain, Clock, Sparkles, MessageCircle } from "lucide-react";

interface Message {
  id: string;
  role: "user" | "assistant";
  content: string;
  timestamp: string;
  meta?: { model?: string; tier?: string; latency?: number; complexity?: number; path?: string };
  isConversation?: boolean;
}

// Keywords that should always go through the agent orchestrator, never the plain chat LLM
const AGENT_TRIGGERS = [
  "add", "create", "hire", "onboard", "register", "new doctor", "new nurse",
  "new staff", "new employee", "icu", "bed", "beds", "surgery", "pharmacy", "drug",
  "patient", "schedule", "billing", "finance", "escalat", "available", "capacity",
  "ventilator", "staff", "nurse", "doctor", "how many",
];

function isAgentQuery(text: string): boolean {
  const lower = text.toLowerCase();
  return AGENT_TRIGGERS.some((t) => lower.includes(t));
}

export function ChatInterface() {
  const [open, setOpen] = useState(false);
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [mode, setMode] = useState<"chat" | "orchestrate">("chat");
  const [sessionId, setSessionId] = useState<string | null>(null);
  const messagesEndRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  const addAssistantMessage = (content: string, meta?: Message["meta"], isConversation?: boolean) => {
    setMessages((prev) => [...prev, {
      id: (Date.now() + 1).toString(),
      role: "assistant",
      content,
      timestamp: new Date().toISOString(),
      meta,
      isConversation,
    }]);
  };

  const sendMessage = async () => {
    if (!input.trim() || loading) return;
    const text = input.trim();
    const userMsg: Message = {
      id: Date.now().toString(),
      role: "user",
      content: text,
      timestamp: new Date().toISOString(),
    };
    setMessages((prev) => [...prev, userMsg]);
    setInput("");
    setLoading(true);

    // Always use orchestrate path when:
    // 1. An active HR/DB session is running, OR
    // 2. The message looks like an agent task
    const useOrchestrate = sessionId !== null || mode === "orchestrate" || isAgentQuery(text);

    try {
      if (!useOrchestrate) {
        const res = await chatService.sendMessage({ message: text });
        addAssistantMessage(
          res.response,
          { model: res.model_used, tier: res.tier, latency: res.latency_ms, complexity: res.complexity_score },
        );
      } else {
        const res = await orchestratorService.process({
          query: text,
          session_id: sessionId ?? undefined,
        });

        // Track or clear conversation session
        if (res.status === "conversation" && res.session_id) {
          setSessionId(res.session_id);
          // Auto-switch UI to orchestrate mode so user sees the right context
          setMode("orchestrate");
        } else if ((res.status === "success" || res.status === "error") && sessionId) {
          setSessionId(null);
        }

        // Format content based on response type
        let content: string;

        if (res.status === "access_denied") {
          // Format access denial as user-friendly message
          content = `🚫 Access Denied\n\n${res.error || "You don't have permission to access this resource."}\n\n${res.help || "Contact your department head if you need access."}`;
        } else {
          // Standard content extraction
          content =
            res.message ||
            res.response ||
            (res.agent_result?.message ? String(res.agent_result.message) : null) ||
            res.plan?.plan_summary ||
            JSON.stringify(res.agent_result || res, null, 2);
        }

        addAssistantMessage(
          content,
          { model: res.model_used, tier: res.tier, latency: res.latency_ms, complexity: res.complexity_score, path: res.path },
          res.status === "conversation",
        );
      }
    } catch (error: any) {
      const errorMsg = error?.response?.data?.detail || error?.message || "Unknown error";
      console.error("Chat error:", error);
      addAssistantMessage(
        `Sorry, I couldn't process your request: ${errorMsg}\n\nMake sure the backend is running on http://localhost:8000`
      );
    } finally {
      setLoading(false);
    }
  };

  if (!open) {
    return (
      <Button
        onClick={() => setOpen(true)}
        className="fixed bottom-6 right-6 h-14 w-14 rounded-full shadow-2xl z-50 animate-pulse-glow"
        size="icon"
      >
        <MessageSquare className="h-6 w-6" />
      </Button>
    );
  }

  return (
    <Card className="fixed bottom-6 right-6 w-[420px] h-[600px] flex flex-col z-50 shadow-2xl border-border/80 animate-fade-in-up">
      {/* Header */}
      <div className="flex items-center justify-between px-4 py-3 border-b border-border">
        <div className="flex items-center gap-2">
          <div className="h-8 w-8 rounded-lg bg-primary/10 flex items-center justify-center">
            <Bot className="h-4 w-4 text-primary" />
          </div>
          <div>
            <p className="text-sm font-semibold">Clinical AI Assistant</p>
            <p className="text-[10px] text-muted-foreground">
              {sessionId ? "🟢 Active conversation session" : "Dual-model routing active"}
            </p>
          </div>
        </div>
        <div className="flex items-center gap-1">
          <Button variant={mode === "chat" ? "default" : "ghost"} size="sm" className="h-7 text-[10px] px-2" onClick={() => setMode("chat")}>
            <Zap className="h-3 w-3 mr-1" />Chat
          </Button>
          <Button variant={mode === "orchestrate" ? "default" : "ghost"} size="sm" className="h-7 text-[10px] px-2" onClick={() => setMode("orchestrate")}>
            <Brain className="h-3 w-3 mr-1" />Agent
          </Button>
          <Button variant="ghost" size="icon" className="h-7 w-7" onClick={() => setOpen(false)}>
            <X className="h-4 w-4" />
          </Button>
        </div>
      </div>

      {/* Messages */}
      <div className="flex-1 p-4 overflow-y-auto scroll-smooth">
        {messages.length === 0 && (
          <div className="flex flex-col items-center justify-center h-full text-center gap-3">
            <Sparkles className="h-10 w-10 text-primary/40" />
            <p className="text-sm text-muted-foreground">Ask me anything about clinical operations</p>
            <div className="flex flex-wrap gap-1.5 justify-center">
              {["ICU bed status", "Add new doctor", "Drug interactions"].map((s) => (
                <button
                  key={s}
                  onClick={() => { setInput(s); setMode("orchestrate"); }}
                  className="text-[11px] px-2.5 py-1 rounded-full border border-border hover:bg-accent transition-colors"
                >
                  {s}
                </button>
              ))}
            </div>
          </div>
        )}
        <div className="space-y-4">
          {messages.map((msg) => (
            <div key={msg.id} className={cn("flex gap-2", msg.role === "user" ? "justify-end" : "justify-start")}>
              {msg.role === "assistant" && (
                <div className={cn("h-7 w-7 rounded-lg flex items-center justify-center shrink-0 mt-0.5",
                  msg.isConversation ? "bg-chart-3/10" : "bg-primary/10"
                )}>
                  {msg.isConversation
                    ? <MessageCircle className="h-3.5 w-3.5 text-chart-3" />
                    : <Bot className="h-3.5 w-3.5 text-primary" />}
                </div>
              )}
              <div className={cn("max-w-[85%] rounded-xl px-3.5 py-2.5",
                msg.role === "user" ? "bg-primary text-primary-foreground" : "bg-muted"
              )}>
                <p className="text-sm whitespace-pre-wrap">{msg.content}</p>
                {msg.meta && (
                  <div className="flex flex-wrap gap-1.5 mt-2">
                    {msg.meta.model && <Badge variant="outline" className="text-[9px] h-4 bg-background/50">{msg.meta.model.split("/").pop()}</Badge>}
                    {msg.meta.tier && <Badge variant="outline" className="text-[9px] h-4 bg-background/50">{msg.meta.tier}</Badge>}
                    {msg.meta.latency && <Badge variant="outline" className="text-[9px] h-4 bg-background/50 gap-0.5"><Clock className="h-2.5 w-2.5" />{Math.round(msg.meta.latency)}ms</Badge>}
                    {msg.meta.path === "mcp" && <Badge variant="outline" className="text-[9px] h-4 bg-emerald-500/10 text-emerald-600 border-emerald-500/30">⚡ MCP</Badge>}
                    {msg.meta.path === "sql_fallback" && <Badge variant="outline" className="text-[9px] h-4 bg-amber-500/10 text-amber-600 border-amber-500/30">SQL</Badge>}
                    {msg.meta.path === "early_route" && <Badge variant="outline" className="text-[9px] h-4 bg-background/50">direct</Badge>}
                    {msg.isConversation && <Badge variant="outline" className="text-[9px] h-4 bg-chart-3/10 text-chart-3 border-chart-3/30">conversation</Badge>}
                  </div>
                )}
              </div>
              {msg.role === "user" && (
                <div className="h-7 w-7 rounded-lg bg-chart-2/10 flex items-center justify-center shrink-0 mt-0.5">
                  <User className="h-3.5 w-3.5 text-chart-2" />
                </div>
              )}
            </div>
          ))}
          {loading && (
            <div className="flex gap-2">
              <div className="h-7 w-7 rounded-lg bg-primary/10 flex items-center justify-center">
                <Bot className="h-3.5 w-3.5 text-primary" />
              </div>
              <div className="bg-muted rounded-xl px-4 py-3">
                <Loader2 className="h-4 w-4 animate-spin text-muted-foreground" />
              </div>
            </div>
          )}
          <div ref={messagesEndRef} className="h-1" />
        </div>
      </div>

      {/* Input */}
      <div className="p-3 border-t border-border">
        <div className="flex items-end gap-2">
          <Textarea
            placeholder={sessionId ? "Reply to continue the conversation..." : mode === "chat" ? "Ask a clinical question..." : "Describe a workflow task..."}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); sendMessage(); } }}
            className="min-h-[40px] max-h-[100px] resize-none text-sm"
            rows={1}
          />
          <Button size="icon" className="h-10 w-10 shrink-0" onClick={sendMessage} disabled={loading || !input.trim()}>
            {loading ? <Loader2 className="h-4 w-4 animate-spin" /> : <Send className="h-4 w-4" />}
          </Button>
        </div>
        <p className="text-[10px] text-muted-foreground mt-1.5 text-center">
          {sessionId
            ? <span className="text-chart-3 font-medium">HR session active — answer each question</span>
            : <>Mode: <span className="font-medium">{mode === "chat" ? "Direct Chat" : "Agent Orchestration"}</span>{mode === "orchestrate" && " · Requires auth"}</>
          }
        </p>
      </div>
    </Card>
  );
}
