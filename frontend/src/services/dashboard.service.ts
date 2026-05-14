import apiClient from "@/lib/api-client";

export interface DashboardKPI {
  label: string;
  value: string | number;
  icon: string;
  status?: "normal" | "warning" | "critical";
}

export interface DashboardAlert {
  severity: "critical" | "high" | "medium" | "low";
  title: string;
  description: string;
}

export interface DashboardDeptSummary {
  slug: string;
  table: string;
  records: number;
  status: "normal" | "warning";
  alert_count: number;
}

export interface DashboardStats {
  role: string;
  department: string;
  kpis: DashboardKPI[];
  charts: Record<string, Array<Record<string, any>>>;
  alerts: DashboardAlert[];
  departments: DashboardDeptSummary[];
  registered_departments: string[];
  timestamp: string;
}

export const dashboardService = {
  async getStats(): Promise<DashboardStats> {
    const { data } = await apiClient.get<DashboardStats>("/dashboard/stats");
    return data;
  },
};
