import apiClient from "@/lib/api-client";
import { HealthStatus } from "@/types";

export const healthService = {
  async getStatus(): Promise<HealthStatus> {
    const { data } = await apiClient.get<HealthStatus>("/health");
    return data;
  },
};
