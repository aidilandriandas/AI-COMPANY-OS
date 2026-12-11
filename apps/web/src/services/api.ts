import { useAuthStore } from "../stores/authStore";
import type {
  AgentTemplate,
  AgentTemplateInput,
  Employee,
  EmployeeProfileInput,
  MissionPlan,
  OfficeView,
  OfficeEvent,
  EmployeeMessage,
  MissionRunResult,
  QueueStatus,
  RunAction,
  TaskRun,
  TaskRunDetail,
  WorkflowStageDef,
  WorkflowView,
  PlanApproved,
  PlanUpdate,
  Task,
  TaskInput,
  ToolInfo,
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
  AIProvidersView,
  AIProviderTestResult,
  AIProviderUpdate,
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
  ContentDetail,
  ContentInput,
  ContentSummary,
  ContentTools,
  ProjectDetail,
  CostRecordRow,
  BrainAnswer,
  BrainGraph,
  InboxItem,
  KeeperResult,
  MindSnapshot,
  TimelineEntry,
  AnalyticsOverview,
  AnalyticsReportRecord,
  EmployeeBudget,
  FinancePeriod,
  FinanceReport,
  ProjectInput,
  ProjectKind,
  ProjectSummary,
  ProjectTools,
  TrafficReport,
  MediaUrl,
  ApproveInput,
  ChannelUpdateInput,
  ManualPackage,
  MetadataEditInput,
  NotificationList,
  PublishJob,
  PublishingChannel,
  PublishingStatus,
  ReviewBrief,
  ReviewMark,
  ReviewPackage,
  BackupItem,
  HousekeepingJob,
  IntegrationsOverview,
  LayoutDesk,
  LayoutRoom,
  RetentionCandidate,
  SystemMonitor,
  Meeting,
  MeetingConfig,
  OfficeLayoutView,
  ReplayView,
  StandupReport,
  StandupView,
} from "../types/api";

// Hanya URL publik backend. Rahasia TIDAK PERNAH disimpan di frontend.
const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, "") ?? "";
const TIMEOUT_MS = 10_000;
/** Permintaan yang menunggu jawaban model AI sungguhan (bisa lama, apalagi model yang "berpikir" dulu). */
const AI_TIMEOUT_MS = 180_000;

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
  timeoutMs?: number;
}

async function rawRequest(
  path: string,
  { method = "GET", body, auth = true, timeoutMs = TIMEOUT_MS }: RequestOptions,
): Promise<Response> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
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

function queryString(params: Record<string, string | number | boolean | undefined | null>): string {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== "") query.set(key, String(value));
  }
  return query.toString();
}

/** URL WebSocket backend (ws/wss) untuk path API. Token TIDAK ditaruh di URL — dikirim sebagai pesan pertama. */
export function websocketUrl(path: string): string {
  const base = API_BASE || window.location.origin;
  const url = new URL(path, base.endsWith("/") ? base : `${base}/`);
  url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
  return url.toString();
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

/** Unduhan teks (ekspor YAML/JSON) dengan autentikasi yang sama. */
async function requestText(path: string): Promise<{ text: string; filename: string }> {
  let response = await rawRequest(path, {});
  if (response.status === 401 && (await refreshSession())) response = await rawRequest(path, {});
  if (!response.ok) throw await toApiError(response);
  const disposition = response.headers.get("content-disposition") ?? "";
  const filename = /filename="([^"]+)"/.exec(disposition)?.[1] ?? "export.txt";
  return { text: await response.text(), filename };
}

/** Unduhan biner (mis. ZIP) dengan header Authorization — token tidak pernah ditaruh di URL. */
async function requestBlob(path: string): Promise<{ blob: Blob; filename: string }> {
  let response = await rawRequest(path, {});
  if (response.status === 401 && (await refreshSession())) response = await rawRequest(path, {});
  if (!response.ok) throw await toApiError(response);
  const disposition = response.headers.get("content-disposition") ?? "";
  const filename = /filename="?([^";]+)"?/.exec(disposition)?.[1] ?? "download.bin";
  return { blob: await response.blob(), filename };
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

  /** Kredensial provider AI: key dikirim SEKALI ke backend (disimpan terenkripsi), tidak pernah dikirim balik. */
  aiProviders: {
    get: () => request<AIProvidersView>("/api/v1/settings/ai-providers"),
    update: (provider: string, body: AIProviderUpdate) =>
      request<AIProvidersView>(`/api/v1/settings/ai-providers/${provider}`, { method: "PUT", body }),
    test: (provider: string, body: { api_key?: string; ollama_base_url?: string }) =>
      request<AIProviderTestResult>(`/api/v1/settings/ai-providers/${provider}/test`, {
        method: "POST",
        body,
        timeoutMs: 60_000,
      }),
  },

  tools: () => request<ToolInfo[]>("/api/v1/tools"),

  agentTemplates: {
    list: () => request<AgentTemplate[]>("/api/v1/agent-templates"),
    create: (body: AgentTemplateInput & { key: string }) =>
      request<AgentTemplate>("/api/v1/agent-templates", { method: "POST", body }),
    update: (id: string, body: AgentTemplateInput) =>
      request<AgentTemplate>(`/api/v1/agent-templates/${id}`, { method: "PUT", body }),
    duplicate: (id: string, key?: string) =>
      request<AgentTemplate>(`/api/v1/agent-templates/${id}/duplicate`, { method: "POST", body: { key: key || null } }),
    remove: (id: string) => request<void>(`/api/v1/agent-templates/${id}`, { method: "DELETE" }),
    export: (id: string, format: "yaml" | "json") =>
      requestText(`/api/v1/agent-templates/${id}/export?${queryString({ format })}`),
    import: (content: string, key?: string) =>
      request<AgentTemplate>("/api/v1/agent-templates/import", { method: "POST", body: { content, key: key || null } }),
  },

  missionTemplates: {
    export: (key: string, format: "yaml" | "json") =>
      requestText(`/api/v1/mission-templates/${key}/export?${queryString({ format })}`),
    import: (content: string, key?: string) =>
      request<MissionTemplate>("/api/v1/mission-templates/import", { method: "POST", body: { content, key: key || null } }),
  },

  employees: {
    list: (params: { mission_id?: string | null; include_executive?: boolean } = {}) =>
      request<Employee[]>(
        `/api/v1/employees?${queryString({
          mission_id: params.mission_id,
          include_executive: params.include_executive === false ? "false" : undefined,
        })}`,
      ),
    get: (id: string) => request<Employee>(`/api/v1/employees/${id}`),
    hire: (body: { mission_id: string; template_key: string; department_name?: string; name?: string }) =>
      request<Employee>("/api/v1/employees", { method: "POST", body }),
    update: (id: string, body: EmployeeProfileInput) =>
      request<Employee>(`/api/v1/employees/${id}`, { method: "PUT", body }),
    setEnabled: (id: string, enabled: boolean) =>
      request<Employee>(`/api/v1/employees/${id}/enabled`, { method: "POST", body: { enabled } }),
    writeBrainNote: (id: string) =>
      request<{ brain_note: "created" | "existing" | "failed"; brain_path: string }>(
        `/api/v1/employees/${id}/brain-note`,
        { method: "POST" },
      ),
  },

  plans: {
    list: (missionId: string) => request<MissionPlan[]>(`/api/v1/missions/${missionId}/plans`),
    generate: (missionId: string) => request<MissionPlan>(`/api/v1/missions/${missionId}/plans`, { method: "POST" }),
    update: (id: string, body: PlanUpdate) => request<MissionPlan>(`/api/v1/plans/${id}`, { method: "PUT", body }),
    approve: (id: string, note = "") =>
      request<PlanApproved>(`/api/v1/plans/${id}/approve`, { method: "POST", body: { note } }),
    reject: (id: string, note = "") => request<MissionPlan>(`/api/v1/plans/${id}/reject`, { method: "POST", body: { note } }),
  },

  tasks: {
    list: (missionId: string) => request<Task[]>(`/api/v1/missions/${missionId}/tasks`),
    byAssignee: (employeeId: string) => request<Task[]>(`/api/v1/tasks?${queryString({ assignee_id: employeeId })}`),
    create: (missionId: string, body: TaskInput) =>
      request<Task>(`/api/v1/missions/${missionId}/tasks`, { method: "POST", body }),
    assign: (id: string, assigneeId: string | null) =>
      request<Task>(`/api/v1/tasks/${id}/assign`, { method: "POST", body: { assignee_id: assigneeId } }),
    cancel: (id: string) => request<Task>(`/api/v1/tasks/${id}/cancel`, { method: "POST" }),
  },

  office: (missionId?: string | null) => request<OfficeView>(`/api/v1/office?${queryString({ mission_id: missionId })}`),

  system: {
    monitor: () => request<SystemMonitor>("/api/v1/system/monitor"),
    cleanupTemp: () => request<{ files: number; bytes: number }>("/api/v1/system/storage/cleanup-temp", { method: "POST" }),
    retention: () => request<{ days: number | null; candidates: RetentionCandidate[] }>("/api/v1/system/storage/retention"),
    applyRetention: (versionIds: string[]) =>
      request<{ deleted: number; bytes: number }>("/api/v1/system/storage/retention", { method: "POST", body: { version_ids: versionIds } }),
    backups: () => request<BackupItem[]>("/api/v1/system/backups"),
    runBackup: () => request<BackupItem>("/api/v1/system/backups", { method: "POST" }),
    downloadBackup: (id: string) => requestBlob(`/api/v1/system/backups/${id}/download`),
    runHousekeeping: () =>
      request<{ ran: Record<string, string>; status: HousekeepingJob[] }>("/api/v1/system/housekeeping/run", { method: "POST" }),
  },

  integrations: (missionId?: string | null) =>
    request<IntegrationsOverview>(`/api/v1/integrations?${queryString({ mission_id: missionId })}`),

  officeV3: {
    meetings: (missionId?: string | null) =>
      request<Meeting[]>(`/api/v1/office/meetings?${queryString({ mission_id: missionId })}`),
    meetingConfig: () => request<MeetingConfig>("/api/v1/office/meetings/config"),
    meeting: (id: string) => request<Meeting>(`/api/v1/office/meetings/${id}`),
    startMeeting: (body: { agenda: string; participant_ids: string[]; mission_id?: string | null; max_rounds?: number }) =>
      request<Meeting>("/api/v1/office/meetings", { method: "POST", body }),
    cancelMeeting: (id: string) => request<Meeting>(`/api/v1/office/meetings/${id}/cancel`, { method: "POST" }),
    standup: (missionId?: string | null) =>
      request<StandupView>(`/api/v1/office/standup?${queryString({ mission_id: missionId })}`),
    runStandup: (missionId?: string | null) =>
      request<{ day: string; reports: StandupReport[]; brain_path: string }>("/api/v1/office/standup/run", {
        method: "POST",
        body: { mission_id: missionId ?? null },
      }),
    layout: (floor: string) => request<OfficeLayoutView>(`/api/v1/office/layout/${encodeURIComponent(floor)}`),
    saveLayout: (floor: string, body: { rooms: LayoutRoom[]; desks: Record<string, LayoutDesk>; base_version: number }) =>
      request<OfficeLayoutView>(`/api/v1/office/layout/${encodeURIComponent(floor)}`, { method: "PUT", body }),
    resetLayout: (floor: string) =>
      request<OfficeLayoutView>(`/api/v1/office/layout/${encodeURIComponent(floor)}`, { method: "DELETE" }),
    replay: (hours: number, missionId?: string | null) =>
      request<ReplayView>(`/api/v1/office/replay?${queryString({ hours, mission_id: missionId })}`),
  },

  runs: {
    list: (params: { mission_id?: string | null; employee_id?: string; task_id?: string; status?: string; limit?: number } = {}) =>
      request<TaskRun[]>(`/api/v1/runs?${queryString(params)}`),
    get: (id: string) => request<TaskRunDetail>(`/api/v1/runs/${id}`),
    control: (id: string, action: RunAction) => request<TaskRunDetail>(`/api/v1/runs/${id}/${action}`, { method: "POST" }),
    startTask: (taskId: string) => request<TaskRun>(`/api/v1/tasks/${taskId}/run`, { method: "POST" }),
    startMission: (missionId: string) => request<MissionRunResult>(`/api/v1/missions/${missionId}/run`, { method: "POST" }),
  },

  orchestration: {
    status: () => request<QueueStatus>("/api/v1/orchestration/status"),
    recover: () => request<{ recovered: number }>("/api/v1/orchestration/recover", { method: "POST" }),
  },

  events: (params: { mission_id?: string | null; employee_id?: string; limit?: number } = {}) =>
    request<OfficeEvent[]>(`/api/v1/events?${queryString(params)}`),

  messages: {
    list: (employeeId: string) => request<EmployeeMessage[]>(`/api/v1/employees/${employeeId}/messages`),
    send: (employeeId: string, body: string, taskId?: string | null) =>
      request<{ instruction: EmployeeMessage; reply: EmployeeMessage }>(`/api/v1/employees/${employeeId}/messages`, {
        method: "POST",
        body: { body, task_id: taskId ?? null },
        timeoutMs: AI_TIMEOUT_MS, // balasan ditulis model AI sungguhan
      }),
  },

  content: {
    tools: () => request<ContentTools>("/api/v1/content/tools"),
    list: (params: { mission_id?: string | null; status?: string; include_archived?: boolean } = {}) =>
      request<ContentSummary[]>(`/api/v1/content?${queryString(params)}`),
    get: (id: string, version?: number) =>
      request<ContentDetail>(`/api/v1/content/${id}?${queryString({ version })}`),
    create: (missionId: string, body: ContentInput) =>
      request<ContentDetail>(`/api/v1/missions/${missionId}/content`, { method: "POST", body }),
    reproduce: (id: string, note: string) =>
      request<ContentDetail>(`/api/v1/content/${id}/reproduce`, { method: "POST", body: { note } }),
    archive: (id: string) => request<ContentDetail>(`/api/v1/content/${id}/archive`, { method: "POST" }),
    /** URL bertanda tangan berumur pendek (bukan token sesi) untuk <video>/<img>/unduh. */
    mediaUrl: async (assetId: string, download = false): Promise<MediaUrl> => {
      const result = await request<MediaUrl>(`/api/v1/content/assets/${assetId}/url?${queryString({ download: download || undefined })}`);
      return { ...result, url: `${API_BASE}${result.url}` };
    },
  },

  projects: {
    tools: () => request<ProjectTools>("/api/v1/projects/tools"),
    list: (params: { kind?: ProjectKind; mission_id?: string | null; include_archived?: boolean } = {}) =>
      request<ProjectSummary[]>(`/api/v1/projects?${queryString(params)}`),
    get: (id: string, version?: number) =>
      request<ProjectDetail>(`/api/v1/projects/${id}?${queryString({ version })}`),
    create: (missionId: string, body: ProjectInput) =>
      request<ProjectDetail>(`/api/v1/missions/${missionId}/projects`, { method: "POST", body }),
    reproduce: (id: string, note: string) =>
      request<ProjectDetail>(`/api/v1/projects/${id}/reproduce`, { method: "POST", body: { note } }),
    archive: (id: string) => request<ProjectDetail>(`/api/v1/projects/${id}/archive`, { method: "POST" }),
    previewUrl: (id: string, version?: number) =>
      request<{ url: string; expires_at: string }>(`/api/v1/projects/${id}/preview-url?${queryString({ version })}`),
    document: (id: string, name: string, version?: number) =>
      request<{ name: string; title: string; text: string }>(
        `/api/v1/projects/${id}/documents/${encodeURIComponent(name)}?${queryString({ version })}`,
      ),
    source: (id: string, path: string, version?: number) =>
      request<{ path: string; text: string }>(
        `/api/v1/projects/${id}/mvp/${path.split("/").map(encodeURIComponent).join("/")}?${queryString({ version })}`,
      ),
    report: (id: string) => request<TrafficReport>(`/api/v1/projects/${id}/report`),
  },
  approvals: {
    list: (params: { status?: string; mission_id?: string | null } = {}) =>
      request<ReviewBrief[]>(`/api/v1/approvals?${queryString({ status: params.status ?? "pending_review", mission_id: params.mission_id })}`),
    get: (id: string) => request<ReviewPackage>(`/api/v1/approvals/${id}`),
    checklist: () => request<string[]>("/api/v1/approvals/checklist"),
    saveChecklist: (items: string[]) => request<string[]>("/api/v1/approvals/checklist", { method: "PUT", body: { items } }),
    approve: (id: string, body: ApproveInput) =>
      request<ReviewPackage>(`/api/v1/approvals/${id}/approve`, { method: "POST", body }),
    revision: (id: string, note: string, marks: ReviewMark[]) =>
      request<ReviewBrief>(`/api/v1/approvals/${id}/revision`, { method: "POST", body: { note, marks } }),
    reject: (id: string, reason: string) =>
      request<ReviewBrief>(`/api/v1/approvals/${id}/reject`, { method: "POST", body: { reason } }),
    editMetadata: (id: string, body: MetadataEditInput) =>
      request<ReviewPackage>(`/api/v1/approvals/${id}/metadata`, { method: "POST", body }),
  },

  publishing: {
    status: () => request<PublishingStatus>("/api/v1/publishing/status"),
    jobs: (params: { status?: string; platform?: string; mission_id?: string | null } = {}) =>
      request<PublishJob[]>(`/api/v1/publishing/jobs?${queryString(params)}`),
    manualPackage: (jobId: string) => request<ManualPackage>(`/api/v1/publishing/jobs/${jobId}/package`),
    cancel: (jobId: string) => request<PublishJob>(`/api/v1/publishing/jobs/${jobId}/cancel`, { method: "POST" }),
    retry: (jobId: string) => request<PublishJob>(`/api/v1/publishing/jobs/${jobId}/retry`, { method: "POST" }),
    markPublished: (jobId: string, url: string) =>
      request<PublishJob>(`/api/v1/publishing/jobs/${jobId}/mark-published`, { method: "POST", body: { url } }),
    updateChannel: (platform: string, body: ChannelUpdateInput) =>
      request<PublishingChannel>(`/api/v1/publishing/channels/${platform}`, { method: "PUT", body }),
    connect: (platform: string, adapter: "mock" | "youtube" | "netlify") =>
      request<{ channel: PublishingChannel | null; authorization_url: string | null }>(
        `/api/v1/publishing/channels/${platform}/connect`,
        { method: "POST", body: { adapter } },
      ),
    disconnect: (platform: string) =>
      request<PublishingChannel>(`/api/v1/publishing/channels/${platform}/disconnect`, { method: "POST" }),
  },

  analytics: {
    overview: (days: number, mission_id?: string | null) =>
      request<AnalyticsOverview>(`/api/v1/analytics/overview?${queryString({ days, mission_id })}`),
    reports: (mission_id?: string | null) =>
      request<AnalyticsReportRecord[]>(`/api/v1/analytics/reports?${queryString({ mission_id })}`),
    createReport: (days: number, mission_id?: string | null) =>
      request<AnalyticsReportRecord>("/api/v1/analytics/reports", { method: "POST", body: { days, mission_id: mission_id ?? null } }),
  },

  finance: {
    report: (period: FinancePeriod, mission_id?: string | null) =>
      request<FinanceReport>(`/api/v1/finance/report?${queryString({ period, mission_id })}`),
    records: (mission_id?: string | null, limit = 100) =>
      request<CostRecordRow[]>(`/api/v1/finance/records?${queryString({ mission_id, limit })}`),
    employees: (mission_id?: string | null) =>
      request<EmployeeBudget[]>(`/api/v1/finance/employees?${queryString({ mission_id })}`),
    setGlobal: (body: { daily: number | null; monthly: number | null; output: number | null }) =>
      request<{ daily: number | null; monthly: number | null; output: number | null }>("/api/v1/finance/limits/global", { method: "PUT", body }),
    setMission: (id: string, body: { daily: number | null; monthly: number | null; total: number | null }) =>
      request<{ daily: number | null; monthly: number | null; total: number | null }>(`/api/v1/finance/limits/missions/${id}`, { method: "PUT", body }),
    setEmployee: (id: string, body: { daily: number | null; monthly: number | null }) =>
      request<{ daily: number | null; monthly: number | null }>(`/api/v1/finance/limits/employees/${id}`, { method: "PUT", body }),
  },

  notifications: {
    list: () => request<NotificationList>("/api/v1/notifications"),
    markRead: (ids: string[] = []) => request<{ marked: number }>("/api/v1/notifications/read", { method: "POST", body: { ids } }),
  },

  workflow: {
    get: (missionId: string) => request<WorkflowView>(`/api/v1/missions/${missionId}/workflow`),
    save: (missionId: string, stages: WorkflowStageDef[], baseVersion: number) =>
      request<WorkflowView>(`/api/v1/missions/${missionId}/workflow`, {
        method: "PUT",
        body: { stages, base_version: baseVersion },
      }),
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
    graph: (params: { mission?: string; type?: string; limit?: number } = {}) =>
      request<BrainGraph>(`/api/v1/brain/graph?${queryString(params)}`),
    ask: (question: string, mission?: string) =>
      request<BrainAnswer>("/api/v1/brain/ask", { method: "POST", body: { question, mission: mission || null } }),
    mind: (agent: string) => request<MindSnapshot[]>(`/api/v1/brain/mind?${queryString({ agent })}`),
    mindSnapshot: (id: string) => request<MindSnapshot>(`/api/v1/brain/mind/${id}`),
    inbox: (include_resolved = false) =>
      request<InboxItem[]>(`/api/v1/brain/inbox?${queryString({ include_resolved: include_resolved || undefined })}`),
    resolveInbox: (path: string, approve: boolean, note = "") =>
      request<{ path: string; status: string; applied_to: string | null }>("/api/v1/brain/inbox/resolve", {
        method: "POST",
        body: { path, approve, note },
      }),
    flags: (body: { path: string; base_hash: string; pinned?: boolean; locked?: boolean; archived?: boolean }) =>
      request<{ path: string; content_hash: string; changes: string[] }>("/api/v1/brain/note/flags", { method: "POST", body }),
    timeline: (params: { limit?: number; mission?: string } = {}) =>
      request<TimelineEntry[]>(`/api/v1/brain/timeline?${queryString(params)}`),
    exportZip: () => requestBlob("/api/v1/brain/export"),
    runKeeper: () => request<KeeperResult>("/api/v1/brain/keeper/run", { method: "POST" }),
  },
};
