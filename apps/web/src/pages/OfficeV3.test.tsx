import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../App";
import { paletteIndex } from "../components/company/Avatar";
import { seedFromFloor } from "../office/OfficeEditor";
import { stateAt } from "../office/ReplayPanel";
import { useAuthStore } from "../stores/authStore";
import { useKillSwitchStore } from "../stores/killSwitchStore";
import { useMissionStore } from "../stores/missionStore";
import type { KillSwitch, Me, Meeting, OfficeEmployee, OfficeEvent, OfficeLayoutView, OfficeView } from "../types/api";

const manager: Me = {
  id: "u1", username: "boss", email: "boss@example.com", full_name: "Boss", is_active: true, roles: ["manager"],
  permissions: ["dashboard:read", "missions:manage", "missions:read"],
  last_login_at: null, created_at: "2026-12-05T00:00:00Z", session_id: "s1",
};
const viewer: Me = { ...manager, id: "u3", username: "viewer", roles: ["viewer"], permissions: ["dashboard:read", "missions:read"] };
const ksOff: KillSwitch = { active: false, env_forced: false, reason: "", changed_at: null, changed_by: null, stopped_levels: [] };

function emp(id: string, name: string, title: string, extra: Partial<OfficeEmployee> = {}): OfficeEmployee {
  return {
    id, code: `code-${id}`, name, title, status: "idle", status_message: "", executive_role: null, open_tasks: 0,
    current_task: null, provider: "mock", model: "mock-default", provider_mock: true, mission_id: "m1", run_id: null,
    run_status: null, step_index: 0, step_total: 0, current_step: "", last_handoff: "", avatar: null, ...extra,
  };
}

const office: OfficeView = {
  enabled: true, realtime: false, realtime_path: null, max_fps: 30, low_power: false, poll_seconds: 10,
  kill_switch_active: false, generated_at: "2026-12-09T10:00:00Z",
  floors: [
    {
      key: "executive", name: "Lantai Eksekutif", level: 2, mission_id: null, mission_slug: null, mission_status: null,
      kill_switch: false,
      rooms: [{ key: "executive", name: "Executive", department_id: null, employees: [emp("e0", "Arka", "AI CEO", { executive_role: "ceo", mission_id: null })] }],
    },
    {
      key: "kopi", name: "Blog Kopi", level: 1, mission_id: "m1", mission_slug: "kopi", mission_status: "running", kill_switch: false,
      rooms: [
        { key: "riset", name: "Riset", department_id: "d1", employees: [emp("e1", "Sari", "Riset Konten")] },
        { key: "tulis", name: "Penulisan", department_id: "d2", employees: [emp("e2", "Bima", "Penulis")] },
      ],
    },
  ],
};

const done: Meeting = {
  id: "mt1", mission_id: null, agenda: "Rencana konten minggu depan", status: "completed", max_rounds: 1, rounds_done: 1,
  called_by_label: "boss", summary: "Ringkasan tiruan", minutes_path: "07-daily/2026-12-09-rapat-mt1.md",
  decisions_path: "04-decisions/2026-12-09-rapat-mt1.md", tokens: 40, cost: 0, last_error: "",
  created_at: "2026-12-09T10:00:00Z", finished_at: "2026-12-09T10:01:00Z",
  decisions: [
    { text: "Buat tugas tindak lanjut", risk_level: "R1", status: "recorded", action_request_id: null },
    { text: "Publikasikan video besok", risk_level: "R3", status: "waiting_approval", action_request_id: "ar1" },
  ],
  participants: [
    { id: "e1", code: "code-e1", name: "Sari", title: "Riset Konten", provider: "mock", mock: true },
    { id: "e2", code: "code-e2", name: "Bima", title: "Penulis", provider: "mock", mock: true },
  ],
  turns: [
    { round: 1, employee_id: "e1", speaker: "Sari", text: "Pendapat tiruan Sari.", provider: "mock", model: "mock-default", tokens: 10, created_at: null },
    { round: 1, employee_id: "e2", speaker: "Bima", text: "Pendapat tiruan Bima.", provider: "mock", model: "mock-default", tokens: 10, created_at: null },
    { round: 2, employee_id: "e1", speaker: "Sari", text: "Ringkasan rapat.\nUSUL: Buat tugas tindak lanjut", provider: "mock", model: "mock-default", tokens: 20, created_at: null },
  ],
};

function event(i: number, employee: string | null, type: string, message: string): OfficeEvent {
  return {
    id: `ev${i}`, type, level: "info", message, mission_id: "m1", task_id: null, employee_id: employee, run_id: null,
    actor_label: "sistem", data: {}, created_at: new Date(Date.UTC(2026, 11, 9, 8, i)).toISOString(),
  };
}

type Handler = (init: RequestInit | undefined, url: string) => Response | Promise<Response>;
const json = (status: number, body?: unknown) =>
  new Response(body === undefined ? null : JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

function mockBackend(extra: Record<string, Handler> = {}) {
  const routes: Record<string, Handler> = {
    "GET /api/v1/kill-switch": () => json(200, ksOff),
    "GET /api/v1/missions": () => json(200, []),
    "GET /api/v1/office": () => json(200, office),
    "GET /api/v1/events": () => json(200, []),
    "GET /api/v1/office/meetings": () => json(200, []),
    "GET /api/v1/office/meetings/config": () => json(200, { max_rounds: 6, min_participants: 2, max_participants: 8, daily_standup: false }),
    ...extra,
  };
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const full = String(input);
    const handler = routes[`${init?.method ?? "GET"} ${full.split("?")[0]}`];
    return handler ? handler(init, full) : json(404, { detail: "tidak di-mock" });
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function renderAt(path: string, user: Me = manager) {
  useAuthStore.setState({ accessToken: "tok-1", user, status: "authenticated" });
  return render(
    <MemoryRouter initialEntries={[path]}>
      <AppRoutes />
    </MemoryRouter>,
  );
}

describe("Phase 10: AI Office v3", () => {
  beforeEach(() => {
    localStorage.clear();
    useMissionStore.setState({ missions: [], selectedId: null, loaded: false, error: null });
    useKillSwitchStore.setState({ state: null, error: null });
  });
  afterEach(() => vi.unstubAllGlobals());

  it("fungsi murni: avatar pilihan, seed editor, keadaan replay", () => {
    expect(paletteIndex("x", "a3")).toBe(2);
    expect(paletteIndex("x", "a12")).toBe(11);
    expect(paletteIndex("x", "bukan-avatar")).toBe(paletteIndex("x"));
    const seed = seedFromFloor(office.floors[1]);
    expect(seed.rooms.map((r) => r.key)).toEqual(["riset", "tulis"]);
    expect(seed.desks.e2.room).toBe("tulis");
    expect(seed.desks.e2.avatar).toMatch(/^a\d+$/);
    const events = [event(0, "e1", "run.started", "Sari mulai"), event(1, null, "mission.updated", "x"), event(2, "e1", "run.completed", "Sari selesai")];
    expect(stateAt(events, 0).get("e1")?.message).toBe("Sari mulai");
    expect(stateAt(events, 2).get("e1")?.message).toBe("Sari selesai");
    expect(stateAt(events, 2).size).toBe(1);
  });

  it("Manager memanggil rapat: peserta, moderator, ronde dibatasi, transkrip MOCK, keputusan R3 ke Approval Center", async () => {
    let meetings: Meeting[] = [];
    const fetchMock = mockBackend({
      "GET /api/v1/office/meetings": () => json(200, meetings),
      "POST /api/v1/office/meetings": () => {
        meetings = [done];
        return json(201, done);
      },
    });
    renderAt("/office");
    await userEvent.click(await screen.findByTestId("office-tab-meeting"));
    expect(await screen.findByTestId("meeting-empty")).toBeInTheDocument();
    const start = screen.getByRole("button", { name: "Mulai rapat" });
    expect(start).toBeDisabled();
    await userEvent.type(screen.getByLabelText("Agenda rapat"), "Rencana konten minggu depan");
    await userEvent.click(screen.getByLabelText("Undang Sari"));
    expect(start).toBeDisabled(); // minimal 2 peserta
    await userEvent.click(screen.getByLabelText("Undang Bima"));
    expect(within(screen.getByTestId("meeting-candidates")).getByText("moderator")).toBeInTheDocument();
    const rounds = screen.getByLabelText("Jumlah ronde");
    expect(within(rounds).getAllByRole("option")).toHaveLength(6);
    await userEvent.selectOptions(rounds, "1");
    await userEvent.click(start);

    const post = fetchMock.mock.calls.find(([url, init]) => init?.method === "POST" && String(url).includes("/meetings"));
    expect(JSON.parse(String(post?.[1]?.body))).toEqual({ agenda: "Rencana konten minggu depan", participant_ids: ["e1", "e2"], mission_id: null, max_rounds: 1 });
    const detail = await screen.findByTestId("meeting-detail");
    expect(within(detail).getAllByTestId("meeting-turn")).toHaveLength(3);
    expect(within(detail).getByText("Ringkasan moderator")).toBeInTheDocument();
    expect(screen.getByTestId("meeting-mock")).toHaveTextContent("MOCK");
    const decisions = screen.getAllByTestId("meeting-decision");
    expect(decisions[1]).toHaveTextContent("R3");
    expect(within(decisions[1]).getByRole("link", { name: /Menunggu approval Manager/ })).toHaveAttribute("href", "/approvals");
    expect(screen.getByTestId("minutes-link")).toHaveAttribute("href", `/brain?path=${encodeURIComponent(done.minutes_path)}`);
    expect(await screen.findByTestId("meeting-item")).toHaveTextContent("Selesai");
  });

  it("Daily Standup dari data runtime; viewer tidak bisa menjalankan dan tidak melihat Office Editor", async () => {
    mockBackend({
      "GET /api/v1/office/standup": () =>
        json(200, {
          day: "2026-12-09", enabled: false,
          reports: [{ employee_id: "e1", name: "Sari", title: "Riset Konten", mission_id: "m1", yesterday: "Riset kopi", today: "Tulis outline", blockers: "Tidak ada.", brain_path: "07-daily/2026-12-09-standup.md" }],
        }),
    });
    renderAt("/office", viewer);
    await screen.findByTestId("office-tab-standup");
    expect(screen.queryByTestId("office-tab-editor")).not.toBeInTheDocument();
    await userEvent.click(screen.getByTestId("office-tab-standup"));
    expect(await screen.findByTestId("standup-row")).toHaveTextContent("Tulis outline");
    expect(screen.getByTestId("standup-note")).toHaveTextContent("bukan teks LLM");
    expect(screen.getByTestId("standup-note")).toHaveTextContent("OFFICE_DAILY_STANDUP=false");
    expect(screen.queryByRole("button", { name: "Susun standup sekarang" })).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Catatan standup di Brain/ })).toBeInTheDocument();
  });

  it("Office Editor: ganti nama, tambah ruangan, pindah meja (drag & drop), pilih avatar, simpan dengan versi", async () => {
    const empty: OfficeLayoutView = { floor: "m1", rooms: [], desks: {}, version: 0, updated_by_label: "", custom: false, avatars: [] };
    let conflict = false;
    const fetchMock = mockBackend({
      "GET /api/v1/office/layout/m1": () => json(200, empty),
      "PUT /api/v1/office/layout/m1": (init) => {
        if (conflict) return json(409, { detail: "Tata letak sudah diubah orang lain. Muat ulang sebelum menyimpan." });
        const body = JSON.parse(String(init?.body));
        return json(200, { ...empty, ...body, version: 1, custom: true });
      },
    });
    renderAt("/office");
    await userEvent.click(await screen.findByTestId("office-tab-editor"));
    await waitFor(() => expect(screen.getAllByTestId("editor-room")).toHaveLength(2));
    const save = screen.getByRole("button", { name: "Simpan tata letak" });
    expect(save).toBeDisabled();

    const name = screen.getByLabelText("Nama ruangan 1");
    await userEvent.clear(name);
    await userEvent.type(name, "Lab Riset");
    await userEvent.type(screen.getByLabelText("Nama ruangan baru"), "Ruang Santai");
    await userEvent.click(screen.getByRole("button", { name: "Tambah ruangan" }));
    expect(screen.getAllByTestId("editor-room")).toHaveLength(3);

    // drag & drop Bima ke Ruang Santai
    const bima = screen.getAllByTestId("editor-desk").find((d) => d.getAttribute("data-employee-id") === "e2")!;
    const store: Record<string, string> = {};
    const dataTransfer = { setData: (k: string, v: string) => (store[k] = v), getData: (k: string) => store[k] ?? "", effectAllowed: "" };
    fireEvent.dragStart(bima, { dataTransfer });
    const santai = screen.getAllByTestId("editor-room")[2];
    fireEvent.dragOver(santai, { dataTransfer });
    fireEvent.drop(santai, { dataTransfer });
    expect(within(santai).getByText("Bima")).toBeInTheDocument();
    // ruangan yang masih berisi tidak bisa dihapus
    expect(screen.getByRole("button", { name: "Hapus Ruang Santai" })).toBeDisabled();
    await userEvent.selectOptions(screen.getByLabelText("Avatar Sari"), "a5");

    await userEvent.click(save);
    expect(await screen.findByText("Tata letak disimpan (versi 1).")).toBeInTheDocument();
    const put = fetchMock.mock.calls.find(([, init]) => init?.method === "PUT");
    const body = JSON.parse(String(put?.[1]?.body));
    expect(body.base_version).toBe(0);
    expect(body.rooms.map((r: { name: string }) => r.name)).toEqual(["Lab Riset", "Penulisan", "Ruang Santai"]);
    expect(body.desks.e2.room).toBe("ruang-santai");
    expect(body.desks.e1).toEqual({ room: "riset", avatar: "a5" });

    conflict = true;
    await userEvent.type(screen.getByLabelText("Nama ruangan 2"), " 2");
    await userEvent.click(save);
    expect(await screen.findByText(/diubah orang lain/)).toBeInTheDocument();
  });

  it("Replay memutar event log nyata dengan scrubber", async () => {
    const events = [event(0, "e1", "run.started", "Sari mulai riset"), event(1, "e2", "run.started", "Bima mulai menulis"), event(2, "e1", "run.completed", "Sari selesai riset")];
    mockBackend({
      "GET /api/v1/office/replay": () => json(200, { since: "", until: "", total: 3, truncated: false, events }),
    });
    renderAt("/office");
    await userEvent.click(await screen.findByTestId("office-tab-replay"));
    const scrubber = await screen.findByTestId("replay-scrubber");
    expect(screen.getByTestId("replay-clock")).toHaveTextContent("event 1/3");
    expect(screen.getByTestId("replay-state")).toHaveTextContent("Sari mulai riset");
    fireEvent.change(scrubber, { target: { value: "2" } });
    expect(screen.getByTestId("replay-clock")).toHaveTextContent("event 3/3");
    const state = screen.getByTestId("replay-state");
    expect(state).toHaveTextContent("Sari selesai riset");
    expect(state).toHaveTextContent("Bima mulai menulis");
    expect(screen.getAllByTestId("replay-event")[0]).toHaveTextContent("Sari selesai riset");
    expect(screen.getByText(/event log nyata/)).toBeInTheDocument();
  });
});
