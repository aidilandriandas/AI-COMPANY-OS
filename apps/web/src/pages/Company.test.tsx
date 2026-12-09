import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../App";
import { useAuthStore } from "../stores/authStore";
import { useKillSwitchStore } from "../stores/killSwitchStore";
import { useMissionStore } from "../stores/missionStore";
import type { Employee, KillSwitch, Me, Mission, MissionPlan, OfficeView, Task } from "../types/api";

const MANAGER_PERMS = ["dashboard:read", "kill_switch:toggle", "missions:manage", "missions:read", "settings:read", "brain:read"];
const manager: Me = {
  id: "u1", username: "boss", email: "boss@example.com", full_name: "Boss", is_active: true, roles: ["manager"],
  permissions: MANAGER_PERMS, last_login_at: null, created_at: "2026-12-05T00:00:00Z", session_id: "s1",
};
const viewer: Me = { ...manager, id: "u3", username: "viewer", roles: ["viewer"], permissions: ["dashboard:read", "missions:read"] };
const ksOff: KillSwitch = { active: false, env_forced: false, reason: "", changed_at: null, changed_by: null, stopped_levels: ["R2", "R3", "R4", "R5"] };

const mission: Mission = {
  id: "m1", slug: "sejarah", name: "Konten Sejarah", goal: "Video sejarah akurat.", status: "draft",
  template_key: "content-factory", template_name: "Content Factory", kill_switch: false, kill_switch_reason: "",
  budget_daily: null, budget_monthly: null, budget_total: null, currency: "USD", brain_path: "01-missions/sejarah/mission.md",
  kpis: [], allowed_actions: ["start", "archive"], pending_requests: 0, created_at: "2026-12-09T01:00:00Z",
  updated_at: "2026-12-09T01:00:00Z", started_at: null, paused_at: null, completed_at: null, archived_at: null,
};

function employee(over: Partial<Employee> = {}): Employee {
  return {
    id: "e1", code: "ai-ceo", name: "Arsa", title: "AI CEO", mission_id: null, mission_slug: null, mission_name: null,
    department_id: "d0", department_name: "Executive", template_key: "ai-ceo", executive_role: "ceo", description: "Strategi.",
    system_prompt: "Kamu adalah AI CEO.", skills: ["strategi"], tools: ["brain.read"], max_risk_level: "R1", provider: "mock",
    model: "mock-default", provider_state: "MOCK", status: "idle", status_message: "", brain_path: "02-agents/ai-ceo.md",
    brain_note_exists: false, open_tasks: 0, disabled_at: null, created_at: "2026-12-09T00:00:00Z", updated_at: "2026-12-09T00:00:00Z",
    ...over,
  };
}
const ceo = employee();
const writer = employee({
  id: "e2", code: "sejarah-scriptwriter", name: "Bima", title: "Scriptwriter", mission_id: "m1", mission_slug: "sejarah",
  mission_name: "Konten Sejarah", department_name: "Creative", template_key: "scriptwriter", executive_role: null, open_tasks: 1,
  brain_note_exists: true, brain_path: "02-agents/sejarah-scriptwriter.md",
});

const task: Task = {
  id: "t1", mission_id: "m1", title: "Tulis naskah", description: "", status: "assigned", priority: 2, risk_level: "R1",
  stage: "script", assignee_id: "e2", assignee_name: "Bima", assignee_title: "Scriptwriter", created_by_type: "agent",
  created_by_label: "AI CEO", brain_path: "01-missions/sejarah/tasks/abc.md", created_at: "2026-12-09T00:00:00Z",
  updated_at: "2026-12-09T00:00:00Z", completed_at: null,
};

const office: OfficeView = {
  enabled: true, realtime: false, realtime_path: null, max_fps: 30, low_power: false, poll_seconds: 10, kill_switch_active: false, generated_at: "2026-12-09T02:00:00Z",
  floors: [
    { key: "executive", name: "Lantai Eksekutif", level: 2, mission_id: null, mission_slug: null, mission_status: null, kill_switch: false,
      rooms: [{ key: "executive", name: "Executive", department_id: null, employees: [
        { id: "e1", code: "ai-ceo", name: "Arsa", title: "AI CEO", status: "idle", status_message: "", executive_role: "ceo", open_tasks: 0, current_task: null, provider: "mock", model: "mock-default", provider_mock: true, mission_id: null, run_id: null, run_status: null, step_index: 0, step_total: 0, current_step: "", last_handoff: "" },
      ] }] },
    { key: "sejarah", name: "Konten Sejarah", level: 1, mission_id: "m1", mission_slug: "sejarah", mission_status: "running", kill_switch: false,
      rooms: [{ key: "creative", name: "Creative", department_id: "d1", employees: [
        { id: "e2", code: "sejarah-scriptwriter", name: "Bima", title: "Scriptwriter", status: "idle", status_message: "", executive_role: null, open_tasks: 1, current_task: "Tulis naskah", provider: "mock", model: "mock-default", provider_mock: true, mission_id: "m1", run_id: null, run_status: null, step_index: 0, step_total: 0, current_step: "", last_handoff: "" },
      ] }] },
  ],
};

const plan: MissionPlan = {
  id: "p1", mission_id: "m1", version: 1, status: "proposed", summary: "[MOCK] Rencana AI CEO untuk 'Konten Sejarah'.",
  author_label: "AI CEO", provider: "mock", model: "mock-planner-v1", is_mock: true, context_snapshot_id: "c1", edited: false,
  decided_at: null, decision_note: "", created_at: "2026-12-09T00:00:00Z", updated_at: "2026-12-09T00:00:00Z",
  plan: {
    mock: true, basis: "template", provider: "mock", model: "mock-planner-v1", summary: "", goal: "", template: "content-factory",
    departments: [{ name: "Creative", employees: [{ template_key: "scriptwriter", title: "Scriptwriter", max_risk_level: "R1" }] }],
    workflow: [
      { key: "script", name: "Naskah & hook", roles: ["scriptwriter"], risk_level: "R1", note: "" },
      { key: "review", name: "Review & approval Manager", roles: [], risk_level: "R3", note: "Wajib — tidak dapat dilewati." },
    ],
    tools: ["brain.read"], estimated_cost: { currency: "USD", per_day: 0, per_month: 0, basis: "MOCK: tanpa biaya." },
    risks: ["Planner masih MOCK (tanpa LLM)."], approvals_required: [{ stage: "review", name: "Review & approval Manager", risk_level: "R3", mode: "approval" }],
    initial_tasks: [{ title: "Naskah & hook", role: "scriptwriter", stage: "script", risk_level: "R1", priority: 2, description: "" }],
    context: { snapshot_id: "c1", notes: ["01-missions/sejarah/mission.md"], tokens: 120 },
  },
};

type Handler = (init: RequestInit | undefined, url: string) => Response | Promise<Response>;
const json = (status: number, body?: unknown) =>
  new Response(body === undefined ? null : JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

function mockBackend(routes: Record<string, Handler>) {
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const full = String(input);
    const handler = routes[`${init?.method ?? "GET"} ${full.split("?")[0]}`];
    return handler ? handler(init, full) : json(404, { detail: "tidak di-mock" });
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function routes(extra: Record<string, Handler> = {}): Record<string, Handler> {
  return {
    "GET /api/v1/kill-switch": () => json(200, ksOff),
    "GET /api/v1/missions": () => json(200, [mission]),
    "GET /api/v1/missions/m1": () => json(200, mission),
    "GET /api/v1/mission-templates": () => json(200, []),
    "GET /api/v1/action-requests": () => json(200, []),
    "GET /api/v1/policy": () => json(200, { mission_id: "m1", levels: [], kill_switch: ksOff, mission_kill_switch: false }),
    "GET /api/v1/office": () => json(200, office),
    "GET /api/v1/employees": () => json(200, [ceo, writer]),
    "GET /api/v1/employees/e2": () => json(200, writer),
    "GET /api/v1/employees/e1": () => json(200, ceo),
    "GET /api/v1/tasks": () => json(200, [task]),
    "GET /api/v1/missions/m1/tasks": () => json(200, [task]),
    "GET /api/v1/missions/m1/plans": () => json(200, []),
    "GET /api/v1/runs": () => json(200, []),
    "GET /api/v1/events": () => json(200, []),
    "GET /api/v1/employees/e1/messages": () => json(200, []),
    "GET /api/v1/employees/e2/messages": () => json(200, []),
    ...extra,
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

describe("Phase 5: AI Office, Employee Center, Mission Builder", () => {
  beforeEach(() => {
    localStorage.clear();
    useMissionStore.setState({ missions: [], selectedId: null, loaded: false, error: null });
    useKillSwitchStore.setState({ state: null, error: null });
  });
  afterEach(() => vi.unstubAllGlobals());

  it("AI Office menggambar lantai & ruangan dari data dan membuka panel saat avatar diklik", async () => {
    mockBackend(routes());
    renderAt("/office");
    const floors = await screen.findAllByTestId("office-floor");
    expect(floors).toHaveLength(2);
    expect(floors[0]).toHaveTextContent("Lt. 2");
    expect(screen.getAllByTestId("office-room")).toHaveLength(2);
    expect(screen.getByTestId("office-meta")).toHaveTextContent("2 AI Employee");
    await userEvent.click(screen.getByRole("button", { name: /Bima, Scriptwriter, status Siaga, tugas: Tulis naskah/ }));
    const panel = await screen.findByTestId("employee-panel");
    expect(await within(panel).findByTestId("employee-name")).toHaveTextContent("Bima");
    expect(within(panel).getByTestId("mock-badge")).toBeInTheDocument();
    expect(await within(panel).findByTestId("employee-tasks")).toHaveTextContent("Tulis naskah");
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByTestId("employee-panel")).not.toBeInTheDocument();
  });

  it("List View menampilkan semua employee dengan status nyata", async () => {
    mockBackend(routes());
    renderAt("/office");
    await screen.findAllByTestId("office-floor");
    await userEvent.click(screen.getByRole("tab", { name: "Daftar" }));
    const table = screen.getByTestId("office-list");
    expect(within(table).getAllByRole("row")).toHaveLength(3);
    expect(table).toHaveTextContent("Tulis naskah");
    expect(within(table).getAllByTestId("employee-status")[0]).toHaveTextContent("Siaga");
  });

  it("Kill Switch di AI Office meminta konfirmasi dan alasan", async () => {
    const fetchMock = mockBackend(routes({ "POST /api/v1/kill-switch": () => json(200, { ...ksOff, active: true, reason: "darurat" }) }));
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
    renderAt("/office");
    const button = await screen.findByRole("button", { name: "■ Kill Switch" });
    expect(button).toBeDisabled();
    await userEvent.type(screen.getByLabelText("Alasan Kill Switch"), "darurat");
    await userEvent.click(button);
    expect(confirm).toHaveBeenCalled();
    expect(fetchMock.mock.calls.some(([, init]) => init?.method === "POST")).toBe(false);
    confirm.mockReturnValue(true);
    await userEvent.click(button);
    await waitFor(() => expect(fetchMock.mock.calls.some(([url, init]) => String(url).endsWith("/kill-switch") && init?.method === "POST")).toBe(true));
    confirm.mockRestore();
  });

  it("Employee Center: viewer melihat daftar tanpa tombol kelola", async () => {
    mockBackend(routes());
    renderAt("/employees", viewer);
    const cards = await screen.findAllByTestId("employee-card");
    expect(cards).toHaveLength(2);
    expect(screen.getByText("Executive Layer")).toBeInTheDocument();
    expect(screen.queryByTestId("hire-form")).not.toBeInTheDocument();
    await userEvent.click(cards[0]);
    const panel = await screen.findByTestId("employee-panel");
    await within(panel).findByTestId("employee-name");
    expect(within(panel).queryByRole("button", { name: "Ubah profil" })).not.toBeInTheDocument();
    expect(within(panel).queryByRole("button", { name: "Buat catatan Brain" })).not.toBeInTheDocument();
  });

  it("Executive tidak punya tombol nonaktifkan; employee misi punya", async () => {
    mockBackend(routes());
    renderAt("/employees");
    const cards = await screen.findAllByTestId("employee-card");
    await userEvent.click(cards[0]);
    let panel = await screen.findByTestId("employee-panel");
    await within(panel).findByTestId("employee-name");
    expect(within(panel).queryByRole("button", { name: "Nonaktifkan" })).not.toBeInTheDocument();
    expect(within(panel).getByRole("button", { name: "Buat catatan Brain" })).toBeInTheDocument();
    await userEvent.click(within(panel).getByRole("button", { name: "Tutup panel" }));
    await userEvent.click(cards[1]);
    panel = await screen.findByTestId("employee-panel");
    await within(panel).findByText("Bima");
    expect(within(panel).getByRole("button", { name: "Nonaktifkan" })).toBeInTheDocument();
  });

  it("Mission Builder: AI CEO (MOCK) menyusun rencana lalu Manager approve", async () => {
    let plans: MissionPlan[] = [];
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(true);
    const fetchMock = mockBackend(
      routes({
        "GET /api/v1/missions/m1/plans": () => json(200, plans),
        "POST /api/v1/missions/m1/plans": () => {
          plans = [plan];
          return json(201, plan);
        },
        "POST /api/v1/plans/p1/approve": () => {
          plans = [{ ...plan, status: "approved", decided_at: "2026-12-09T03:00:00Z" }];
          return json(200, { plan: plans[0], hired: [writer], tasks_created: 1, mission_status: "running" });
        },
      }),
    );
    localStorage.setItem("aicos.selectedMission", "m1");
    useMissionStore.setState({ selectedId: "m1" });
    renderAt("/missions");
    await userEvent.click(await screen.findByTestId("generate-plan"));
    const view = await screen.findByTestId("mission-plan");
    expect(within(view).getByTestId("mock-badge")).toHaveTextContent("MOCK PLANNER");
    expect(view).toHaveTextContent("Review & approval Manager");
    expect(view).toHaveTextContent("Menunggu keputusan");
    await userEvent.click(screen.getByTestId("approve-plan"));
    expect(confirm).toHaveBeenCalled();
    expect(await screen.findByText(/1 AI Employee direkrut, 1 tugas dibuat/)).toBeInTheDocument();
    expect(fetchMock.mock.calls.some(([url, init]) => String(url).endsWith("/plans/p1/approve") && init?.method === "POST")).toBe(true);
    confirm.mockRestore();
  });
});
