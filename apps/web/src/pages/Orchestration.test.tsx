import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../App";
import { bubbleLines, bubbleText } from "../office/OfficeMap";
import { useAuthStore } from "../stores/authStore";
import { useKillSwitchStore } from "../stores/killSwitchStore";
import { useMissionStore } from "../stores/missionStore";
import type { Employee, KillSwitch, Me, Mission, OfficeEmployee, OfficeEvent, OfficeView, QueueStatus, TaskRun, WorkflowView } from "../types/api";

const manager: Me = {
  id: "u1", username: "boss", email: "boss@example.com", full_name: "Boss", is_active: true, roles: ["manager"],
  permissions: ["dashboard:read", "kill_switch:toggle", "missions:manage", "missions:read", "brain:read"],
  last_login_at: null, created_at: "2026-12-05T00:00:00Z", session_id: "s1",
};
const viewer: Me = { ...manager, id: "u3", username: "viewer", roles: ["viewer"], permissions: ["dashboard:read", "missions:read"] };
const ksOff: KillSwitch = { active: false, env_forced: false, reason: "", changed_at: null, changed_by: null, stopped_levels: ["R2", "R3", "R4", "R5"] };
const mission: Mission = {
  id: "m1", slug: "sejarah", name: "Konten Sejarah", goal: "Video sejarah akurat.", status: "running",
  template_key: "content-factory", template_name: "Content Factory", kill_switch: false, kill_switch_reason: "",
  budget_daily: null, budget_monthly: null, budget_total: null, currency: "USD", brain_path: "01-missions/sejarah/mission.md",
  kpis: [], allowed_actions: ["pause", "archive"], pending_requests: 0, created_at: "2026-12-09T01:00:00Z",
  updated_at: "2026-12-09T01:00:00Z", started_at: "2026-12-09T01:00:00Z", paused_at: null, completed_at: null, archived_at: null,
};

function officeEmployee(over: Partial<OfficeEmployee> = {}): OfficeEmployee {
  return {
    id: "e2", code: "sejarah-scriptwriter", name: "Bima", title: "Scriptwriter", status: "working",
    status_message: "Kerjakan tugas: Naskah & hook", executive_role: null, open_tasks: 1, current_task: "Naskah & hook",
    provider: "mock", model: "mock-default", provider_mock: true, mission_id: "m1", run_id: "r1", run_status: "running",
    step_index: 1, step_total: 4, current_step: "Kerjakan tugas", last_handoff: "", ...over,
  };
}

const office: OfficeView = {
  enabled: true, realtime: true, realtime_path: "/api/v1/realtime/ws", max_fps: 30, low_power: false, poll_seconds: 10,
  kill_switch_active: false, generated_at: "2026-12-09T02:00:00Z",
  floors: [
    { key: "sejarah", name: "Konten Sejarah", level: 1, mission_id: "m1", mission_slug: "sejarah", mission_status: "running", kill_switch: false,
      rooms: [{ key: "creative", name: "Creative", department_id: "d1", employees: [
        officeEmployee(),
        officeEmployee({ id: "e3", code: "sejarah-voice", name: "Wira", title: "Voice Artist", status: "waiting", status_message: "Menunggu approval Manager: Voice over", run_status: "waiting_approval", step_index: 0 }),
        officeEmployee({ id: "e4", code: "sejarah-editor", name: "Dimas", title: "Video Editor", status: "error", status_message: "Gagal: Render — provider timeout", run_id: null, run_status: null, step_total: 0, provider: "mock-alt", model: "alt" }),
      ] }] },
  ],
};

function run(over: Partial<TaskRun> = {}): TaskRun {
  return {
    id: "r1", task_id: "t1", task_title: "Naskah & hook", task_stage: "script", risk_level: "R1", mission_id: "m1",
    mission_name: "Konten Sejarah", employee_id: "e2", employee_name: "Bima", employee_title: "Scriptwriter", status: "running",
    step_index: 1, step_total: 4, current_step: "work", attempt: 1, max_attempts: 3, auto_continue: true, provider: "mock",
    model: "mock-default", provider_mock: true, handoff_note: "", last_error: "", action_request_id: null, requested_by_label: "boss",
    queued_at: "2026-12-09T02:00:00Z", started_at: "2026-12-09T02:00:01Z", heartbeat_at: "2026-12-09T02:00:02Z",
    finished_at: null, created_at: "2026-12-09T02:00:00Z", ...over,
  };
}

const queue: QueueStatus = {
  backend: "celery", workers_online: 0, concurrency: 2, broker_queue_length: 1, detail: "Tidak ada worker Celery yang aktif — tugas tetap di antrean sampai worker dijalankan.",
  counts: { running: 1, failed: 1 }, stale_runs: 0, kill_switch_active: false,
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

function baseRoutes(extra: Record<string, Handler> = {}): Record<string, Handler> {
  return {
    "GET /api/v1/kill-switch": () => json(200, ksOff),
    "GET /api/v1/missions": () => json(200, [mission]),
    "GET /api/v1/office": () => json(200, office),
    "GET /api/v1/events": () => json(200, []),
    "GET /api/v1/runs": () => json(200, [run(), run({ id: "r2", task_title: "Render video", status: "failed", last_error: "RuntimeError: provider timeout", attempt: 3, employee_name: "Dimas" })]),
    "GET /api/v1/orchestration/status": () => json(200, queue),
    ...extra,
  };
}

/** WebSocket palsu: merekam pesan yang dikirim dan memungkinkan tes mengirim pesan server. */
class FakeSocket {
  static instances: FakeSocket[] = [];
  static OPEN = 1;
  readyState = 0;
  sent: unknown[] = [];
  onopen: (() => void) | null = null;
  onmessage: ((m: { data: string }) => void) | null = null;
  onclose: ((c: { code: number }) => void) | null = null;
  constructor(public url: string) {
    FakeSocket.instances.push(this);
    setTimeout(() => {
      this.readyState = 1;
      this.onopen?.();
    }, 0);
  }
  send(data: string) {
    this.sent.push(JSON.parse(data));
  }
  close() {
    this.readyState = 3;
  }
  serverSends(data: unknown) {
    this.onmessage?.({ data: JSON.stringify(data) });
  }
  serverCloses(code: number) {
    this.readyState = 3;
    this.onclose?.({ code });
  }
}

function renderAt(path: string, user: Me = manager) {
  useAuthStore.setState({ accessToken: "tok-1", user, status: "authenticated" });
  return render(
    <MemoryRouter initialEntries={[path]}>
      <AppRoutes />
    </MemoryRouter>,
  );
}

describe("Phase 6: AI Office v2, Production Monitor, Workflow Studio", () => {
  beforeEach(() => {
    localStorage.clear();
    FakeSocket.instances = [];
    vi.stubGlobal("WebSocket", FakeSocket);
    useMissionStore.setState({ missions: [], selectedId: null, loaded: false, error: null });
    useKillSwitchStore.setState({ state: null, error: null });
  });
  afterEach(() => vi.unstubAllGlobals());

  it("speech bubble berasal dari status backend, dipotong maksimal dua baris", () => {
    expect(bubbleText(officeEmployee({ status: "idle", run_status: null }))).toBeNull();
    expect(bubbleText(officeEmployee({ status: "disabled" }))).toBeNull();
    expect(bubbleText(officeEmployee())).toBe("Kerjakan tugas: Naskah & hook");
    const lines = bubbleLines("Menulis naskah: Fakta unik piramida dan sejarah panjang kerajaan Majapahit di Jawa Timur");
    expect(lines).toHaveLength(2);
    expect(lines[1].endsWith("…")).toBe(true);
    expect(lines.every((l) => l.length <= 24)).toBe(true);
  });

  it("AI Office: autentikasi WebSocket lewat pesan, status online/offline nyata, Activity Feed & handoff", async () => {
    mockBackend(baseRoutes());
    renderAt("/office");
    const map = await screen.findByTestId("office-map");
    expect(within(map).getAllByTestId("speech-bubble").length).toBeGreaterThanOrEqual(3);
    expect(within(map).getByTestId("icon-waiting")).toBeInTheDocument();
    expect(within(map).getByTestId("icon-error")).toBeInTheDocument();
    expect(within(map).getAllByTestId("provider-label")[0]).toHaveTextContent("MOCK");
    expect(within(map).getAllByTestId("desk-progress").length).toBeGreaterThan(0);

    await waitFor(() => expect(FakeSocket.instances).toHaveLength(1));
    const socket = FakeSocket.instances[0];
    expect(socket.url).toMatch(/^ws:\/\/.*\/api\/v1\/realtime\/ws$/);
    expect(socket.url).not.toContain("tok-1"); // token tidak di URL
    await waitFor(() => expect(socket.sent[0]).toEqual({ type: "auth", token: "tok-1" }));
    expect(screen.getByTestId("realtime-status")).toHaveAttribute("data-status", "connecting");

    act(() => socket.serverSends({ type: "ready", user: "boss", expires_at: new Date(Date.now() + 600_000).toISOString() }));
    await waitFor(() => expect(screen.getByTestId("realtime-status")).toHaveAttribute("data-status", "online"));

    const event: OfficeEvent = {
      id: "ev1", type: "task.handoff", level: "info", message: "Handoff: Bima → Wira (Voice over).", mission_id: "m1",
      task_id: "t2", employee_id: "e3", run_id: "r3", actor_label: "Bima", created_at: "2026-12-09T02:01:00Z",
      data: { from_employee_id: "e2", to_employee_id: "e3" },
    };
    act(() => socket.serverSends({ type: "event", event }));
    const feed = await screen.findByTestId("activity-feed");
    expect(within(feed).getByText("Handoff: Bima → Wira (Voice over).")).toBeInTheDocument();

    act(() => socket.serverCloses(1011));
    await waitFor(() => expect(screen.getByTestId("realtime-status")).toHaveAttribute("data-status", "offline"));
    expect(screen.getByTestId("realtime-status")).toHaveTextContent("reconnect otomatis");
  });

  it("AI Office: Low Power mematikan animasi dan tersimpan sebagai preferensi", async () => {
    mockBackend(baseRoutes());
    renderAt("/office");
    const map = await screen.findByTestId("office-map");
    expect(map.querySelector(".animate-pulse")).not.toBeNull();
    await userEvent.click(screen.getByLabelText("Low Power (tanpa animasi)"));
    await waitFor(() => expect(screen.getByTestId("office-map").querySelector(".animate-pulse")).toBeNull());
    expect(JSON.parse(localStorage.getItem("aicos.office.prefs") ?? "{}").lowPower).toBe(true);
    expect(screen.getByLabelText("Batas FPS animasi")).toBeDisabled();
  });

  it("Talk to Employee: instruksi berisiko ditampilkan sebagai diajukan ke Approval Center", async () => {
    const writer: Employee = {
      id: "e2", code: "sejarah-scriptwriter", name: "Bima", title: "Scriptwriter", mission_id: "m1", mission_slug: "sejarah",
      mission_name: "Konten Sejarah", department_id: "d1", department_name: "Creative", template_key: "scriptwriter", executive_role: null,
      description: "", system_prompt: "", skills: [], tools: [], max_risk_level: "R1", provider: "mock", model: "mock-default",
      provider_state: "MOCK", status: "working", status_message: "Kerjakan tugas: Naskah & hook", brain_path: "02-agents/sejarah-scriptwriter.md",
      brain_note_exists: true, open_tasks: 1, disabled_at: null, created_at: "2026-12-09T01:00:00Z", updated_at: "2026-12-09T01:00:00Z",
    };
    const fetchMock = mockBackend(
      baseRoutes({
        "GET /api/v1/employees/e2": () => json(200, writer),
        "GET /api/v1/tasks": () => json(200, []),
        "GET /api/v1/employees/e2/messages": () => json(200, []),
        "POST /api/v1/employees/e2/messages": () =>
          json(201, {
            instruction: { id: "m1", kind: "instruction", status: "escalated", sender_label: "boss", body: "Upload sekarang", risk_level: "R3", task_id: "t1", action_request_id: "a1", consumed_at: null, created_at: "2026-12-09T02:02:00Z" },
            reply: { id: "m2", kind: "reply", status: "sent", sender_label: "Bima (Scriptwriter)", body: "Instruksi ini termasuk publikasi konten (R3)… masuk Approval Center.", risk_level: "R3", task_id: "t1", action_request_id: "a1", consumed_at: null, created_at: "2026-12-09T02:02:00Z" },
          }),
      }),
    );
    renderAt("/office");
    const avatars = await screen.findAllByTestId("office-avatar");
    await userEvent.click(avatars[0]);
    const panel = await screen.findByTestId("employee-panel");
    const chat = await within(panel).findByTestId("talk-to-employee");
    await userEvent.type(within(chat).getByLabelText("Pesan untuk Bima"), "Upload sekarang");
    await userEvent.click(within(chat).getByRole("button", { name: "Kirim" }));
    expect(await within(chat).findByText(/diajukan ke Approval Center/)).toBeInTheDocument();
    expect(within(chat).getByTestId("chat-reply")).toHaveTextContent("Approval Center");
    const post = fetchMock.mock.calls.find(([url, init]) => String(url).endsWith("/employees/e2/messages") && init?.method === "POST");
    expect(JSON.parse(String(post?.[1]?.body))).toEqual({ body: "Upload sekarang", task_id: null });
  });

  it("Production Monitor: status worker jujur, Retry untuk run gagal, viewer tanpa tombol aksi", async () => {
    const fetchMock = mockBackend(
      baseRoutes({
        "POST /api/v1/runs/r2/retry": () => json(200, { ...run({ id: "r2", status: "queued" }), steps: [] }),
      }),
    );
    const { unmount } = renderAt("/production");
    expect(await screen.findByTestId("worker-status")).toHaveTextContent("0 worker aktif");
    expect(screen.getByTestId("queue-status")).toHaveTextContent("uv run celery -A workers.celery_app worker");
    const rows = await screen.findAllByTestId("run-row");
    expect(rows).toHaveLength(2);
    await userEvent.click(within(rows[1]).getByRole("button", { name: "Retry Render video" }));
    await waitFor(() => expect(fetchMock.mock.calls.some(([url, init]) => String(url).endsWith("/runs/r2/retry") && init?.method === "POST")).toBe(true));
    expect(within(rows[0]).getByRole("button", { name: "Jeda Naskah & hook" })).toBeInTheDocument();
    unmount();

    renderAt("/production", viewer);
    const viewerRows = await screen.findAllByTestId("run-row");
    expect(within(viewerRows[1]).queryByRole("button", { name: /Retry/ })).toBeNull();
  });

  it("Production Monitor: angka antrean bisa diklik & ?run=<id> membuka detail run", async () => {
    const fetchMock = mockBackend(
      baseRoutes({
        "GET /api/v1/runs/r1": () => json(200, { ...run(), steps: [] }),
      }),
    );
    renderAt("/production?run=r1");
    expect(await screen.findByTestId("run-detail")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Tutup detail run" }));
    await waitFor(() => expect(screen.queryByTestId("run-detail")).toBeNull());

    await userEvent.click(await screen.findByTitle("Tampilkan run berstatus Selesai"));
    await waitFor(() =>
      expect(fetchMock.mock.calls.some(([url]) => String(url).includes("/api/v1/runs?") && String(url).includes("status=succeeded"))).toBe(true),
    );
    expect(screen.getByRole("tab", { name: "Selesai" })).toHaveAttribute("aria-selected", "true");
  });

  it("Workflow Studio: risiko di bawah batas & hapus tahap wajib dinonaktifkan; simpan mengirim versi", async () => {
    const workflow: WorkflowView = {
      mission_id: "m1", mission_name: "Konten Sejarah", mission_status: "running", version: 1,
      stages: [
        { key: "script", name: "Naskah & hook", roles: ["scriptwriter"], risk_level: "R1", note: "", max_attempts: 3, steps: ["context", "work", "review", "handoff"] },
        { key: "review", name: "Review & approval Manager", roles: [], risk_level: "R3", note: "Wajib", max_attempts: 3, steps: ["context", "work", "review", "handoff"] },
      ],
      defaults: [
        { key: "script", name: "Naskah & hook", roles: ["scriptwriter"], risk_level: "R1", note: "", max_attempts: 3, steps: ["context", "work", "review", "handoff"] },
        { key: "review", name: "Review & approval Manager", roles: [], risk_level: "R3", note: "Wajib", max_attempts: 3, steps: ["context", "work", "review", "handoff"] },
      ],
      locked: { review: "R3" }, roles: ["scriptwriter", "hook-specialist"],
      step_library: [
        { key: "context", name: "Baca konteks Brain", kind: "context", purpose: "context" },
        { key: "work", name: "Kerjakan tugas", kind: "llm", purpose: "work" },
        { key: "review", name: "Cek mandiri", kind: "llm", purpose: "review" },
        { key: "handoff", name: "Tulis handoff note", kind: "handoff", purpose: "handoff" },
      ],
      max_attempts_limit: 5,
    };
    const fetchMock = mockBackend(
      baseRoutes({
        "GET /api/v1/missions/m1/workflow": () => json(200, workflow),
        "PUT /api/v1/missions/m1/workflow": (init) => json(200, { ...workflow, version: 2, stages: JSON.parse(String(init?.body)).stages }),
      }),
    );
    useMissionStore.setState({ missions: [mission], selectedId: "m1", loaded: true, error: null });
    renderAt("/workflow");
    const stages = await screen.findAllByTestId("workflow-stage");
    expect(stages).toHaveLength(2);
    const reviewRisk = within(stages[1]).getByLabelText("Risiko tahap Review & approval Manager");
    expect(within(reviewRisk).getByRole("option", { name: /R1/ })).toBeDisabled();
    expect(within(stages[1]).getByRole("button", { name: "Hapus tahap Review & approval Manager" })).toBeDisabled();
    expect(within(stages[0]).getByLabelText("Langkah Baca konteks Brain di Naskah & hook")).toBeDisabled();

    await userEvent.click(within(stages[0]).getByLabelText("Peran hook-specialist di Naskah & hook"));
    await userEvent.click(within(stages[0]).getByLabelText("Langkah Cek mandiri di Naskah & hook"));
    await userEvent.click(screen.getByRole("button", { name: "Simpan workflow" }));
    expect(await screen.findByText(/Workflow disimpan \(versi 2\)/)).toBeInTheDocument();
    const put = fetchMock.mock.calls.find(([, init]) => init?.method === "PUT");
    const body = JSON.parse(String(put?.[1]?.body));
    expect(body.base_version).toBe(1);
    expect(body.stages[0].roles).toEqual(["scriptwriter", "hook-specialist"]);
    expect(body.stages[0].steps).toEqual(["context", "work", "handoff"]);
  });
});
