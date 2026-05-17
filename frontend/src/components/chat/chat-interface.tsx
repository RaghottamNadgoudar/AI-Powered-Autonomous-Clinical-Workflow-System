"use client";

import { useState, useRef, useEffect } from "react";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { orchestratorService } from "@/services/orchestrator.service";
import { cn } from "@/lib/utils";
import {
  Bot, User, Send, Loader2, X, MessageSquare, Clock,
  Sparkles, MessageCircle, Maximize2, Minimize2, Square
} from "lucide-react";
import { WizardFormModal } from "./wizard-form-modal";
import { PatientSearch } from "@/components/ui/patient-search";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import rehypeRaw from "rehype-raw";

interface Message {
  id: string;
  role: "user" | "assistant";
  content: string;
  timestamp: string;
  meta?: {
    model?: string;
    tier?: string;
    latency?: number;
    complexity?: number;
    path?: string;
    routed_to?: string;
  };
  isConversation?: boolean;
}

interface WizardState {
  department: string;
  sessionId: string;
  wizardDef: any;
  firstMessage: string;
}

type ChatSize = "compact" | "large" | "fullscreen";

const sizeConfig: Record<ChatSize, string> = {
  compact:    "fixed bottom-6 right-6 w-[420px] h-[600px] rounded-xl",
  large:      "fixed bottom-4 right-4 w-[50vw] h-[70vh] rounded-xl",
  fullscreen: "fixed inset-0 w-full h-full rounded-none",
};

// ── Enhanced Markdown Renderer ────────────────────────────────────────────────
// Uses react-markdown for full markdown support with custom styling
function MarkdownRenderer({ content }: { content: string }) {
  return (
    <ReactMarkdown
      remarkPlugins={[remarkGfm]}
      rehypePlugins={[rehypeRaw]}
      components={{
        // Headers
        h1: ({ node, ...props }) => (
          <h1 className="text-lg font-bold mt-4 mb-2 text-foreground" {...props} />
        ),
        h2: ({ node, ...props }) => (
          <h2 className="text-base font-bold mt-3 mb-2 text-foreground" {...props} />
        ),
        h3: ({ node, ...props }) => (
          <h3 className="text-sm font-semibold mt-2 mb-1 text-primary" {...props} />
        ),
        h4: ({ node, ...props }) => (
          <h4 className="text-sm font-semibold mt-2 mb-1 text-foreground" {...props} />
        ),
        // Paragraphs
        p: ({ node, ...props }) => (
          <p className="mb-2 leading-relaxed" {...props} />
        ),
        // Lists
        ul: ({ node, ...props }) => (
          <ul className="list-disc list-inside mb-2 space-y-1" {...props} />
        ),
        ol: ({ node, ...props }) => (
          <ol className="list-decimal list-inside mb-2 space-y-1" {...props} />
        ),
        li: ({ node, ...props }) => (
          <li className="text-[12px] leading-relaxed" {...props} />
        ),
        // Code
        code: ({ node, inline, ...props }: any) =>
          inline ? (
            <code
              className="rounded bg-black/20 px-1.5 py-0.5 font-mono text-[11px] text-primary"
              {...props}
            />
          ) : (
            <code
              className="block rounded-lg bg-black/30 p-3 font-mono text-[11px] overflow-x-auto my-2"
              {...props}
            />
          ),
        pre: ({ node, ...props }) => (
          <pre className="rounded-lg bg-black/30 p-3 overflow-x-auto my-2" {...props} />
        ),
        // Tables
        table: ({ node, ...props }) => (
          <div className="overflow-x-auto my-3">
            <table className="min-w-full border border-border/60 rounded-lg" {...props} />
          </div>
        ),
        thead: ({ node, ...props }) => (
          <thead className="bg-primary/10 border-b border-border/60" {...props} />
        ),
        tbody: ({ node, ...props }) => (
          <tbody className="divide-y divide-border/30" {...props} />
        ),
        tr: ({ node, ...props }) => (
          <tr className="hover:bg-accent/50 transition-colors" {...props} />
        ),
        th: ({ node, ...props }) => (
          <th className="px-3 py-2 text-left text-[11px] font-semibold text-primary" {...props} />
        ),
        td: ({ node, ...props }) => (
          <td className="px-3 py-2 text-[12px] text-foreground" {...props} />
        ),
        // Links
        a: ({ node, ...props }) => (
          <a
            className="text-primary underline underline-offset-2 hover:text-primary/80 transition-colors"
            target="_blank"
            rel="noopener noreferrer"
            {...props}
          />
        ),
        // Bold and Italic
        strong: ({ node, ...props }) => (
          <strong className="font-bold text-foreground" {...props} />
        ),
        em: ({ node, ...props }) => (
          <em className="italic" {...props} />
        ),
        // Blockquotes
        blockquote: ({ node, ...props }) => (
          <blockquote
            className="border-l-4 border-primary/40 pl-4 py-2 my-2 italic text-muted-foreground"
            {...props}
          />
        ),
        // Horizontal Rule
        hr: ({ node, ...props }) => (
          <hr className="my-4 border-border/60" {...props} />
        ),
      }}
    >
      {content}
    </ReactMarkdown>
  );
}

// ── Smart Message Renderer ────────────────────────────────────────────────────
// Detects content type and renders appropriately:
// - Legacy structured format (Found N result(s): [1] key: value) → custom card renderer
// - Markdown content → full markdown rendering
// - Plain text → markdown rendering with auto-formatting
function StructuredMessageRenderer({ content }: { content: string }) {
  // Check for legacy structured format: "Found N result(s):\n\n[1]\n  key: value..."
  const legacyStructuredMatch = content.match(/^(Found \d+ result\(s\):)([\s\S]*)$/);

  if (legacyStructuredMatch) {
    const header = legacyStructuredMatch[1];
    const body   = legacyStructuredMatch[2].trim();

    // Split body into record blocks delimited by "[N]" markers
    const blocks = body.split(/\n(?=\[\d+\])/).map(b => b.trim()).filter(Boolean);

    // Check for a trailing "... and N more" line
    const trailingMore = body.match(/\.{3} and \d+ more result\(s\)\..*/);

    return (
      <div className="space-y-2">
        {/* Header */}
        <p className="font-semibold text-primary text-[13px]">{header}</p>

        {/* Record cards */}
        {blocks.map((block, bi) => {
          // Separate the "[N]" label from its key:value lines
          const lines = block.split("\n");
          const label = lines[0]; // e.g. "[1]"
          const kvLines = lines.slice(1).filter(l => l.trim());

          // Extra info / "... and N more" lines don't have ":" separators — keep as prose
          if (!kvLines.length) {
            return (
              <p key={bi} className="text-muted-foreground text-[12px] italic">
                {label}
              </p>
            );
          }

          const pairs: { k: string; v: string }[] = kvLines.map(line => {
            const colonIdx = line.indexOf(":");
            if (colonIdx === -1) return { k: "", v: line.trim() };
            return {
              k: line.slice(0, colonIdx).replace(/^\s+/, "").replace(/_/g, " "),
              v: line.slice(colonIdx + 1).trim(),
            };
          });

          return (
            <div key={bi}
                 className="rounded-lg border border-border/60 bg-background/60 overflow-hidden">
              {/* Record number header */}
              <div className="px-3 py-1 bg-primary/10 border-b border-border/40">
                <span className="text-[10px] font-bold text-primary/70 uppercase tracking-wider">
                  Record {label.replace(/[\[\]]/g, "")}
                </span>
              </div>
              {/* Key/value grid */}
              <div className="divide-y divide-border/30">
                {pairs.map(({ k, v }, pi) => (
                  <div key={pi} className="grid grid-cols-[auto_1fr] gap-x-3 px-3 py-1.5">
                    <span className="text-[11px] font-medium text-muted-foreground capitalize min-w-[80px]">
                      {k || "—"}
                    </span>
                    <span className="text-[12px] text-foreground font-medium break-all">
                      {v}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          );
        })}

        {/* Trailing "... and N more" notice */}
        {trailingMore && !blocks.some(b => b.includes("more result")) && (
          <p className="text-muted-foreground text-[11px] italic">{trailingMore[0]}</p>
        )}
      </div>
    );
  }

  // ── Default: Full markdown rendering ──────────────────────────────────────
  return (
    <div className="markdown-content">
      <MarkdownRenderer content={content} />
    </div>
  );
}


export function ChatInterface() {
  const [open, setOpen]       = useState(false);
  const [size, setSize]       = useState<ChatSize>("compact");
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput]     = useState("");
  const [loading, setLoading] = useState(false);
  const [sessionId, setSessionId] = useState<string | null>(null);

  // Wizard state: set when backend returns wizard_fields
  const [wizard, setWizard] = useState<WizardState | null>(null);

  const messagesEndRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  // Listen for "open-chat-with-query" events fired from department pages
  useEffect(() => {
    const handler = (e: Event) => {
      const query = (e as CustomEvent<string>).detail;
      if (query) {
        setOpen(true);
        setInput(query);
      }
    };
    window.addEventListener("open-chat-with-query", handler);
    return () => window.removeEventListener("open-chat-with-query", handler);
  }, []);

  // ── Helpers ────────────────────────────────────────────────────────────────

  const addAssistantMessage = (
    content: string,
    meta?: Message["meta"],
    isConversation?: boolean
  ) => {
    setMessages((prev) => [
      ...prev,
      {
        id: (Date.now() + 1).toString(),
        role: "assistant",
        content,
        timestamp: new Date().toISOString(),
        meta,
        isConversation,
      },
    ]);
  };

  const buildConversationHistory = () => {
    const history: Array<{
      user_message: string;
      assistant_message: string;
      routed_to?: string;
      timestamp: string;
    }> = [];

    for (let i = 0; i < messages.length - 1; i += 2) {
      if (messages[i].role === "user" && messages[i + 1]?.role === "assistant") {
        history.push({
          user_message: messages[i].content,
          assistant_message: messages[i + 1].content,
          routed_to:
            messages[i + 1].meta?.routed_to ||
            messages[i + 1].meta?.path ||
            "unknown",
          timestamp: messages[i + 1].timestamp,
        });
      }
    }
    return history.slice(-5);
  };

  // ── Send message ───────────────────────────────────────────────────────────

  const sendMessage = async (overrideText?: string) => {
    const text = (overrideText ?? input).trim();
    if (!text || loading) return;

    const userMsg: Message = {
      id: Date.now().toString(),
      role: "user",
      content: text,
      timestamp: new Date().toISOString(),
    };
    setMessages((prev) => [...prev, userMsg]);
    if (!overrideText) setInput("");
    setLoading(true);

    try {
      const conversationHistory = buildConversationHistory();
      const res = await orchestratorService.process({
        query: text,
        session_id: sessionId ?? undefined,
        conversation_history: conversationHistory,
      });

      // Handle wizard detection — first turn of a wizard flow
      if (
        res.status === "conversation" &&
        res.session_id &&
        (res as any).wizard_fields &&
        !sessionId  // only intercept the FIRST turn (no active session yet)
      ) {
        setSessionId(res.session_id);
        setWizard({
          department: (res as any).department || "",
          sessionId: res.session_id,
          wizardDef: (res as any).wizard_fields,
          firstMessage: res.message || "",
        });
        // Also show the initial wizard message in chat
        addAssistantMessage(
          res.message || "Wizard started.",
          undefined,
          true
        );
        setLoading(false);
        return;
      }

      // Regular conversation flow
      if (res.status === "conversation" && res.session_id) {
        setSessionId(res.session_id);
      } else if (res.status === "success" || res.status === "error") {
        setSessionId(null);
      }

      let content: string;

      if (res.status === "access_denied") {
        content = `🚫 Access Denied\n\n${res.error || "You don't have permission to access this resource."}\n\n${
          res.help || "Contact your department head if you need access."
        }`;
      } else {
        // Extract content with better fallback handling
        const resAny = res as any; // Type assertion for dynamic response structure
        content =
          resAny.message ||
          resAny.response ||
          (resAny.agent_result?.message
            ? String(resAny.agent_result.message)
            : null) ||
          (resAny.agent_result?.result?.message
            ? String(resAny.agent_result.result.message)
            : null) ||
          resAny.plan?.plan_summary ||
          JSON.stringify(resAny.agent_result || resAny, null, 2);
        
        // Debug logging
        console.log("[Chat] Response structure:", {
          hasMessage: !!resAny.message,
          hasResponse: !!resAny.response,
          hasAgentResultMessage: !!resAny.agent_result?.message,
          hasAgentResultResultMessage: !!resAny.agent_result?.result?.message,
          contentPreview: content.substring(0, 100),
        });
      }

      addAssistantMessage(
        content,
        {
          model: res.model_used,
          tier: res.tier,
          latency: res.latency_ms,
          complexity: res.complexity_score,
          path: res.path,
          routed_to:
            (res as any).usage?.routed_to || res.path,
        },
        res.status === "conversation"
      );
    } catch (error: any) {
      const errorMsg =
        error?.response?.data?.detail ||
        error?.message ||
        "Unknown error";
      console.error("Chat error:", error);
      addAssistantMessage(
        `Sorry, I couldn't process your request: ${errorMsg}\n\nMake sure the backend is running on http://localhost:8000`
      );
    } finally {
      setLoading(false);
    }
  };

  // ── Wizard callbacks ───────────────────────────────────────────────────────

  // User chose "Chat" — dismiss modal, continue in chat (session already set)
  const handleWizardChooseChat = () => {
    setWizard(null);
    // The initial wizard message is already shown, chat continues normally
  };

  // Form submitted successfully
  const handleWizardFormSubmit = (resultMessage: string) => {
    setWizard(null);
    setSessionId(null);
    addAssistantMessage(resultMessage);
  };

  // Modal dismissed without action
  const handleWizardClose = () => {
    setWizard(null);
    setSessionId(null);
  };

  // ── Size cycling ───────────────────────────────────────────────────────────

  const cycleSize = () =>
    setSize((prev) =>
      prev === "compact" ? "large" : prev === "large" ? "fullscreen" : "compact"
    );

  const sizeIcon = () => {
    if (size === "compact") return <Maximize2 className="h-3.5 w-3.5" />;
    if (size === "large")   return <Square    className="h-3.5 w-3.5" />;
    return <Minimize2 className="h-3.5 w-3.5" />;
  };

  const sizeLabel = () =>
    size === "compact" ? "Expand" : size === "large" ? "Fullscreen" : "Compact";

  // ── Render ─────────────────────────────────────────────────────────────────

  if (!open) {
    return (
      <Button
        onClick={() => setOpen(true)}
        className="fixed bottom-6 right-6 h-14 w-14 rounded-full shadow-2xl z-50"
        size="icon"
      >
        <MessageSquare className="h-6 w-6" />
      </Button>
    );
  }

  return (
    <>
      {/* Wizard form modal — rendered above the chat */}
      {wizard && (
        <WizardFormModal
          department={wizard.department}
          wizardDef={wizard.wizardDef}
          sessionId={wizard.sessionId}
          firstMessage={wizard.firstMessage}
          onChooseChat={handleWizardChooseChat}
          onFormSubmit={handleWizardFormSubmit}
          onClose={handleWizardClose}
        />
      )}

      <Card
        className={cn(
          "flex flex-col z-50 shadow-2xl border-border/80 animate-fade-in-up transition-all duration-300 ease-in-out",
          sizeConfig[size]
        )}
      >
        {/* Header */}
        <div className="flex items-center justify-between px-4 py-3 border-b border-border shrink-0">
          <div className="flex items-center gap-2">
            <div className="h-8 w-8 rounded-lg bg-primary/10 flex items-center justify-center">
              <Bot className="h-4 w-4 text-primary" />
            </div>
            <div>
              <p className="text-sm font-semibold">Clinical AI Assistant</p>
              <p className="text-[10px] text-muted-foreground">
                {sessionId
                  ? "🟢 Active conversation session"
                  : "AI-powered routing active"}
              </p>
            </div>
          </div>
          <div className="flex items-center gap-1">
            <Button
              variant="ghost"
              size="icon"
              className="h-7 w-7"
              onClick={cycleSize}
              title={sizeLabel()}
            >
              {sizeIcon()}
            </Button>
            <Button
              variant="ghost"
              size="icon"
              className="h-7 w-7"
              onClick={() => {
                setOpen(false);
                setSize("compact");
              }}
            >
              <X className="h-4 w-4" />
            </Button>
          </div>
        </div>

        {/* Messages */}
        <div className="flex-1 p-4 overflow-y-auto scroll-smooth min-h-0">
          {messages.length === 0 && (
            <div className="flex flex-col items-center justify-center h-full text-center gap-3">
              <Sparkles
                className={cn(
                  "text-primary/40",
                  size === "fullscreen" ? "h-16 w-16" : "h-10 w-10"
                )}
              />
              <p
                className={cn(
                  "text-muted-foreground",
                  size === "fullscreen" ? "text-base" : "text-sm"
                )}
              >
                Ask me anything about clinical operations
              </p>
              <div className="flex flex-wrap gap-1.5 justify-center max-w-md">
                {[
                  "Who is the physician for ER-00001?",
                  "ICU bed status",
                  "Add new doctor",
                  "Create prescription",
                  "Admit patient",
                ].map((s) => (
                  <button
                    key={s}
                    onClick={() => setInput(s)}
                    className={cn(
                      "rounded-full border border-border hover:bg-accent transition-colors",
                      size === "fullscreen"
                        ? "text-sm px-4 py-2"
                        : "text-[11px] px-2.5 py-1"
                    )}
                  >
                    {s}
                  </button>
                ))}
              </div>
            </div>
          )}

          <div
            className={cn(
              "space-y-4",
              size === "fullscreen" && "max-w-3xl mx-auto"
            )}
          >
            {messages.map((msg) => (
              <div
                key={msg.id}
                className={cn(
                  "flex gap-2",
                  msg.role === "user" ? "justify-end" : "justify-start"
                )}
              >
                {msg.role === "assistant" && (
                  <div
                    className={cn(
                      "rounded-lg flex items-center justify-center shrink-0 mt-0.5",
                      msg.isConversation ? "bg-chart-3/10" : "bg-primary/10",
                      size === "fullscreen" ? "h-9 w-9" : "h-7 w-7"
                    )}
                  >
                    {msg.isConversation ? (
                      <MessageCircle
                        className={cn(
                          size === "fullscreen" ? "h-4 w-4" : "h-3.5 w-3.5",
                          "text-chart-3"
                        )}
                      />
                    ) : (
                      <Bot
                        className={cn(
                          size === "fullscreen" ? "h-4 w-4" : "h-3.5 w-3.5",
                          "text-primary"
                        )}
                      />
                    )}
                  </div>
                )}

                <div
                  className={cn(
                    "rounded-xl px-3.5 py-2.5",
                    msg.role === "user"
                      ? "bg-primary text-primary-foreground"
                      : "bg-muted",
                    size === "fullscreen" ? "max-w-[70%]" : "max-w-[85%]"
                  )}
                >
                  {/* Smart message renderer — handles structured DB results, bold, code, links */}
                  <div className={cn("text-sm leading-relaxed break-words", size === "fullscreen" ? "text-[13px]" : "text-[13px]")}>
                    <StructuredMessageRenderer content={msg.content} />
                  </div>

                  {msg.meta && (
                    <div className="flex flex-wrap gap-1.5 mt-2">
                      {msg.meta.model && (
                        <Badge variant="outline" className="text-[9px] h-4 bg-background/50">
                          {msg.meta.model.split("/").pop()}
                        </Badge>
                      )}
                      {msg.meta.tier && (
                        <Badge variant="outline" className="text-[9px] h-4 bg-background/50">
                          {msg.meta.tier}
                        </Badge>
                      )}
                      {msg.meta.latency && (
                        <Badge variant="outline" className="text-[9px] h-4 bg-background/50 gap-0.5">
                          <Clock className="h-2.5 w-2.5" />
                          {Math.round(msg.meta.latency)}ms
                        </Badge>
                      )}
                      {msg.meta.path === "gemini_flash" && (
                        <Badge variant="outline" className="text-[9px] h-4 bg-emerald-500/10 text-emerald-600 border-emerald-500/30">
                          ⚡ Flash
                        </Badge>
                      )}
                      {msg.meta.path === "deepseek_r1" && (
                        <Badge variant="outline" className="text-[9px] h-4 bg-blue-500/10 text-blue-600 border-blue-500/30">
                          🧠 R1
                        </Badge>
                      )}
                      {msg.meta.path === "mcp" && (
                        <Badge variant="outline" className="text-[9px] h-4 bg-violet-500/10 text-violet-600 border-violet-500/30">
                          🔗 MCP
                        </Badge>
                      )}
                      {msg.meta.path === "sql_fallback" && (
                        <Badge variant="outline" className="text-[9px] h-4 bg-amber-500/10 text-amber-600 border-amber-500/30">
                          SQL
                        </Badge>
                      )}
                      {msg.meta.path === "early_route" && (
                        <Badge variant="outline" className="text-[9px] h-4 bg-background/50">
                          direct
                        </Badge>
                      )}
                      {msg.isConversation && (
                        <Badge variant="outline" className="text-[9px] h-4 bg-chart-3/10 text-chart-3 border-chart-3/30">
                          conversation
                        </Badge>
                      )}
                    </div>
                  )}
                </div>

                {msg.role === "user" && (
                  <div
                    className={cn(
                      "rounded-lg bg-chart-2/10 flex items-center justify-center shrink-0 mt-0.5",
                      size === "fullscreen" ? "h-9 w-9" : "h-7 w-7"
                    )}
                  >
                    <User
                      className={cn(
                        size === "fullscreen" ? "h-4 w-4" : "h-3.5 w-3.5",
                        "text-chart-2"
                      )}
                    />
                  </div>
                )}
              </div>
            ))}

            {loading && (
              <div
                className={cn(
                  "flex gap-2",
                  size === "fullscreen" && "max-w-3xl mx-auto"
                )}
              >
                <div
                  className={cn(
                    "rounded-lg bg-primary/10 flex items-center justify-center",
                    size === "fullscreen" ? "h-9 w-9" : "h-7 w-7"
                  )}
                >
                  <Bot
                    className={cn(
                      size === "fullscreen" ? "h-4 w-4" : "h-3.5 w-3.5",
                      "text-primary"
                    )}
                  />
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
        <div
          className={cn(
            "p-3 border-t border-border shrink-0 flex flex-col gap-2",
            size === "fullscreen" && "px-6"
          )}
        >
          {/* Quick patient autocomplete for chat mode */}
          <div className={cn("transition-all duration-300", size === "fullscreen" && "max-w-3xl mx-auto w-full")}>
             <PatientSearch
                value=""
                onSelect={(id) => setInput((prev) => (prev + (prev ? " " : "") + id).trim())}
                placeholder="Lookup patient ID..."
                className="w-full text-xs shadow-none border-dashed border-border"
              />
          </div>

          <div
            className={cn(
              "flex items-end gap-2",
              size === "fullscreen" && "max-w-3xl mx-auto w-full"
            )}
          >
            <Textarea
              placeholder={
                sessionId
                  ? "Reply to continue the conversation..."
                  : "Ask a clinical question..."
              }
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  sendMessage();
                }
              }}
              className={cn(
                "resize-none",
                size === "fullscreen"
                  ? "min-h-[50px] max-h-[150px] text-base"
                  : "min-h-[40px] max-h-[100px] text-sm"
              )}
              rows={1}
            />
            <Button
              size="icon"
              className={cn(
                size === "fullscreen" ? "h-12 w-12" : "h-10 w-10",
                "shrink-0"
              )}
              onClick={() => sendMessage()}
              disabled={loading || !input.trim()}
            >
              {loading ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <Send className="h-4 w-4" />
              )}
            </Button>
          </div>
          <p
            className={cn(
              "text-muted-foreground mt-1.5 text-center",
              size === "fullscreen" ? "text-xs" : "text-[10px]"
            )}
          >
            {sessionId ? (
              <span className="text-chart-3 font-medium">
                Active session — answer each question
              </span>
            ) : (
              <>AI routes your query to the right department automatically</>
            )}
          </p>
        </div>
      </Card>
    </>
  );
}
