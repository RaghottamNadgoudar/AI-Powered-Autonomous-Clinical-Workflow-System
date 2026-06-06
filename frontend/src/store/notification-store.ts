"use client";

import { create } from "zustand";
import { persist } from "zustand/middleware";
import { AlertItem } from "@/types";
import { notificationService, ServerNotification } from "@/services/notification.service";
import { supabase } from "@/lib/supabase-client";

// ── In-app notification (merged: server + ephemeral) ─────────────────────────
export interface InAppNotification {
  id: string;
  severity: "critical" | "high" | "medium" | "low";
  category: "admission" | "billing" | "emergency" | "custom_message" | "system" | "pharmacy";
  title: string;
  description: string;
  department?: string;
  sender_name?: string;
  sender_role?: string;
  email_sent?: boolean;
  timestamp: string;
  acknowledged: boolean;
  // Present for server-backed notifications
  server_id?: string;
}

// ── Notification preferences (persisted per user locally) ─────────────────────
export interface NotificationPreferences {
  admissions: boolean;
  billing: boolean;
  emergency: boolean;
  custom_messages: boolean;
  system: boolean;
  pharmacy: boolean;
  sound_on_email: boolean;
  min_severity: "low" | "medium" | "high" | "critical";
}

const DEFAULT_PREFS: NotificationPreferences = {
  admissions: true,
  billing: true,
  emergency: true,
  custom_messages: true,
  system: true,
  pharmacy: true,
  sound_on_email: true,
  min_severity: "low",
};

// ── Helper: map server notification → InAppNotification ──────────────────────
function fromServer(n: ServerNotification): InAppNotification {
  return {
    id: `srv-${n.id}`,
    server_id: n.id,
    severity: n.severity as InAppNotification["severity"],
    category: (n.category as InAppNotification["category"]) || "system",
    title: n.title,
    description: n.description,
    department: n.department ?? undefined,
    email_sent: n.email_sent,
    timestamp: n.created_at,
    acknowledged: n.acknowledged,
  };
}

interface NotificationState {
  // Legacy dashboard alerts (kept for backwards compat)
  alerts: AlertItem[];
  // In-app notification list (ephemeral + server-backed merged)
  notifications: InAppNotification[];
  unreadCount: number;
  preferences: NotificationPreferences;
  // Realtime subscription cleanup ref
  _realtimeChannel: any;

  // Legacy alert actions
  addAlert: (alert: AlertItem) => void;
  acknowledgeAlert: (id: string) => void;
  clearAll: () => void;

  // In-app notification actions
  pushNotification: (n: Omit<InAppNotification, "id" | "timestamp" | "acknowledged">) => void;
  acknowledgeNotification: (id: string) => void;
  acknowledgeAllNotifications: () => void;
  clearNotifications: () => void;
  updatePreferences: (prefs: Partial<NotificationPreferences>) => void;

  // Server-backed actions
  fetchFromServer: (userId: string) => Promise<void>;
  acknowledgeOnServer: (id: string) => Promise<void>;
  acknowledgeAllOnServer: () => Promise<void>;

  // Realtime subscription
  subscribeRealtime: (userId: string) => void;
  unsubscribeRealtime: () => void;
}

// ── Sound effect: beep on email send ──────────────────────────────────────────
export function playEmailBeep() {
  try {
    const ctx = new (window.AudioContext || (window as any).webkitAudioContext)();
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.type = "sine";
    osc.frequency.setValueAtTime(880, ctx.currentTime);
    osc.frequency.setValueAtTime(1108, ctx.currentTime + 0.1);
    gain.gain.setValueAtTime(0.25, ctx.currentTime);
    gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.4);
    osc.start(ctx.currentTime);
    osc.stop(ctx.currentTime + 0.4);
  } catch {
    // Audio API not available — silently ignore
  }
}

// ── Zustand store ─────────────────────────────────────────────────────────────
export const useNotificationStore = create<NotificationState>()(
  persist(
    (set, get) => ({
      alerts: [],
      notifications: [],
      unreadCount: 0,
      preferences: DEFAULT_PREFS,
      _realtimeChannel: null,

      // ── Legacy alerts ──────────────────────────────────────────────────────
      addAlert: (alert) =>
        set((s) => ({
          alerts: [alert, ...s.alerts].slice(0, 50),
          unreadCount: s.unreadCount + 1,
        })),

      acknowledgeAlert: (id) =>
        set((s) => ({
          alerts: s.alerts.map((a) => (a.id === id ? { ...a, acknowledged: true } : a)),
          unreadCount: Math.max(0, s.unreadCount - 1),
        })),

      clearAll: () => set({ alerts: [], unreadCount: 0 }),

      // ── In-app notifications ───────────────────────────────────────────────
      pushNotification: (n) => {
        const prefs = get().preferences;

        // Severity gating
        const severityRank = { low: 0, medium: 1, high: 2, critical: 3 };
        if (severityRank[n.severity] < severityRank[prefs.min_severity]) return;

        // Category filtering
        const categoryMap: Record<string, keyof NotificationPreferences> = {
          admission:      "admissions",
          billing:        "billing",
          emergency:      "emergency",
          custom_message: "custom_messages",
          system:         "system",
          pharmacy:       "pharmacy",
        };
        const prefKey = categoryMap[n.category];
        if (prefKey && prefs[prefKey] === false) return;

        const notification: InAppNotification = {
          ...n,
          id: n.server_id ? `srv-${n.server_id}` : `local-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
          timestamp: new Date().toISOString(),
          acknowledged: false,
        };

        // Play sound if email was sent and sound is enabled
        if (n.email_sent && prefs.sound_on_email) {
          playEmailBeep();
        }

        set((s) => {
          // Dedup: don't push if same server_id already present
          if (n.server_id && s.notifications.some((x) => x.server_id === n.server_id)) {
            return s;
          }
          return {
            notifications: [notification, ...s.notifications].slice(0, 100),
            unreadCount: s.unreadCount + 1,
          };
        });
      },

      acknowledgeNotification: (id) =>
        set((s) => ({
          notifications: s.notifications.map((n) =>
            n.id === id ? { ...n, acknowledged: true } : n
          ),
          unreadCount: Math.max(
            0,
            s.notifications.filter((n) => !n.acknowledged && n.id !== id).length
          ),
        })),

      acknowledgeAllNotifications: () =>
        set((s) => ({
          notifications: s.notifications.map((n) => ({ ...n, acknowledged: true })),
          unreadCount: 0,
        })),

      clearNotifications: () => set({ notifications: [], unreadCount: 0 }),

      updatePreferences: (prefs) =>
        set((s) => ({
          preferences: { ...s.preferences, ...prefs },
        })),

      // ── Server-backed actions ──────────────────────────────────────────────

      fetchFromServer: async (userId: string) => {
        try {
          const serverNotifs = await notificationService.getNotifications(50);
          set((s) => {
            // Merge: replace/add server-backed ones, keep ephemeral ones
            const serverIds = new Set(serverNotifs.map((n) => n.id));
            const ephemeral = s.notifications.filter(
              (n) => !n.server_id || !serverIds.has(n.server_id)
            );
            const serverMapped = serverNotifs.map(fromServer);
            const merged = [...serverMapped, ...ephemeral]
              .sort((a, b) => new Date(b.timestamp).getTime() - new Date(a.timestamp).getTime())
              .slice(0, 100);
            const unreadCount = merged.filter((n) => !n.acknowledged).length;
            return { notifications: merged, unreadCount };
          });
        } catch (err) {
          console.warn("[NotificationStore] fetchFromServer error:", err);
        }
      },

      acknowledgeOnServer: async (id: string) => {
        // Find the server_id for this notification
        const { notifications } = get();
        const notif = notifications.find((n) => n.id === id);
        const serverId = notif?.server_id;

        // Optimistic local update
        get().acknowledgeNotification(id);

        // Persist to server
        if (serverId) {
          try {
            await notificationService.acknowledgeNotification(serverId);
          } catch (err) {
            console.warn("[NotificationStore] acknowledgeOnServer error:", err);
          }
        }
      },

      acknowledgeAllOnServer: async () => {
        // Optimistic local update
        get().acknowledgeAllNotifications();

        // Persist to server
        try {
          await notificationService.acknowledgeAll();
        } catch (err) {
          console.warn("[NotificationStore] acknowledgeAllOnServer error:", err);
        }
      },

      // ── Supabase Realtime subscription ────────────────────────────────────
      subscribeRealtime: (userId: string) => {
        const existing = get()._realtimeChannel;
        if (existing) {
          supabase.removeChannel(existing);
        }

        const channel = supabase
          .channel(`notifications-${userId}`)
          .on(
            "postgres_changes",
            {
              event: "INSERT",
              schema: "public",
              table: "notifications",
            },
            (payload: any) => {
              const row: ServerNotification = payload.new;
              // Only push if this notification is for the current user
              if (row.recipient_id !== userId) return;

              const prefs = get().preferences;
              const severityRank = { low: 0, medium: 1, high: 2, critical: 3 };
              const sev = row.severity as keyof typeof severityRank;
              if (severityRank[sev] < severityRank[prefs.min_severity]) return;

              // Push into store
              get().pushNotification({
                server_id: row.id,
                severity: row.severity as InAppNotification["severity"],
                category: (row.category as InAppNotification["category"]) || "system",
                title: row.title,
                description: row.description,
                department: row.department ?? undefined,
                email_sent: row.email_sent,
              });

              // Play sound for critical/high
              if (
                (row.severity === "critical" || row.severity === "high") &&
                prefs.sound_on_email
              ) {
                playEmailBeep();
              }
            }
          )
          .subscribe();

        set({ _realtimeChannel: channel });
      },

      unsubscribeRealtime: () => {
        const channel = get()._realtimeChannel;
        if (channel) {
          supabase.removeChannel(channel);
          set({ _realtimeChannel: null });
        }
      },
    }),
    {
      name: "notification-prefs",
      // Only persist preferences (not ephemeral notifications, realtime channel, or alerts)
      partialize: (state) => ({ preferences: state.preferences }),
    }
  )
);
