import { API_URL } from "@/lib/constants";

// ── Types ─────────────────────────────────────────────────────────────────────

export interface StaffMember {
  id: string;
  full_name: string;
  role: string;
  department: string;
  contact_email?: string;
  email?: string;
}

export interface ServerNotification {
  id: string;
  recipient_id: string;
  sender_id: string | null;
  severity: "critical" | "high" | "medium" | "low";
  category: string;
  title: string;
  description: string;
  department: string | null;
  patient_id: string | null;
  source_event_id: string | null;
  acknowledged: boolean;
  acknowledged_at: string | null;
  email_sent: boolean;
  created_at: string;
}

export interface SendNotificationPayload {
  recipient_id?: string;
  recipient_department?: string;
  recipient_roles?: string[];
  title: string;
  message: string;
  severity?: "low" | "medium" | "high" | "critical";
  send_email?: boolean;
}

export interface SendNotificationResponse {
  success: boolean;
  emails_sent_to: string[];
  recipients_notified: number;
  message: string;
}

// ── Auth header helper ─────────────────────────────────────────────────────────

function authHeaders(): HeadersInit {
  const token = typeof window !== "undefined" ? localStorage.getItem("access_token") : null;
  return {
    "Content-Type": "application/json",
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
  };
}

// ── Service ───────────────────────────────────────────────────────────────────

export const notificationService = {
  /** Fetch the current user's notification inbox (newest first) */
  async getNotifications(limit = 50): Promise<ServerNotification[]> {
    const res = await fetch(`${API_URL}/notifications?limit=${limit}`, {
      headers: authHeaders(),
    });
    if (!res.ok) return [];
    return res.json();
  },

  /** Get the unread (unacknowledged) count for the bell badge */
  async getUnreadCount(): Promise<number> {
    const res = await fetch(`${API_URL}/notifications/unread-count`, {
      headers: authHeaders(),
    });
    if (!res.ok) return 0;
    const data = await res.json();
    return data.count ?? 0;
  },

  /** Mark a single notification as read */
  async acknowledgeNotification(id: string): Promise<void> {
    await fetch(`${API_URL}/notifications/${id}/acknowledge`, {
      method: "PATCH",
      headers: authHeaders(),
    });
  },

  /** Mark ALL notifications as read */
  async acknowledgeAll(): Promise<void> {
    await fetch(`${API_URL}/notifications/acknowledge-all`, {
      method: "POST",
      headers: authHeaders(),
    });
  },

  /** Fetch staff list for the send-to dropdown */
  async getStaffList(department?: string, role?: string): Promise<StaffMember[]> {
    const params = new URLSearchParams();
    if (department) params.set("department", department);
    if (role) params.set("role", role);
    const res = await fetch(
      `${API_URL}/notifications/staff-list${params.toString() ? `?${params}` : ""}`,
      { headers: authHeaders() }
    );
    if (!res.ok) throw new Error("Failed to fetch staff list");
    return res.json();
  },

  /** Send a custom notification (and optionally email) to a staff member or department */
  async sendNotification(
    payload: SendNotificationPayload
  ): Promise<SendNotificationResponse> {
    const res = await fetch(`${API_URL}/notifications/send`, {
      method: "POST",
      headers: authHeaders(),
      body: JSON.stringify(payload),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error((err as any).detail || "Failed to send notification");
    }
    return res.json();
  },
};
