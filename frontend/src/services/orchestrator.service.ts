import apiClient from "@/lib/api-client";
import { OrchestrateRequest, OrchestrateResponse } from "@/types";

export const orchestratorService = {
  async process(request: OrchestrateRequest): Promise<OrchestrateResponse> {
    const { data } = await apiClient.post<OrchestrateResponse>("/orchestrate", request, {
      timeout: 120000, // 2 minutes for complex reasoning tasks
    });
    return data;
  },
};
