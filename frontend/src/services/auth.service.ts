import apiClient from "@/lib/api-client";
import { AuthResponse, LoginCredentials, UserPublic } from "@/types";

export interface ChangePasswordPayload {
  current_password: string;
  new_password: string;
  confirm_password: string;
}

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

  async changePassword(payload: ChangePasswordPayload): Promise<{ message: string }> {
    const { data } = await apiClient.post<{ message: string }>("/auth/change-password", payload);
    return data;
  },
};

