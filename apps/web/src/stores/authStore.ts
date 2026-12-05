import { create } from "zustand";
import type { Me } from "../types/api";

/**
 * Access token hanya disimpan di memori (bukan localStorage) untuk mengurangi risiko XSS.
 * Sesi dipulihkan saat halaman dimuat ulang lewat refresh token di cookie httpOnly.
 */
interface AuthState {
  accessToken: string | null;
  user: Me | null;
  status: "checking" | "authenticated" | "anonymous";
  setSession: (token: string, user: Me) => void;
  clear: () => void;
  can: (permission: string) => boolean;
}

export const useAuthStore = create<AuthState>((set, get) => ({
  accessToken: null,
  user: null,
  status: "checking",
  setSession: (accessToken, user) => set({ accessToken, user, status: "authenticated" }),
  clear: () => set({ accessToken: null, user: null, status: "anonymous" }),
  can: (permission) => get().user?.permissions.includes(permission) ?? false,
}));
