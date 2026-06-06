"use client";

import { useState, useEffect, useRef, useCallback } from "react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Separator } from "@/components/ui/separator";
import {
  useNotificationStore,
  InAppNotification,
} from "@/store/notification-store";
import { useAuthStore } from "@/store/auth-store";
import { cn } from "@/lib/utils";
import {
  Bell, BellRing, X, CheckCheck, Send,
  Info, Zap,
  Stethoscope, DollarSign, MessageSquare, ShieldAlert, RefreshCw,
} from "lucide-react";
import { SendNotificationModal } from "./send-notification-modal";

// ── Helpers ───────────────────────────────────────────────────────────────────

function severityColor(severity: string) {
  switch (severity) {
    case "critical": return "border-l-red-500 bg-red-500/5";
    case "high":     return "border-l-orange-500 bg-orange-500/5";
    case "medium":   return "border-l-yellow-500 bg-yellow-500/5";
    case "low":      return "border-l-blue-500 bg-blue-500/5";
    default:         return "border-l-border";
  }
}

function severityDot(severity: string) {
  switch (severity) {
    case "critical": return "bg-red-500";
    case "high":     return "bg-orange-500";
    case "medium":   return "bg-yellow-500";
    case "low":      return "bg-blue-500";
    default:         return "bg-muted-foreground";
  }
}

function categoryIcon(category: string) {
  switch (category) {
    case "admission":      return <Stethoscope className="h-3.5 w-3.5 text-teal-400" />;
    case "billing":        return <DollarSign className="h-3.5 w-3.5 text-green-400" />;
    case "emergency":      return <ShieldAlert className="h-3.5 w-3.5 text-red-400" />;
    case "custom_message": return <MessageSquare className="h-3.5 w-3.5 text-violet-400" />;
    case "pharmacy":       return <Zap className="h-3.5 w-3.5 text-blue-400" />;
    default:               return <Info className="h-3.5 w-3.5 text-muted-foreground" />;
  }
}

function timeAgo(iso: string): string {
  const diff = Date.now() - new Date(iso).getTime();
  const mins = Math.floor(diff / 60000);
  if (mins < 1)  return "just now";
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24)  return `${hrs}h ago`;
  return `${Math.floor(hrs / 24)}d ago`;
}

// ── Notification Item ─────────────────────────────────────────────────────────

function NotificationItem({
  n,
  onAck,
}: {
  n: InAppNotification;
  onAck: (id: string) => void;
}) {
  return (
    <div
      className={cn(
        "flex gap-3 px-3 py-2.5 border-l-[3px] transition-all cursor-pointer group",
        severityColor(n.severity),
        n.acknowledged && "opacity-50"
      )}
      onClick={() => !n.acknowledged && onAck(n.id)}
    >
      {/* Severity dot + category icon */}
      <div className="flex flex-col items-center gap-1 pt-0.5 shrink-0">
        <span className={cn("h-2 w-2 rounded-full shrink-0", severityDot(n.severity))} />
        {categoryIcon(n.category)}
      </div>

      {/* Content */}
      <div className="flex-1 min-w-0">
        <p className={cn("text-[12px] font-semibold leading-tight truncate",
          !n.acknowledged ? "text-foreground" : "text-muted-foreground"
        )}>
          {n.title}
        </p>
        <p className="text-[11px] text-muted-foreground mt-0.5 line-clamp-2 leading-snug">
          {n.description}
        </p>
        <div className="flex items-center gap-2 mt-1">
          {n.email_sent && (
            <Badge variant="outline" className="text-[9px] h-4 gap-1 px-1.5 border-violet-500/30 text-violet-400">
              ✉️ emailed
            </Badge>
          )}
          {n.server_id && (
            <Badge variant="outline" className="text-[9px] h-4 gap-1 px-1.5 border-emerald-500/30 text-emerald-400">
              ● live
            </Badge>
          )}
          {n.department && (
            <span className="text-[10px] text-muted-foreground/60 uppercase tracking-wide">
              {n.department}
            </span>
          )}
          <span className="text-[10px] text-muted-foreground/50 ml-auto">
            {timeAgo(n.timestamp)}
          </span>
        </div>
      </div>

      {/* Ack icon */}
      {!n.acknowledged && (
        <div className="opacity-0 group-hover:opacity-100 transition-opacity pt-0.5">
          <X className="h-3 w-3 text-muted-foreground" />
        </div>
      )}
    </div>
  );
}

// ── Main panel ────────────────────────────────────────────────────────────────

export function NotificationPanel() {
  const [open, setOpen]         = useState(false);
  const [sendOpen, setSendOpen] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const panelRef = useRef<HTMLDivElement>(null);

  const user = useAuthStore((s) => s.user);

  const {
    notifications, unreadCount,
    fetchFromServer, subscribeRealtime, unsubscribeRealtime,
    acknowledgeOnServer, acknowledgeAllOnServer, clearNotifications,
  } = useNotificationStore();

  // ── On mount: fetch from server + start Realtime subscription ──────────────
  useEffect(() => {
    if (!user?.id) return;

    // Initial fetch
    fetchFromServer(user.id);

    // Start Realtime subscription
    subscribeRealtime(user.id);

    // Poll every 30s as a fallback (in case Realtime misses something)
    const poll = setInterval(() => {
      fetchFromServer(user.id);
    }, 30000);

    return () => {
      clearInterval(poll);
      unsubscribeRealtime();
    };
  }, [user?.id]);

  // ── Fetch fresh data every time the panel opens ───────────────────────────
  useEffect(() => {
    if (open && user?.id) {
      fetchFromServer(user.id);
    }
  }, [open]);

  // ── Close on outside click ────────────────────────────────────────────────
  useEffect(() => {
    if (!open) return;
    const handler = (e: MouseEvent) => {
      if (panelRef.current && !panelRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener("mousedown", handler);
    return () => document.removeEventListener("mousedown", handler);
  }, [open]);

  const handleRefresh = useCallback(async () => {
    if (!user?.id) return;
    setRefreshing(true);
    await fetchFromServer(user.id);
    setRefreshing(false);
  }, [user?.id]);

  const hasUnread = unreadCount > 0;

  return (
    <div className="relative" ref={panelRef}>
      {/* Bell button */}
      <Button
        id="notification-bell"
        variant="ghost"
        size="icon"
        className={cn(
          "relative h-9 w-9 transition-all",
          hasUnread && "text-primary"
        )}
        onClick={() => setOpen((v) => !v)}
        title="Notifications"
      >
        {hasUnread ? (
          <BellRing className="h-4 w-4 animate-[wiggle_0.4s_ease-in-out]" />
        ) : (
          <Bell className="h-4 w-4" />
        )}
        {/* Unread badge */}
        {unreadCount > 0 && (
          <span className="absolute -top-0.5 -right-0.5 flex h-4 w-4 items-center justify-center rounded-full bg-destructive text-[9px] font-bold text-white shadow-sm">
            {unreadCount > 99 ? "99+" : unreadCount}
          </span>
        )}
      </Button>

      {/* Dropdown Panel */}
      {open && (
        <div className="absolute right-0 top-11 z-50 w-80 rounded-xl border border-border bg-popover shadow-2xl animate-in fade-in-0 slide-in-from-top-2 duration-200">
          {/* Header */}
          <div className="flex items-center justify-between px-3 py-2.5 border-b border-border">
            <div className="flex items-center gap-2">
              <Bell className="h-4 w-4 text-primary" />
              <span className="text-sm font-semibold">Notifications</span>
              {unreadCount > 0 && (
                <Badge className="h-4 text-[10px] px-1.5 bg-destructive text-white">
                  {unreadCount} new
                </Badge>
              )}
            </div>
            <div className="flex items-center gap-1">
              {/* Refresh */}
              <Button
                variant="ghost"
                size="sm"
                className="h-6 w-6 p-0 text-muted-foreground hover:text-foreground"
                onClick={handleRefresh}
                title="Refresh"
              >
                <RefreshCw className={cn("h-3 w-3", refreshing && "animate-spin")} />
              </Button>
              {/* Mark all read */}
              {unreadCount > 0 && (
                <Button
                  variant="ghost"
                  size="sm"
                  className="h-6 text-[10px] px-2 text-muted-foreground hover:text-foreground"
                  onClick={acknowledgeAllOnServer}
                  title="Mark all as read"
                >
                  <CheckCheck className="h-3 w-3 mr-1" /> All
                </Button>
              )}
              {/* Clear all */}
              {notifications.length > 0 && (
                <Button
                  variant="ghost"
                  size="sm"
                  className="h-6 text-[10px] px-2 text-muted-foreground hover:text-destructive"
                  onClick={clearNotifications}
                  title="Clear all (local)"
                >
                  <X className="h-3 w-3" />
                </Button>
              )}
            </div>
          </div>

          {/* Notification list */}
          <ScrollArea className="max-h-[340px]">
            {notifications.length === 0 ? (
              <div className="flex flex-col items-center justify-center py-10 gap-2 text-muted-foreground">
                <Bell className="h-8 w-8 opacity-20" />
                <p className="text-xs">No notifications yet</p>
              </div>
            ) : (
              <div className="divide-y divide-border/40">
                {notifications.slice(0, 20).map((n) => (
                  <NotificationItem
                    key={n.id}
                    n={n}
                    onAck={acknowledgeOnServer}
                  />
                ))}
              </div>
            )}
          </ScrollArea>

          {/* Footer actions */}
          <Separator />
          <div className="flex items-center gap-2 p-2">
            <Button
              id="send-notification-btn"
              size="sm"
              variant="outline"
              className="flex-1 h-8 text-[11px] gap-1.5"
              onClick={() => { setSendOpen(true); setOpen(false); }}
            >
              <Send className="h-3 w-3" />
              Send Notification
            </Button>
            <Button
              size="sm"
              variant="ghost"
              className="flex-1 h-8 text-[11px] text-muted-foreground"
              onClick={() => { window.location.href = "/settings?tab=notifications"; setOpen(false); }}
            >
              ⚙ Preferences
            </Button>
          </div>
        </div>
      )}

      {/* Send Notification Modal */}
      <SendNotificationModal
        open={sendOpen}
        onClose={() => setSendOpen(false)}
      />
    </div>
  );
}
