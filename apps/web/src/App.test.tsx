import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "./App";
import { refreshSession } from "./services/api";
import { useAuthStore } from "./stores/authStore";
import { useSystemStore } from "./stores/systemStore";
import type { DashboardSummary, HealthReport, Me } from "./types/api";

const ALL_PERMS = [
  "approval:decide", "audit:read", "brain:read", "brain:write", "budget:manage", "dashboard:read",
  "kill_switch:toggle", "missions:manage", "missions:read", "publishing:manage", "settings:manage", "settings:read",
  "system:read", "users:manage", "users:read",
];

const manager: Me = {
  id: "u1", username: "boss", email: "boss@example.com", full_name: "Boss", is_active: true,
  roles: ["manager"], permissions: ALL_PERMS, last_login_at: null, created_at: "2026-12-05T00:00:00Z", session_id: "s1",
};
const viewer: Me = { ...manager, id: "u2", username: "tamu", full_name: "Tamu", roles: ["viewer"], permissions: ["dashboard:read"] };

const health: HealthReport = {
  status: "ok", app: "AI_COMPANY_OS", version: "0.2.0", environment: "test", phase: 2,
  checked_at: "2026-12-05T10:00:00+08:00",
  components: {
    backend: { name: "Backend API", status: "ok", message: "FastAPI berjalan.", latency_ms: null, details: {} },
    database: { name: "PostgreSQL", status: "ok", message: "Terhubung.", latency_ms: 3, details: {} },
    redis: { name: "Redis", status: "ok", message: "Terhubung.", latency_ms: 1, details: {} },
    ai_provider: { name: "AI Provider", status: "mock", message: "Mock provider.", latency_ms: null, details: {} },
    storage: { name: "Storage", status: "ok", message: "Lokal.", latency_ms: null, details: {} },
    brain: { name: "Brain", status: "ok", message: "Vault siap.", latency_ms: null, details: {} },
  },
};

const summary: DashboardSummary = {
  app: "AI_COMPANY_OS", environment: "test", phase: 2, language: "id", timezone: "Asia/Makassar",
  daily_video_target: 5, max_concurrent_workers: 2, max_concurrent_render_jobs: 1,
  scope: { mission_id: null, mission_name: null, mission_status: null },
  metrics: [
    { key: "missions", label: "Misi Aktif", value: 2, available: true, available_in_phase: null, note: "" },
    { key: "approval_queue", label: "Menunggu Keputusan", value: 0, available: true, available_in_phase: null, note: "" },
    { key: "cost_today", label: "Biaya Hari Ini (USD)", value: 0, available: true, available_in_phase: null, note: "" },
    { key: "future", label: "Fitur Mendatang", value: null, available: false, available_in_phase: 11, note: "" },
  ],
  mission_status_counts: { draft: 1, planning: 0, waiting_approval: 0, running: 1, paused: 0, completed: 0, archived: 0 },
  missions: [],
  kpis: [],
  kill_switch: { active: false, env_forced: false, reason: "", changed_at: null, changed_by: null, stopped_levels: ["R2", "R3", "R4", "R5"] },
  safety: {
    manager_review_required: true, manager_review_locked: true, allow_unapproved_publish: false,
    publishing_enabled: false, auto_upload_after_approval: true, approval_expiry_days: 7,
    kill_switch: false, autonomy_mode: "supervised",
  },
};

type Handler = (init: RequestInit | undefined) => Response | Promise<Response>;
const json = (status: number, body?: unknown) =>
  new Response(body === undefined ? null : JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

function mockBackend(routes: Record<string, Handler>) {
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input).split("?")[0];
    const key = `${init?.method ?? "GET"} ${url}`;
    const handler = routes[key];
    if (!handler) return json(404, { detail: `tidak di-mock: ${key}` });
    return handler(init);
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

const dashboardRoutes: Record<string, Handler> = {
  "GET /api/v1/kill-switch": () => json(200, summary.kill_switch),
  "GET /api/v1/missions": () => json(200, []),
  "GET /api/v1/action-requests": () => json(200, []),
  "GET /api/v1/health": () => json(200, health),
  "GET /api/v1/dashboard/summary": () => json(200, summary),
};

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <AppRoutes />
    </MemoryRouter>,
  );
}

describe("Autentikasi & dashboard", () => {
  beforeEach(() => {
    useAuthStore.setState({ accessToken: null, user: null, status: "anonymous" });
    useSystemStore.setState({ health: null, summary: null, loading: false, error: null, lastUpdated: null });
  });
  afterEach(() => vi.unstubAllGlobals());

  it("user anonim diarahkan ke halaman login", () => {
    mockBackend({});
    renderAt("/");
    expect(screen.getByRole("button", { name: "Masuk" })).toBeInTheDocument();
  });

  it("login berhasil membuka dashboard dengan data backend", async () => {
    const fetchMock = mockBackend({
      ...dashboardRoutes,
      "POST /api/v1/auth/login": () => json(200, { access_token: "tok-1", token_type: "bearer", expires_in: 900, user: manager }),
    });
    renderAt("/");
    await userEvent.type(screen.getByLabelText("Username atau email"), "boss");
    await userEvent.type(screen.getByLabelText("Password"), "Kopi-Pagi-2026!");
    await userEvent.click(screen.getByRole("button", { name: "Masuk" }));

    await waitFor(() => expect(screen.getByTestId("status-ai_provider-badge")).toHaveTextContent("MOCK"));
    expect(screen.getByTestId("safety-review")).toHaveTextContent("AKTIF (terkunci)");
    expect(screen.getByTestId("metric-approval_queue")).toHaveTextContent("0");
    expect(screen.getByTestId("metric-cost_today")).toHaveTextContent("0");
    expect(screen.getByTestId("metric-future")).toHaveTextContent("Tersedia di Phase 11");
    expect(screen.getByTestId("status-count-running")).toHaveTextContent("1");
    expect(screen.getByTestId("dashboard-scope")).toHaveTextContent("Semua Misi");
    expect(screen.getByTestId("user-menu")).toHaveTextContent("Boss");

    const dashboardCall = fetchMock.mock.calls.find(([url]) => String(url).includes("/dashboard/summary"));
    expect((dashboardCall?.[1]?.headers as Record<string, string>).Authorization).toBe("Bearer tok-1");
    // Token hanya di memori, tidak di localStorage
    expect(JSON.stringify(window.localStorage)).not.toContain("tok-1");
  });

  it("login gagal menampilkan pesan dari backend", async () => {
    mockBackend({ "POST /api/v1/auth/login": () => json(401, { detail: "Username/email atau password salah." }) });
    renderAt("/login");
    await userEvent.type(screen.getByLabelText("Username atau email"), "boss");
    await userEvent.type(screen.getByLabelText("Password"), "salah");
    await userEvent.click(screen.getByRole("button", { name: "Masuk" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("password salah");
  });

  it("access token kedaluwarsa diperbarui otomatis lewat refresh", async () => {
    useAuthStore.setState({ accessToken: "lama", user: manager, status: "authenticated" });
    mockBackend({
      "GET /api/v1/health": (init) =>
        (init?.headers as Record<string, string>).Authorization === "Bearer baru" ? json(200, health) : json(401, { detail: "x" }),
      "GET /api/v1/dashboard/summary": (init) =>
        (init?.headers as Record<string, string>).Authorization === "Bearer baru" ? json(200, summary) : json(401, { detail: "x" }),
      "POST /api/v1/auth/refresh": () => json(200, { access_token: "baru", token_type: "bearer", expires_in: 900, user: manager }),
    });
    renderAt("/");
    await waitFor(() => expect(screen.getByTestId("status-database-badge")).toHaveTextContent("OK"));
    expect(useAuthStore.getState().accessToken).toBe("baru");
  });

  it("refresh gagal mengembalikan user ke login", async () => {
    mockBackend({ "POST /api/v1/auth/refresh": () => json(401, { detail: "Sesi tidak valid." }) });
    useAuthStore.setState({ status: "checking" });
    expect(await refreshSession()).toBe(false);
    expect(useAuthStore.getState().status).toBe("anonymous");
  });

  it("viewer tidak melihat menu Users/Audit maupun status sistem detail", async () => {
    useAuthStore.setState({ accessToken: "t", user: viewer, status: "authenticated" });
    const fetchMock = mockBackend(dashboardRoutes);
    renderAt("/");
    await screen.findByTestId("metric-missions");
    expect(screen.queryByTestId("nav-users")).not.toBeInTheDocument();
    expect(screen.queryByTestId("nav-audit")).not.toBeInTheDocument();
    expect(screen.queryByTestId("status-database")).not.toBeInTheDocument();
    expect(fetchMock.mock.calls.some(([url]) => String(url).endsWith("/api/v1/health"))).toBe(false);
  });

  it("viewer yang membuka /audit langsung melihat pesan tanpa izin", () => {
    useAuthStore.setState({ accessToken: "t", user: viewer, status: "authenticated" });
    mockBackend({});
    renderAt("/audit");
    expect(screen.getByRole("alert")).toHaveTextContent("tidak memiliki izin");
  });

  it("semua menu sudah dibangun (Phase 10): tidak ada menu terkunci untuk manager", async () => {
    useAuthStore.setState({ accessToken: "t", user: manager, status: "authenticated" });
    mockBackend(dashboardRoutes);
    renderAt("/");
    await screen.findByTestId("metric-missions");
    expect(screen.getByTestId("nav-integrations").tagName).toBe("A");
    expect(screen.getByTestId("nav-monitoring").tagName).toBe("A");
    expect(document.querySelectorAll('[aria-disabled="true"]')).toHaveLength(0);
    expect(screen.getByTestId("nav-approval").tagName).toBe("A");
    expect(screen.getByTestId("nav-publishing").tagName).toBe("A");
    expect(screen.getByTestId("nav-studio").tagName).toBe("A");
    expect(screen.getByTestId("nav-finance").tagName).toBe("A");
    expect(screen.getByTestId("nav-analytics").tagName).toBe("A");
    expect(screen.getByTestId("nav-library").tagName).toBe("A");
    expect(screen.getByTestId("nav-production").tagName).toBe("A");
    expect(screen.getByTestId("nav-workflow").tagName).toBe("A");
    expect(screen.getByTestId("nav-office").tagName).toBe("A");
    expect(screen.getByTestId("nav-employees").tagName).toBe("A");
    expect(screen.getByTestId("nav-audit").tagName).toBe("A");
    expect(screen.getByTestId("nav-dashboard")).toHaveAttribute("aria-current", "page");
  });

  it("logout memanggil backend dan kembali ke login", async () => {
    useAuthStore.setState({ accessToken: "t", user: manager, status: "authenticated" });
    const fetchMock = mockBackend({ ...dashboardRoutes, "POST /api/v1/auth/logout": () => new Response(null, { status: 204 }) });
    renderAt("/");
    await screen.findByTestId("metric-missions");
    await userEvent.click(screen.getByRole("button", { name: "Keluar" }));
    expect(await screen.findByRole("button", { name: "Masuk" })).toBeInTheDocument();
    expect(fetchMock.mock.calls.some(([url]) => String(url).endsWith("/auth/logout"))).toBe(true);
    expect(useAuthStore.getState().accessToken).toBeNull();
  });

  it("dashboard menampilkan error dan tidak menampilkan status palsu saat backend mati", async () => {
    useAuthStore.setState({ accessToken: "t", user: manager, status: "authenticated" });
    vi.stubGlobal("fetch", vi.fn(async () => {
      throw new TypeError("Failed to fetch");
    }));
    renderAt("/");
    await waitFor(() => expect(screen.getByTestId("overall-status")).toHaveTextContent("Backend tidak dapat dihubungi"));
    expect(screen.queryByTestId("status-database-badge")).not.toBeInTheDocument();
  });
});

describe("Halaman Users & Audit", () => {
  beforeEach(() => useAuthStore.setState({ accessToken: "t", user: manager, status: "authenticated" }));
  afterEach(() => vi.unstubAllGlobals());

  it("manager membuat pengguna baru", async () => {
    const created: unknown[] = [];
    mockBackend({
      "GET /api/v1/users": () => json(200, [{ ...manager, roles: ["manager"] }]),
      "GET /api/v1/roles": () =>
        json(200, [
          { name: "manager", description: "", is_system: true, permissions: ["approval:decide"] },
          { name: "operator", description: "", is_system: true, permissions: ["dashboard:read"] },
        ]),
      "POST /api/v1/users": (init) => {
        created.push(JSON.parse(String(init?.body)));
        return json(201, {});
      },
    });
    renderAt("/users");
    await userEvent.click(await screen.findByRole("button", { name: "Tambah pengguna" }));
    await userEvent.type(screen.getByLabelText("Username"), "asisten");
    await userEvent.type(screen.getByLabelText("Email"), "asisten@example.com");
    await userEvent.type(screen.getByLabelText(/Password awal/), "Bantu-Kerja-2026");
    await userEvent.click(screen.getByRole("button", { name: "Simpan pengguna" }));
    expect(await screen.findByRole("status")).toHaveTextContent("asisten dibuat");
    expect(created[0]).toMatchObject({ username: "asisten", roles: ["operator"] });
  });

  it("audit log menampilkan entri dari backend", async () => {
    mockBackend({
      "GET /api/v1/audit-logs": () =>
        json(200, {
          total: 1, limit: 25, offset: 0,
          items: [{
            id: "a1", created_at: "2026-12-05T10:00:00Z", actor_type: "user", actor_id: "u1", actor_label: "boss",
            action: "auth.login", resource_type: "session", resource_id: "s1", outcome: "success",
            ip_address: "127.0.0.1", request_id: "r1", details: {},
          }],
        }),
    });
    renderAt("/audit");
    const table = await screen.findByTestId("audit-table");
    await waitFor(() => expect(table).toHaveTextContent("auth.login"));
    expect(table).toHaveTextContent("Sukses");
    expect(table).toHaveTextContent("boss");
  });
});
