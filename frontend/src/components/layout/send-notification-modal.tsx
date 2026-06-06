"use client";

import { useState, useEffect } from "react";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { ScrollArea } from "@/components/ui/scroll-area";
import {
  Dialog, DialogContent, DialogHeader,
  DialogTitle, DialogDescription
} from "@/components/ui/dialog";
import {
  Select, SelectContent, SelectItem,
  SelectTrigger, SelectValue
} from "@/components/ui/select";
import { useNotificationStore, playEmailBeep } from "@/store/notification-store";
import { notificationService, StaffMember } from "@/services/notification.service";
import { useAuthStore } from "@/store/auth-store";
import { cn } from "@/lib/utils";
import {
  Send, Loader2, Users, User, Mail, Bell,
  AlertTriangle, ChevronDown, CheckCircle2,
} from "lucide-react";

interface Props {
  open: boolean;
  onClose: () => void;
}

const SEVERITY_OPTIONS = [
  { value: "low",      label: "Low",      color: "text-blue-400" },
  { value: "medium",   label: "Medium",   color: "text-yellow-400" },
  { value: "high",     label: "High",     color: "text-orange-400" },
  { value: "critical", label: "Critical", color: "text-red-400" },
];

const DEPT_OPTIONS = [
  "icu", "er", "general", "surgery", "radiology", "lab", "pharmacy",
  "admin", "finance", "billing", "hr",
];

export function SendNotificationModal({ open, onClose }: Props) {
  const user          = useAuthStore((s) => s.user);
  const pushNotification = useNotificationStore((s) => s.pushNotification);
  const preferences   = useNotificationStore((s) => s.preferences);

  const [staffList, setStaffList]         = useState<StaffMember[]>([]);
  const [loadingStaff, setLoadingStaff]   = useState(false);
  const [filterDept, setFilterDept]       = useState<string>("");
  const [searchQuery, setSearchQuery]     = useState("");
  const [recipientMode, setRecipientMode] = useState<"individual" | "department">("individual");
  const [selectedStaff, setSelectedStaff] = useState<StaffMember | null>(null);
  const [recipientDept, setRecipientDept] = useState<string>("");
  const [title, setTitle]                 = useState("");
  const [message, setMessage]             = useState("");
  const [severity, setSeverity]           = useState<string>("medium");
  const [sendEmail, setSendEmail]         = useState(false);
  const [loading, setLoading]             = useState(false);
  const [result, setResult]               = useState<{ success: boolean; msg: string } | null>(null);

  // Load staff list when modal opens
  useEffect(() => {
    if (!open) return;
    setResult(null);
    setSelectedStaff(null);
    setTitle("");
    setMessage("");
    setSendEmail(false);
    loadStaff();
  }, [open]);

  // Reload when dept filter changes
  useEffect(() => {
    if (open) loadStaff(filterDept || undefined);
  }, [filterDept]);

  async function loadStaff(dept?: string) {
    setLoadingStaff(true);
    try {
      const list = await notificationService.getStaffList(dept || undefined);
      // Exclude self
      setStaffList(list.filter((s) => s.id !== user?.id));
    } catch {
      setStaffList([]);
    } finally {
      setLoadingStaff(false);
    }
  }

  const filteredStaff = staffList.filter((s) =>
    s.full_name.toLowerCase().includes(searchQuery.toLowerCase()) ||
    s.role.toLowerCase().includes(searchQuery.toLowerCase()) ||
    s.department.toLowerCase().includes(searchQuery.toLowerCase())
  );

  async function handleSend() {
    if (!title.trim() || !message.trim()) return;
    if (recipientMode === "individual" && !selectedStaff) return;
    if (recipientMode === "department" && !recipientDept) return;

    setLoading(true);
    try {
      const payload =
        recipientMode === "individual"
          ? {
              recipient_id: selectedStaff!.id,
              title: title.trim(),
              message: message.trim(),
              severity: severity as any,
              send_email: sendEmail,
            }
          : {
              recipient_department: recipientDept,
              title: title.trim(),
              message: message.trim(),
              severity: severity as any,
              send_email: sendEmail,
            };

      const res = await notificationService.sendNotification(payload);

      // Push in-app notification to our own store (so sender sees it too as a "sent" record)
      pushNotification({
        severity: severity as any,
        category: "custom_message",
        title: `Sent: ${title.trim()}`,
        description: message.trim().slice(0, 80),
        department: recipientMode === "department" ? recipientDept : selectedStaff?.department,
        sender_name: user?.full_name,
        sender_role: user?.role,
        email_sent: res.emails_sent_to.length > 0,
      });

      // Beep if email was sent and sound is enabled
      if (res.emails_sent_to.length > 0 && preferences.sound_on_email) {
        playEmailBeep();
      }

      setResult({ success: true, msg: res.message });
      setTimeout(onClose, 2000);
    } catch (err: any) {
      setResult({ success: false, msg: err.message || "Failed to send notification." });
    } finally {
      setLoading(false);
    }
  }

  const canSend =
    title.trim().length > 0 &&
    message.trim().length > 0 &&
    (recipientMode === "individual" ? !!selectedStaff : !!recipientDept);

  return (
    <Dialog open={open} onOpenChange={(v) => !v && onClose()}>
      <DialogContent className="max-w-lg gap-0 p-0 overflow-hidden">
        <DialogHeader className="px-5 pt-5 pb-3 border-b border-border">
          <DialogTitle className="flex items-center gap-2">
            <Send className="h-4 w-4 text-primary" />
            Send Notification
          </DialogTitle>
          <DialogDescription className="text-xs">
            Send an in-app or email notification to any staff member or department.
          </DialogDescription>
        </DialogHeader>

        <div className="px-5 py-4 space-y-4 max-h-[70vh] overflow-y-auto">

          {/* Result banner */}
          {result && (
            <div className={cn(
              "flex items-start gap-2 rounded-lg p-3 text-sm",
              result.success
                ? "bg-emerald-500/10 border border-emerald-500/30 text-emerald-400"
                : "bg-red-500/10 border border-red-500/30 text-red-400"
            )}>
              {result.success
                ? <CheckCircle2 className="h-4 w-4 shrink-0 mt-0.5" />
                : <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />}
              {result.msg}
            </div>
          )}

          {/* Recipient mode toggle */}
          <div>
            <p className="text-xs font-semibold text-muted-foreground mb-2 uppercase tracking-wide">
              Send To
            </p>
            <div className="flex rounded-lg border border-border overflow-hidden">
              {(["individual", "department"] as const).map((m) => (
                <button
                  key={m}
                  onClick={() => setRecipientMode(m)}
                  className={cn(
                    "flex-1 flex items-center justify-center gap-1.5 py-2 text-xs font-medium transition-colors",
                    recipientMode === m
                      ? "bg-primary text-primary-foreground"
                      : "bg-background text-muted-foreground hover:bg-accent"
                  )}
                >
                  {m === "individual" ? <User className="h-3 w-3" /> : <Users className="h-3 w-3" />}
                  {m === "individual" ? "Individual" : "Department"}
                </button>
              ))}
            </div>
          </div>

          {/* Individual selection */}
          {recipientMode === "individual" && (
            <div>
              <div className="flex gap-2 mb-2">
                <Input
                  placeholder="Search staff..."
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  className="h-8 text-xs"
                />
                <Select value={filterDept} onValueChange={(v) => setFilterDept(v ?? "")}>
                  <SelectTrigger className="h-8 w-36 text-xs">
                    <SelectValue placeholder="All depts" />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="">All Departments</SelectItem>
                    {DEPT_OPTIONS.map((d) => (
                      <SelectItem key={d} value={d}>
                        {d.toUpperCase()}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>

              <ScrollArea className="h-32 rounded-lg border border-border">
                {loadingStaff ? (
                  <div className="flex items-center justify-center h-full text-xs text-muted-foreground gap-2 py-4">
                    <Loader2 className="h-3 w-3 animate-spin" /> Loading staff...
                  </div>
                ) : filteredStaff.length === 0 ? (
                  <p className="text-center text-xs text-muted-foreground py-4">No staff found</p>
                ) : (
                  filteredStaff.map((s) => (
                    <button
                      key={s.id}
                      onClick={() => setSelectedStaff(s)}
                      className={cn(
                        "w-full text-left px-3 py-2 text-xs flex items-center justify-between transition-colors hover:bg-accent",
                        selectedStaff?.id === s.id && "bg-primary/10 text-primary"
                      )}
                    >
                      <div>
                        <p className="font-medium">{s.full_name}</p>
                        <p className="text-muted-foreground text-[10px]">
                          {s.role.replace(/_/g, " ").toUpperCase()} • {s.department.toUpperCase()}
                        </p>
                      </div>
                      {selectedStaff?.id === s.id && (
                        <CheckCircle2 className="h-3.5 w-3.5 text-primary shrink-0" />
                      )}
                    </button>
                  ))
                )}
              </ScrollArea>

              {selectedStaff && (
                <div className="mt-1.5 flex items-center gap-2">
                  <Badge variant="secondary" className="text-[10px] gap-1">
                    <User className="h-2.5 w-2.5" />
                    {selectedStaff.full_name}
                    <button className="ml-1 hover:text-destructive" onClick={() => setSelectedStaff(null)}>×</button>
                  </Badge>
                </div>
              )}
            </div>
          )}

          {/* Department selection */}
          {recipientMode === "department" && (
            <div>
              <p className="text-xs font-semibold text-muted-foreground mb-1.5 uppercase tracking-wide">
                Target Department
              </p>
              <Select value={recipientDept} onValueChange={(v) => setRecipientDept(v ?? "")}>
                <SelectTrigger className="text-xs h-9">
                  <SelectValue placeholder="Select department..." />
                </SelectTrigger>
                <SelectContent>
                  {DEPT_OPTIONS.map((d) => (
                    <SelectItem key={d} value={d}>
                      {d.toUpperCase()}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
          )}

          {/* Title */}
          <div>
            <p className="text-xs font-semibold text-muted-foreground mb-1.5 uppercase tracking-wide">
              Title
            </p>
            <Input
              placeholder="e.g. Patient transfer required"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              maxLength={120}
              className="text-sm h-9"
            />
          </div>

          {/* Message */}
          <div>
            <p className="text-xs font-semibold text-muted-foreground mb-1.5 uppercase tracking-wide">
              Message
            </p>
            <Textarea
              placeholder="Write your notification message..."
              value={message}
              onChange={(e) => setMessage(e.target.value)}
              maxLength={2000}
              className="text-sm min-h-[80px] resize-none"
              rows={3}
            />
          </div>

          {/* Severity + Email */}
          <div className="flex gap-3">
            <div className="flex-1">
              <p className="text-xs font-semibold text-muted-foreground mb-1.5 uppercase tracking-wide">
                Priority
              </p>
              <Select value={severity} onValueChange={(v) => setSeverity(v ?? "medium")}>
                <SelectTrigger className="text-xs h-9">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {SEVERITY_OPTIONS.map((s) => (
                    <SelectItem key={s.value} value={s.value}>
                      <span className={cn("font-medium", s.color)}>{s.label}</span>
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            <div className="flex-1">
              <p className="text-xs font-semibold text-muted-foreground mb-1.5 uppercase tracking-wide">
                Email Alert
              </p>
              <button
                onClick={() => setSendEmail((v) => !v)}
                className={cn(
                  "w-full flex items-center justify-between h-9 px-3 rounded-md border text-xs font-medium transition-all",
                  sendEmail
                    ? "border-primary/50 bg-primary/10 text-primary"
                    : "border-border bg-background text-muted-foreground hover:bg-accent"
                )}
              >
                <span className="flex items-center gap-1.5">
                  {sendEmail ? <Mail className="h-3.5 w-3.5" /> : <Bell className="h-3.5 w-3.5" />}
                  {sendEmail ? "Email On" : "In-App Only"}
                </span>
                <div className={cn(
                  "h-4 w-7 rounded-full transition-all relative",
                  sendEmail ? "bg-primary" : "bg-muted"
                )}>
                  <div className={cn(
                    "absolute top-0.5 h-3 w-3 rounded-full bg-white shadow transition-all",
                    sendEmail ? "translate-x-3.5" : "translate-x-0.5"
                  )} />
                </div>
              </button>
            </div>
          </div>

          {sendEmail && (
            <p className="text-[10px] text-muted-foreground flex items-center gap-1">
              <Mail className="h-3 w-3" />
              Email will be sent to the recipient's personal email address on file.
              A notification sound will play when sent.
            </p>
          )}
        </div>

        {/* Footer */}
        <div className="flex items-center gap-2 px-5 py-3 border-t border-border bg-muted/30">
          <Button
            variant="outline"
            size="sm"
            className="flex-1 h-9"
            onClick={onClose}
            disabled={loading}
          >
            Cancel
          </Button>
          <Button
            size="sm"
            className="flex-1 h-9 gap-1.5"
            disabled={!canSend || loading}
            onClick={handleSend}
          >
            {loading ? (
              <><Loader2 className="h-3.5 w-3.5 animate-spin" /> Sending...</>
            ) : (
              <><Send className="h-3.5 w-3.5" /> Send Notification</>
            )}
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}
