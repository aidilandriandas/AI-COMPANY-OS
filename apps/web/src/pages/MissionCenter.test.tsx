import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../App";
import { useAuthStore } from "../stores/authStore";
import { useKillSwitchStore } from "../stores/killSwitchStore";
import { useMissionStore } from "../stores/missionStore";
import { useSystemStore } from "../stores/systemStore";
import type {
  ActionRequestRecord,
  DashboardSummary,
  KillSwitch,
  LevelPolicy,
  Me,
  Mission,
  MissionTemplate,
  PolicyView,
} from "../types/api";

const MANAGER_PERMS = [
  "approval:decide", "audit:read", "brain:read", "brain:write", "budget:manage", "dashboard:read",
  "kill_switch:toggle", "missions:manage", "missions:read", "publishing:manage", "settings:manage",
  "settings:read", "system:read", "users:manage", "users:read",
];
const manager: Me = {
  id: "u1", username: "boss", email: "boss@example.com", full_name: "Boss", is_active: true,
  roles: ["manager"], permissions: MANAGER_PERMS, last_login_at: null, created_at: "2026-12-05T00:00:00Z", session_id: "s1",
};
const operator: Me = {
  ...manager, id: "u2", username: "op", full_name: "Op", roles: ["operator"],
  permissions: ["dashboard:read", "system:read", "users:read", "settings:read", "brain:read", "missions:read"],
};

const ksOff: KillSwitch = { active: false, env_forced: false, reason: "", changed_at: null, changed_by: null, stopped_levels: ["R2", "R3", "R4", "R5"] };

const mission: Mission = {
  id: "m1", slug: "sejarah", name: "Konten Sejarah", goal: "Video sejarah akurat.", status: "draft",
  template_key: "content-factory", template_name: "Content Factory", kill_switch: false, kill_switch_reason: "",
  budget_daily: 2, budget_monthly: null, budget_total: null, currency: "USD", brain_path: "01-missions/sejarah/mission.md",
  kpis: [{ id: "k1", name: "Video lolos QC", target_value: 5, unit: "video", period: "daily", current_value: null, measured: false }],
  allowed_actions: ["start", "archive"], pending_requests: 0, created_at: "2026-12-09T01:00:00Z",
  updated_at: "2026-12-09T01:00:00Z", started_at: null, paused_at: null, completed_at: null, archived_at: null,
};

const templates: MissionTemplate[] = [
  {
    key: "content-factory", name: "Content Factory", description: "Video faceless 9:16.", goal_template: "Produksi video tentang <topik>.",
    default_kpis: [{ name: "Video lolos QC", target_value: 5, unit: "video", period: "daily" }],
    departments: [{ name: "Research", roles: ["Trend Researcher"] }], workflow: [], is_builtin: true, version: 1,
  },
  { key: "blank", name: "Blank Mission", description: "Misi kosong.", goal_template: "", default_kpis: [], departments: [], workflow: [], is_builtin: true, version: 1 },
];

function level(code: LevelPolicy["code"], mode: LevelPolicy["effective_mode"], locked = false): LevelPolicy {
  return {
    code, name: code, examples: "", default_mode: mode, global_mode: null, mission_mode: null, effective_mode: mode,
    source: "default", locked, locked_reason: locked ? "Terkunci." : "", stopped_by_kill_switch: code >= "R2",
  };
}
const policy: PolicyView = {
  mission_id: null,
  levels: [level("R0", "auto"), level("R1", "auto"), level("R2", "auto"), level("R3", "approval", true), level("R4", "approval"), level("R5", "approval", true)],
  kill_switch: ksOff,
  mission_kill_switch: null,
};

function summaryFor(missionId: string | null): DashboardSummary {
  return {
    app: "AI_COMPANY_OS", environment: "test", phase: 4, language: "id", timezone: "Asia/Makassar",
    daily_video_target: 5, max_concurrent_workers: 2, max_concurrent_render_jobs: 1,
    scope: { mission_id: missionId, mission_name: missionId ? "Konten Sejarah" : null, mission_status: missionId ? "draft" : null },
    metrics: [{ key: "missions", label: "Misi Aktif", value: 1, available: true, available_in_phase: null, note: "" }],
    mission_status_counts: { draft: 1, planning: 0, waiting_approval: 0, running: 0, paused: 0, completed: 0, archived: 0 },
    missions: [], kpis: [], kill_switch: ksOff,
    safety: {
      manager_review_required: true, manager_review_locked: true, allow_unapproved_publish: false, publishing_enabled: false,
      auto_upload_after_approval: true, approval_expiry_days: 7, kill_switch: false, autonomy_mode: "supervised",
    },
  };
}

type Handler = (init: RequestInit | undefined, url: string) => Response | Promise<Response>;
const json = (status: number, body?: unknown) =>
  new Response(body === undefined ? null : JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

function mockBackend(routes: Record<string, Handler>) {
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const full = String(input);
    const key = `${init?.method ?? "GET"} ${full.split("?")[0]}`;
    const handler = routes[key];
    if (!handler) return json(404, { detail: `tidak di-mock: ${key}` });
    return handler(init, full);
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function baseRoutes(overrides: Record<string, Handler> = {}): Record<string, Handler> {
  return {
    "GET /api/v1/kill-switch": () => json(200, ksOff),
    "GET /api/v1/missions": () => json(200, [mission]),
    "GET /api/v1/mission-templates": () => json(200, templates),
    "GET /api/v1/action-requests": () => json(200, []),
    "GET /api/v1/policy": () => json(200, policy),
    "GET /api/v1/missions/m1/plans": () => json(200, []),
    "GET /api/v1/missions/m1/tasks": () => json(200, []),
    "GET /api/v1/employees": () => json(200, []),
    "GET /api/v1/health": () =>
      json(200, { status: "ok", app: "AI_COMPANY_OS", version: "0.4.0", environment: "test", phase: 4, checked_at: "2026-12-09T00:00:00Z", components: {} }),
    "GET /api/v1/dashboard/summary": (_init, url) => json(200, summaryFor(new URL(url, "http://x").searchParams.get("mission_id"))),
    ...overrides,
  };
}

function renderAt(path: string, user: Me = manager) {
  useAuthStore.setState({ accessToken: "tok", user, status: "authenticated" });
  return render(
    <MemoryRouter initialEntries={[path]}>
      <AppRoutes />
    </MemoryRouter>,
  );
}

describe("Mission Center, Mission Switcher, Policy & Kill Switch", () => {
  beforeEach(() => {
    localStorage.clear();
    useMissionStore.setState({ missions: [], selectedId: null, loaded: false, error: null });
    useKillSwitchStore.setState({ state: null, error: null });
    useSystemStore.setState({ health: null, summary: null, loading: false, error: null, lastUpdated: null });
  });
  afterEach(() => vi.unstubAllGlobals());

  it("Mission Switcher memfilter Executive Dashboard per misi", async () => {
    const fetchMock = mockBackend(baseRoutes());
    renderAt("/");
    expect(await screen.findByTestId("dashboard-scope")).toHaveTextContent("Semua Misi");
    const switcher = screen.getByTestId("mission-switcher");
    await waitFor(() => expect(within(switcher).getByText(/Konten Sejarah/)).toBeInTheDocument());
    await userEvent.selectOptions(switcher, "m1");
    await waitFor(() => expect(screen.getByTestId("dashboard-scope")).toHaveTextContent("Misi: Konten Sejarah"));
    expect(fetchMock.mock.calls.some(([url]) => String(url).includes("/dashboard/summary?mission_id=m1"))).toBe(true);
    expect(localStorage.getItem("aicos.selectedMission")).toBe("m1");
  });

  it("membuat misi dari template mengirim data ke backend", async () => {
    let posted: Record<string, unknown> | null = null;
    mockBackend(
      baseRoutes({
        "GET /api/v1/missions": () => json(200, []),
        "POST /api/v1/missions": (init) => {
          posted = JSON.parse(String(init?.body));
          return json(201, { ...mission, name: posted?.name, brain_note: "created" });
        },
      }),
    );
    renderAt("/missions");
    await userEvent.click(await screen.findByTestId("new-mission"));
    await userEvent.click(await screen.findByTestId("template-content-factory"));
    expect(screen.getByLabelText("Nama misi")).toHaveValue("Content Factory");
    expect(screen.getAllByTestId("kpi-row")).toHaveLength(1);
    // Placeholder <topik> wajib diganti dulu.
    await userEvent.click(screen.getByRole("button", { name: "Buat misi" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("<…>");
    const goal = screen.getByLabelText("Tujuan (bahasa natural)");
    await userEvent.clear(goal);
    await userEvent.type(goal, "Video sejarah Nusantara");
    await userEvent.click(screen.getByRole("button", { name: "Buat misi" }));
    await waitFor(() => expect(posted).not.toBeNull());
    expect(posted).toMatchObject({
      name: "Content Factory",
      goal: "Video sejarah Nusantara",
      template_key: "content-factory",
      kpis: [{ name: "Video lolos QC", target_value: 5, unit: "video", period: "daily" }],
    });
    expect(await screen.findByTestId("mission-detail")).toBeInTheDocument();
    expect(screen.getByText(/Misi dibuat sebagai Draft/)).toBeInTheDocument();
  });

  it("tombol status mengikuti aksi yang diizinkan backend", async () => {
    let action: string | null = null;
    mockBackend(
      baseRoutes({
        "POST /api/v1/missions/m1/status": (init) => {
          action = JSON.parse(String(init?.body)).action;
          return json(200, { ...mission, status: "running", allowed_actions: ["pause", "complete"] });
        },
      }),
    );
    useMissionStore.setState({ selectedId: "m1" });
    renderAt("/missions");
    await userEvent.click(await screen.findByTestId("mission-action-start"));
    await waitFor(() => expect(action).toBe("start"));
    expect(await screen.findByTestId("mission-action-pause")).toBeInTheDocument();
    expect(screen.queryByTestId("mission-action-start")).not.toBeInTheDocument();
    expect(screen.getByText("01-missions/sejarah/mission.md")).toBeInTheDocument();
  });

  it("R3 dan R5 tidak menawarkan mode Otomatis", async () => {
    mockBackend(baseRoutes({ "GET /api/v1/settings": () => json(200, { editable: [], locked: [], environment: [], providers: [] }) }));
    renderAt("/settings");
    for (const code of ["R3", "R5"]) {
      const select = await screen.findByTestId(`policy-${code}-select`);
      expect(within(select).queryByRole("option", { name: "Otomatis" })).not.toBeInTheDocument();
    }
    const r4 = screen.getByTestId("policy-R4-select");
    expect(within(r4).getByRole("option", { name: "Otomatis" })).toBeInTheDocument();
  });

  it("operator hanya melihat: tanpa tombol kelola misi, policy, atau Kill Switch", async () => {
    mockBackend(
      baseRoutes({
        "GET /api/v1/settings": () =>
          json(200, {
            editable: [{
              key: "approval_expiry_days", label: "Masa berlaku approval (hari)", description: "", kind: "int", group: "publishing",
              value: 7, env_value: 7, source: "env", minimum: 1, maximum: 30, nullable: false, permission: "settings:manage", can_edit: false,
            }],
            locked: [], environment: [], providers: [],
          }),
      }),
    );
    useMissionStore.setState({ selectedId: "m1" });
    const { unmount } = renderAt("/missions", operator);
    expect(await screen.findByTestId("mission-detail")).toBeInTheDocument();
    expect(screen.queryByTestId("new-mission")).not.toBeInTheDocument();
    expect(screen.queryByTestId("mission-action-start")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Kill Switch misi/ })).not.toBeInTheDocument();
    unmount();

    renderAt("/settings", operator);
    expect(await screen.findByText("Hanya Manager yang dapat mengubah Kill Switch.")).toBeInTheDocument();
    expect(screen.queryByTestId("policy-R4-select")).not.toBeInTheDocument();
    expect(await screen.findByLabelText("Masa berlaku approval (hari)")).toBeDisabled();
  });

  it("Kill Switch aktif tampil sebagai banner di semua halaman", async () => {
    mockBackend(baseRoutes({ "GET /api/v1/kill-switch": () => json(200, { ...ksOff, active: true, reason: "Darurat" }) }));
    renderAt("/missions");
    expect(await screen.findByTestId("kill-switch-banner")).toHaveTextContent("KILL SWITCH AKTIF");
    expect(screen.getByTestId("kill-switch-banner")).toHaveTextContent("Darurat");
  });

  it("antrean keputusan: R3 tidak bisa di-approve di luar Approval Center", async () => {
    const base: ActionRequestRecord = {
      id: "a1", mission_id: null, mission_name: null, risk_level: "R4", action_type: "email.send", summary: "Kirim email",
      requested_by_type: "agent", requested_by_label: "ai-ceo", status: "pending", policy_reason: "Mode approval.",
      decided_at: null, decision_note: "", created_at: "2026-12-09T01:00:00Z",
    };
    let decided: string | null = null;
    mockBackend(
      baseRoutes({
        "GET /api/v1/action-requests": () => json(200, [base, { ...base, id: "a3", risk_level: "R3", action_type: "youtube.upload" }]),
        "POST /api/v1/action-requests/a1/decision": (init) => {
          decided = JSON.parse(String(init?.body)).decision;
          return json(200, { ...base, status: "approved" });
        },
      }),
    );
    renderAt("/");
    const items = await screen.findAllByTestId("action-request");
    expect(items).toHaveLength(2);
    expect(within(items[1]).queryByRole("button", { name: "Approve" })).not.toBeInTheDocument();
    expect(within(items[1]).getByText(/tidak di-approve di sini/)).toBeInTheDocument();
    expect(within(items[1]).getByRole("link", { name: /Buka Approval Center/ })).toHaveAttribute("href", "/approvals");
    await userEvent.click(within(items[0]).getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(decided).toBe("approve"));
  });
});
