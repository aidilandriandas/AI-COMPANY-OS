import { useAuthStore } from "../stores/authStore";
import type {
  ActionRequestRecord,
  ActionStatus,
  AuditLogPage,
  KillSwitch,
  Mission,
  MissionAction,
  MissionInput,
  MissionTemplate,
  PolicyDecision,
  PolicyMode,
  PolicyView,
  RiskLevel,
  SettingsView,
  BrainCommit,
  BrainContext,
  BrainContextRequest,
  BrainFacets,
  BrainHealth,
  BrainNote,
  BrainPreview,
  BrainSearchMode,
  BrainSearchResult,
  BrainSyncResult,
  BrainTreeNode,
  BrainVersion,
  BrainWriteResult,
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
    /** Data tambahan dari backend (mis. `conflict_path`, `current_hash`, `findings`). */
    public readonly data: Record<string, unknown> = {},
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

async function toApiError(response: Response): Promise<ApiError> {
  try {
    const data = (await response.json()) as Record<string, unknown> & { detail?: unknown };
    if (typeof data.detail === "string") return new ApiError(data.detail, response.status, data);
    if (Array.isArray(data.detail)) return new ApiError("Data yang dikirim tidak valid.", response.status, data);
  } catch {
    /* bukan JSON */
  }
  return new ApiError(`Backend merespons ${response.status}`, response.status);
}

function queryString(params: Record<string, string | number | undefined | null>): string {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== "") query.set(key, String(value));
  }
  return query.toString();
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
  if (!response.ok) throw await toApiError(response);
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
  dashboardSummary: (missionId?: string | null) =>
    request<DashboardSummary>(`/api/v1/dashboard/summary?${queryString({ mission_id: missionId })}`),

  missions: {
    list: (includeArchived = false) =>
      request<Mission[]>(`/api/v1/missions?${queryString({ include_archived: includeArchived ? "true" : undefined })}`),
    get: (id: string) => request<Mission>(`/api/v1/missions/${id}`),
    templates: () => request<MissionTemplate[]>("/api/v1/mission-templates"),
    create: (body: MissionInput & { template_key: string | null }) =>
      request<Mission>("/api/v1/missions", { method: "POST", body }),
    update: (id: string, body: MissionInput) => request<Mission>(`/api/v1/missions/${id}`, { method: "PUT", body }),
    changeStatus: (id: string, action: MissionAction) =>
      request<Mission>(`/api/v1/missions/${id}/status`, { method: "POST", body: { action } }),
    killSwitch: (id: string, active: boolean, reason: string) =>
      request<Mission>(`/api/v1/missions/${id}/kill-switch`, { method: "POST", body: { active, reason } }),
  },

  killSwitch: {
    get: () => request<KillSwitch>("/api/v1/kill-switch"),
    set: (active: boolean, reason: string) =>
      request<KillSwitch>("/api/v1/kill-switch", { method: "POST", body: { active, reason } }),
  },

  policy: {
    get: (missionId?: string | null) => request<PolicyView>(`/api/v1/policy?${queryString({ mission_id: missionId })}`),
    update: (level: RiskLevel, mode: PolicyMode | null, missionId?: string | null, note = "") =>
      request<PolicyView>(`/api/v1/policy/${level}`, {
        method: "PUT",
        body: { mode, mission_id: missionId ?? null, note },
      }),
    evaluate: (risk_level: RiskLevel, missionId?: string | null) =>
      request<PolicyDecision>("/api/v1/policy/evaluate", {
        method: "POST",
        body: { risk_level, mission_id: missionId ?? null },
      }),
  },

  actionRequests: {
    list: (params: { status?: ActionStatus; mission_id?: string | null } = {}) =>
      request<ActionRequestRecord[]>(`/api/v1/action-requests?${queryString(params)}`),
    decide: (id: string, decision: "approve" | "reject", note: string) =>
      request<ActionRequestRecord>(`/api/v1/action-requests/${id}/decision`, {
        method: "POST",
        body: { decision, note },
      }),
  },

  settings: {
    get: () => request<SettingsView>("/api/v1/settings"),
    update: (values: Record<string, number | null>, reset: string[] = []) =>
      request<SettingsView>("/api/v1/settings", { method: "PATCH", body: { values, reset } }),
  },

  users: () => request<UserRecord[]>("/api/v1/users"),
  roles: () => request<RoleRecord[]>("/api/v1/roles"),
  createUser: (body: { username: string; email: string; full_name: string; password: string; roles: string[] }) =>
    request<UserRecord>("/api/v1/users", { method: "POST", body }),
  updateUser: (id: string, body: { full_name?: string; is_active?: boolean; roles?: string[] }) =>
    request<UserRecord>(`/api/v1/users/${id}`, { method: "PATCH", body }),

  auditLogs: (params: Record<string, string | number | undefined>) =>
    request<AuditLogPage>(`/api/v1/audit-logs?${queryString(params)}`),

  brain: {
    tree: () => request<BrainTreeNode[]>("/api/v1/brain/tree"),
    facets: () => request<BrainFacets>("/api/v1/brain/facets"),
    note: (path: string) => request<BrainNote>(`/api/v1/brain/note?${queryString({ path })}`),
    preview: (path: string, content: string) =>
      request<BrainPreview>("/api/v1/brain/note/preview", { method: "POST", body: { path, content } }),
    save: (body: { path: string; content: string; base_hash: string | null; message?: string }) =>
      request<BrainWriteResult>("/api/v1/brain/note", { method: "PUT", body }),
    remove: (path: string, base_hash: string) =>
      request<{ path: string; commit: string | null }>("/api/v1/brain/note/delete", {
        method: "POST",
        body: { path, base_hash, confirm: true },
      }),
    search: (q: string, mode: BrainSearchMode, filters: { type?: string; mission?: string; tag?: string } = {}) =>
      request<BrainSearchResult>(`/api/v1/brain/search?${queryString({ q, mode, ...filters })}`),
    history: (path: string) => request<BrainCommit[]>(`/api/v1/brain/history?${queryString({ path })}`),
    version: (path: string, commit: string) =>
      request<BrainVersion>(`/api/v1/brain/history/version?${queryString({ path, commit })}`),
    restore: (path: string, commit: string, base_hash: string | null) =>
      request<BrainWriteResult>("/api/v1/brain/history/restore", { method: "POST", body: { path, commit, base_hash } }),
    sync: () => request<BrainSyncResult>("/api/v1/brain/sync", { method: "POST" }),
    health: () => request<BrainHealth>("/api/v1/brain/health"),
    context: (body: BrainContextRequest) =>
      request<BrainContext>("/api/v1/brain/context", { method: "POST", body }),
  },
};
