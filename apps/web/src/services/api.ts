import { useAuthStore } from "../stores/authStore";
import type {
  AuditLogPage,
  DashboardSummary,
  HealthReport,
  Me,
  RoleRecord,
  SessionRecord,
  TokenResponse,
  UserRecord,
} from "../types/api";

// Hanya URL publik backend. Rahasia TIDAK PERNAH disimpan di frontend.
const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, "") ?? "";
const TIMEOUT_MS = 10_000;

export class ApiError extends Error {
  constructor(
    message: string,
    public readonly status?: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

interface RequestOptions {
  method?: string;
  body?: unknown;
  auth?: boolean;
  retryOn401?: boolean;
}

async function rawRequest(path: string, { method = "GET", body, auth = true }: RequestOptions): Promise<Response> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), TIMEOUT_MS);
  const headers: Record<string, string> = { Accept: "application/json" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const token = useAuthStore.getState().accessToken;
  if (auth && token) headers.Authorization = `Bearer ${token}`;
  try {
    return await fetch(`${API_BASE}${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      credentials: "include",
      signal: controller.signal,
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") {
      throw new ApiError("Backend tidak merespons (timeout).");
    }
    throw new ApiError("Tidak dapat terhubung ke backend.");
  } finally {
    clearTimeout(timer);
  }
}

async function errorMessage(response: Response): Promise<string> {
  try {
    const data = (await response.json()) as { detail?: unknown };
    if (typeof data.detail === "string") return data.detail;
    if (Array.isArray(data.detail)) return "Data yang dikirim tidak valid.";
  } catch {
    /* bukan JSON */
  }
  return `Backend merespons ${response.status}`;
}

let refreshInFlight: Promise<boolean> | null = null;

/** Memperbarui access token memakai cookie refresh. Satu permintaan untuk banyak pemanggil bersamaan. */
export function refreshSession(): Promise<boolean> {
  if (!refreshInFlight) {
    refreshInFlight = (async () => {
      try {
        const response = await rawRequest("/api/v1/auth/refresh", { method: "POST", auth: false });
        if (!response.ok) {
          useAuthStore.getState().clear();
          return false;
        }
        const data = (await response.json()) as TokenResponse;
        useAuthStore.getState().setSession(data.access_token, data.user);
        return true;
      } catch {
        useAuthStore.getState().clear();
        return false;
      } finally {
        refreshInFlight = null;
      }
    })();
  }
  return refreshInFlight;
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { auth = true, retryOn401 = true } = options;
  let response = await rawRequest(path, options);
  if (response.status === 401 && auth && retryOn401) {
    if (await refreshSession()) response = await rawRequest(path, options);
  }
  if (!response.ok) throw new ApiError(await errorMessage(response), response.status);
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export const api = {
  login: async (login: string, password: string): Promise<TokenResponse> => {
    const data = await request<TokenResponse>("/api/v1/auth/login", {
      method: "POST",
      body: { login, password },
      auth: false,
      retryOn401: false,
    });
    useAuthStore.getState().setSession(data.access_token, data.user);
    return data;
  },
  logout: async (): Promise<void> => {
    try {
      await request<void>("/api/v1/auth/logout", { method: "POST", retryOn401: false });
    } finally {
      useAuthStore.getState().clear();
    }
  },
  me: () => request<Me>("/api/v1/auth/me"),
  changePassword: (current_password: string, new_password: string) =>
    request<void>("/api/v1/auth/change-password", { method: "POST", body: { current_password, new_password } }),
  sessions: () => request<SessionRecord[]>("/api/v1/auth/sessions"),
  revokeSession: (id: string) => request<void>(`/api/v1/auth/sessions/${id}`, { method: "DELETE" }),

  health: () => request<HealthReport>("/api/v1/health"),
  dashboardSummary: () => request<DashboardSummary>("/api/v1/dashboard/summary"),

  users: () => request<UserRecord[]>("/api/v1/users"),
  roles: () => request<RoleRecord[]>("/api/v1/roles"),
  createUser: (body: { username: string; email: string; full_name: string; password: string; roles: string[] }) =>
    request<UserRecord>("/api/v1/users", { method: "POST", body }),
  updateUser: (id: string, body: { full_name?: string; is_active?: boolean; roles?: string[] }) =>
    request<UserRecord>(`/api/v1/users/${id}`, { method: "PATCH", body }),

  auditLogs: (params: Record<string, string | number | undefined>) => {
    const query = new URLSearchParams();
    for (const [key, value] of Object.entries(params)) {
      if (value !== undefined && value !== "") query.set(key, String(value));
    }
    return request<AuditLogPage>(`/api/v1/audit-logs?${query.toString()}`);
  },
};
