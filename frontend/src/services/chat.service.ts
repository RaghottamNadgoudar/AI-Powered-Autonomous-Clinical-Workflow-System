import apiClient from "@/lib/api-client";
import { ChatRequest, ChatResponse } from "@/types";

export const chatService = {
  async sendMessage(request: ChatRequest): Promise<ChatResponse> {
    const { data } = await apiClient.post<ChatResponse>("/chat", request);
    return data;
  },
};
