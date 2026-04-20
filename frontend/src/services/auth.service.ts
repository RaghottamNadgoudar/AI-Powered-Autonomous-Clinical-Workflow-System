import apiClient from "@/lib/api-client";
import { AuthResponse, LoginCredentials, UserPublic } from "@/types";

export const authService = {
  async login(credentials: LoginCredentials): Promise<AuthResponse> {
    const { data } = await apiClient.post<AuthResponse>("/auth/login", credentials);
    return data;
  },

  async getMe(): Promise<UserPublic> {
    const { data } = await apiClient.get<UserPublic>("/auth/me");
    return data;
  },

  async verifyToken(): Promise<{ valid: boolean; user_id: string; role: string; department: string }> {
    const { data } = await apiClient.get("/auth/verify");
    return data;
  },
};
