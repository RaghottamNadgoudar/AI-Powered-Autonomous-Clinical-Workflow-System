"use client";

import { useState, useRef, useEffect } from "react";
import { Send, UserPlus, Sparkles, Loader2, CheckCircle2, AlertCircle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import apiClient from "@/lib/api-client";

interface Message {
  role: "user" | "assistant";
  content: string;
}

export function StaffBuilder({
  token,
  onStaffCreated,
}: {
  token: string;
  onStaffCreated?: () => void;
}) {
  const [messages, setMessages] = useState<Message[]>([
    {
      role: "assistant",
      content: "I'm the HR Agent. I can help you onboard your hospital staff. Who would you like to add first? (e.g. 'Create a new ICU Doctor')",
    },
  ]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const scrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    scrollRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  const sendMessage = async () => {
    if (!input.trim() || loading) return;

    const userMsg = input.trim();
    setInput("");
    setMessages((prev) => [...prev, { role: "user", content: userMsg }]);
    setLoading(true);

    try {
      const res = await apiClient.post(
        "/api/orchestrate",
        { query: userMsg, session_id: sessionId },
        { headers: { Authorization: `Bearer ${token}` } }
      );

      const data = res.data;
      
      // Handle the specialized orchestrator response format
      let assistantContent = "";
      
      if (data.status === "conversation") {
        setSessionId(data.session_id);
        assistantContent = data.message;
      } else if (data.agent_result?.message) {
        assistantContent = data.agent_result.message;
        // If it was a success message, notify parent
        if (data.agent_result.status === "success") {
          onStaffCreated?.();
          setSessionId(null); // Reset session for next person
        }
      } else {
        assistantContent = "Staff member processed successfully.";
      }

      setMessages((prev) => [...prev, { role: "assistant", content: assistantContent }]);
    } catch (err: any) {
      setMessages((prev) => [
        ...prev,
        { role: "assistant", content: `Error: ${err.response?.data?.detail || "Could not reach HR Agent"}` },
      ]);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="flex flex-col h-[400px] border border-border/60 rounded-xl bg-background overflow-hidden">
      {/* Header */}
      <div className="px-4 py-2 border-b border-border/50 bg-muted/30 flex items-center justify-between">
        <div className="flex items-center gap-2">
          <UserPlus className="h-4 w-4 text-primary" />
          <span className="text-xs font-semibold">HR Onboarding Chat</span>
        </div>
        <Badge variant="outline" className="text-[10px] bg-background">
          HR Agent Active
        </Badge>
      </div>

      {/* Messages */}
      <div className="flex-1 overflow-y-auto p-4 space-y-4">
        {messages.map((m, i) => (
          <div
            key={i}
            className={`flex ${m.role === "user" ? "justify-end" : "justify-start"}`}
          >
            <div
              className={`max-w-[85%] rounded-2xl px-3 py-2 text-sm ${
                m.role === "user"
                  ? "bg-primary text-primary-foreground rounded-tr-none"
                  : "bg-muted border border-border/40 rounded-tl-none"
              }`}
            >
              <p className="whitespace-pre-wrap leading-relaxed">{m.content}</p>
            </div>
          </div>
        ))}
        {loading && (
          <div className="flex justify-start">
            <div className="bg-muted border border-border/40 rounded-2xl rounded-tl-none px-3 py-2">
              <Loader2 className="h-4 w-4 animate-spin text-muted-foreground" />
            </div>
          </div>
        )}
        <div ref={scrollRef} />
      </div>

      {/* Input */}
      <div className="p-3 border-t border-border/50 bg-muted/10">
        <div className="relative">
          <input
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && sendMessage()}
            placeholder="Type 'Create doctor' or reply to HR Agent..."
            className="w-full bg-background border border-border rounded-lg pl-3 pr-10 py-2 text-sm outline-none focus:ring-2 focus:ring-primary/40 transition-all"
            disabled={loading}
          />
          <button
            onClick={sendMessage}
            disabled={loading || !input.trim()}
            className="absolute right-1.5 top-1.5 p-1 rounded-md bg-primary text-primary-foreground disabled:opacity-50 disabled:cursor-not-allowed hover:brightness-110 transition-all"
          >
            <Send className="h-4 w-4" />
          </button>
        </div>
      </div>
    </div>
  );
}
