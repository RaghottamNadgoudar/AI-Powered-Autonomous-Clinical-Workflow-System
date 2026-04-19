import { create } from "zustand";
import type { User } from "@/types";

interface AuthState {
  user: User | null;
  token: string | null;
  isAuthenticated: boolean;
  login: (token: string, user: User) => void;
  logout: () => void;
  hydrate: () => void;
}

export const useAuthStore = create<AuthState>((set) => ({
  user: null,
  token: null,
  isAuthenticated: false,

  login: (token, user) => {
    localStorage.setItem("cwf_token", token);
    localStorage.setItem("cwf_user", JSON.stringify(user));
    set({ user, token, isAuthenticated: true });
  },

  logout: () => {
    localStorage.removeItem("cwf_token");
    localStorage.removeItem("cwf_user");
    set({ user: null, token: null, isAuthenticated: false });
    window.location.href = "/login";
  },

  // Re-hydrate from localStorage on page load
  hydrate: () => {
    if (typeof window === "undefined") return;
    const token = localStorage.getItem("cwf_token");
    const raw = localStorage.getItem("cwf_user");
    if (token && raw) {
      try {
        const user: User = JSON.parse(raw);
        set({ user, token, isAuthenticated: true });
      } catch {
        localStorage.removeItem("cwf_token");
        localStorage.removeItem("cwf_user");
      }
    }
  },
}));
