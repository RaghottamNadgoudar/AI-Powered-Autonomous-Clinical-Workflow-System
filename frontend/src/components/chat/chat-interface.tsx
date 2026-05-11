"use client";

import { useState, useRef, useEffect } from "react";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { orchestratorService } from "@/services/orchestrator.service";
import { cn } from "@/lib/utils";
import { Bot, User, Send, Loader2, X, MessageSquare, Clock, Sparkles, MessageCircle } from "lucide-react";

interface Message {
  id: string;
  role: "user" | "assistant";
  content: string;
  timestamp: string;
  meta?: { model?: string; tier?: string; latency?: number; complexity?: number; path?: string; routed_to?: string };
  isConversation?: boolean;
}

export function ChatInterface() {
  const [open, setOpen] = useState(false);
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const messagesEndRef = useRef<HTMLDivElement>(null);
  // No random UUID on mount — sessionId is only set when a real
  // wizard session starts (status === 'conversation' with a session_id)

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

  // Build conversation history from messages (last 5 exchanges)
  const buildConversationHistory = () => {
    const history: Array<{user_message: string; assistant_message: string; routed_to?: string; timestamp: string}> = [];
    
    // Loop through messages in pairs (user, assistant)
    for (let i = 0; i < messages.length - 1; i += 2) {
      if (messages[i].role === "user" && messages[i + 1]?.role === "assistant") {
        history.push({
          user_message: messages[i].content,
          assistant_message: messages[i + 1].content,
          routed_to: messages[i + 1].meta?.routed_to || messages[i + 1].meta?.path || "unknown",
          timestamp: messages[i + 1].timestamp,
        });
      }
    }
    
    console.log("[ChatInterface] Built conversation history:", history);
    
    // Return last 5 exchanges
    return history.slice(-5);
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

    try {
      // All queries go through the orchestrator — it uses LLM-based
      // dynamic classification to route to the right agent/department.
      // No frontend keyword matching needed.
      const conversationHistory = buildConversationHistory();
      console.log("[ChatInterface] Sending request with history:", {
        query: text,
        historyLength: conversationHistory.length,
        history: conversationHistory
      });
      
      const res = await orchestratorService.process({
        query: text,
        // Only send session_id when an active wizard session exists.
        // Sending null/undefined means the backend skips the session
        // passthrough and uses normal LLM orchestrator routing.
        session_id: sessionId ?? undefined,
        conversation_history: conversationHistory,
      });

      // Track or clear conversation session (multi-turn wizard flows)
      if (res.status === "conversation" && res.session_id) {
        // Backend started a wizard — store its session_id so follow-ups
        // go straight back to the same agent without re-routing
        setSessionId(res.session_id);
      } else if (res.status === "success" || res.status === "error") {
        // Wizard finished (or error) — clear session so next message
        // goes through the normal orchestrator routing
        setSessionId(null);
      }

      // Format content based on response type
      let content: string;

      if (res.status === "access_denied") {
        content = `🚫 Access Denied\n\n${res.error || "You don't have permission to access this resource."}\n\n${res.help || "Contact your department head if you need access."}`;
      } else {
        // Standard content extraction — try multiple fields
        content =
          res.message ||
          res.response ||
          (res.agent_result?.message ? String(res.agent_result.message) : null) ||
          res.plan?.plan_summary ||
          JSON.stringify(res.agent_result || res, null, 2);
      }

      addAssistantMessage(
        content,
        { 
          model: res.model_used, 
          tier: res.tier, 
          latency: res.latency_ms, 
          complexity: res.complexity_score, 
          path: res.path,
          routed_to: (res as any).usage?.routed_to || res.path,  // Track routing for context
        },
        res.status === "conversation",
      );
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
              {sessionId ? "🟢 Active conversation session" : "AI-powered routing active"}
            </p>
          </div>
        </div>
        <Button variant="ghost" size="icon" className="h-7 w-7" onClick={() => setOpen(false)}>
          <X className="h-4 w-4" />
        </Button>
      </div>

      {/* Messages */}
      <div className="flex-1 p-4 overflow-y-auto scroll-smooth">
        {messages.length === 0 && (
          <div className="flex flex-col items-center justify-center h-full text-center gap-3">
            <Sparkles className="h-10 w-10 text-primary/40" />
            <p className="text-sm text-muted-foreground">Ask me anything about clinical operations</p>
            <div className="flex flex-wrap gap-1.5 justify-center">
              {["Who is the physician for ER-00001?", "ICU bed status", "Add new doctor"].map((s) => (
                <button
                  key={s}
                  onClick={() => setInput(s)}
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
                <p className="text-sm whitespace-pre-wrap">{
                  msg.content.split(/(https?:\/\/[^\s]+)/g).map((part, idx) =>
                    /^https?:\/\//.test(part) ? (
                      <a key={idx} href={part} target="_blank" rel="noopener noreferrer"
                         className="text-blue-500 underline hover:text-blue-400 break-all"
                         onClick={(e) => e.stopPropagation()}
                      >{part.includes('/pdf') ? '📥 Download Prescription PDF' : part}</a>
                    ) : part
                  )
                }</p>
                {msg.meta && (
                  <div className="flex flex-wrap gap-1.5 mt-2">
                    {msg.meta.model && <Badge variant="outline" className="text-[9px] h-4 bg-background/50">{msg.meta.model.split("/").pop()}</Badge>}
                    {msg.meta.tier && <Badge variant="outline" className="text-[9px] h-4 bg-background/50">{msg.meta.tier}</Badge>}
                    {msg.meta.latency && <Badge variant="outline" className="text-[9px] h-4 bg-background/50 gap-0.5"><Clock className="h-2.5 w-2.5" />{Math.round(msg.meta.latency)}ms</Badge>}
                    {msg.meta.path === "gemini_flash" && <Badge variant="outline" className="text-[9px] h-4 bg-emerald-500/10 text-emerald-600 border-emerald-500/30">⚡ Flash</Badge>}
                    {msg.meta.path === "deepseek_r1" && <Badge variant="outline" className="text-[9px] h-4 bg-blue-500/10 text-blue-600 border-blue-500/30">🧠 R1</Badge>}
                    {msg.meta.path === "mcp" && <Badge variant="outline" className="text-[9px] h-4 bg-violet-500/10 text-violet-600 border-violet-500/30">🔗 MCP</Badge>}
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
            placeholder={sessionId ? "Reply to continue the conversation..." : "Ask a clinical question..."}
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
            ? <span className="text-chart-3 font-medium">Active session — answer each question</span>
            : <>AI routes your query to the right department automatically</>
          }
        </p>
      </div>
    </Card>
  );
}
