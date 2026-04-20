import apiClient from "@/lib/api-client";
import { OrchestrateRequest, OrchestrateResponse } from "@/types";

export const orchestratorService = {
  async process(request: OrchestrateRequest): Promise<OrchestrateResponse> {
    const { data } = await apiClient.post<OrchestrateResponse>("/orchestrate", request);
    return data;
  },
};
