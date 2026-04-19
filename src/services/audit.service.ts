import apiClient from "@/lib/api-client";
import { AuditLogEntry } from "@/types";

export const auditService = {
  async getLogs(limit = 50): Promise<{ count: number; logs: AuditLogEntry[] }> {
    const { data } = await apiClient.get("/audit/logs", { params: { limit } });
    return data;
  },
};
