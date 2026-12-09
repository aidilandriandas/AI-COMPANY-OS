import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../App";
import { useAuthStore } from "../stores/authStore";
import { useKillSwitchStore } from "../stores/killSwitchStore";
import { useMissionStore } from "../stores/missionStore";
import type { CostRecordRow, EmployeeBudget, FinanceReport, KillSwitch, Me, Mission } from "../types/api";
import { formatTokens, formatUsd } from "./FinancePage";

const manager: Me = {
  id: "u1", username: "boss", email: "boss@example.com", full_name: "Boss", is_active: true, roles: ["manager"],
  permissions: ["dashboard:read", "missions:manage", "missions:read", "budget:manage"],
  last_login_at: null, created_at: "2026-12-05T00:00:00Z", session_id: "s1",
};
const viewer: Me = { ...manager, id: "u3", username: "viewer", roles: ["viewer"], permissions: ["dashboard:read", "missions:read"] };
const ksOff: KillSwitch = { active: false, env_forced: false, reason: "", changed_at: null, changed_by: null, stopped_levels: [] };
const mission: Mission = {
  id: "m1", slug: "kopi", name: "Blog Kopi", goal: "Situs kopi.", status: "running",
  template_key: "website-growth", template_name: "Website + Growth", kill_switch: false, kill_switch_reason: "",
  budget_daily: 2, budget_monthly: null, budget_total: null, currency: "USD", brain_path: "01-missions/kopi/mission.md",
  kpis: [], allowed_actions: [], pending_requests: 0, created_at: "2026-12-09T01:00:00Z", updated_at: "2026-12-09T01:00:00Z",
  started_at: null, paused_at: null, completed_at: null, archived_at: null,
};

const series = Array.from({ length: 30 }, (_, i) => ({
  day: new Date(Date.UTC(2026, 10, 10 + i)).toISOString().slice(0, 10),
  cost: 0,
  tokens: i === 29 ? 4200 : 0,
  calls: i === 29 ? 6 : 0,
}));

const report: FinanceReport = {
  period: "monthly", since: "2026-12-01T00:00:00+08:00", currency: "USD",
  calls: 6, mock_calls: 6, input_tokens: 3000, output_tokens: 1200, total_cost: 0,
  by_mission: [{ key: "m1", label: "Blog Kopi", calls: 6, tokens: 4200, cost: 0, mock: true }],
  by_employee: [{ key: "e1", label: "Rina (Writer)", calls: 4, tokens: 3600, cost: 0, mock: true }],
  by_kind: [
    { key: "llm", label: "llm", calls: 5, tokens: 4200, cost: 0, mock: true },
    { key: "tts", label: "tts", calls: 1, tokens: 0, cost: 0, mock: true },
  ],
  by_provider: [{ key: "mock", label: "mock", calls: 5, tokens: 4200, cost: 0, mock: true }],
  by_output: [],
  series,
  limits: [
    { scope: "mission", label: "Misi Blog Kopi", period: "harian", limit: 2, spent: 1.9, remaining: 0.1, ratio: 0.95, exhausted: false },
  ],
  global_limits: { daily: 5, monthly: null, output: null },
  note: "Semua provider yang aktif saat ini MOCK atau alat lokal gratis — biaya nyata 0.",
};

const records: CostRecordRow[] = [
  {
    id: "r1", created_at: "2026-12-09T02:00:00Z", kind: "llm", provider: "mock", model: "mock-1", purpose: "task_run",
    employee: "Rina", mission_id: "m1", input_tokens: 500, output_tokens: 200, units: 0, unit_label: "", cost: 0, is_mock: true,
  },
  {
    id: "r2", created_at: "2026-12-09T02:01:00Z", kind: "tts", provider: "espeak", model: "", purpose: "voice",
    employee: "", mission_id: "m1", input_tokens: 0, output_tokens: 0, units: 42.5, unit_label: "dtk audio", cost: 0, is_mock: false,
  },
];

const employees: EmployeeBudget[] = [
  {
    id: "e1", name: "Rina", title: "Writer", mission_id: "m1", provider: "mock", model: "mock-1", mock: true,
    budget_daily: null, budget_monthly: 10, spent_today: 0, spent_month: 0,
  },
];

type Handler = (init: RequestInit | undefined, url: string) => Response | Promise<Response>;
const json = (status: number, body?: unknown) =>
  new Response(body === undefined ? null : JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

function mockBackend(extra: Record<string, Handler> = {}) {
  const routes: Record<string, Handler> = {
    "GET /api/v1/kill-switch": () => json(200, ksOff),
    "GET /api/v1/missions": () => json(200, [mission]),
    "GET /api/v1/finance/report": () => json(200, report),
    "GET /api/v1/finance/records": () => json(200, records),
    "GET /api/v1/finance/employees": () => json(200, employees),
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

describe("Phase 10: Finance & Budget", () => {
  beforeEach(() => {
    localStorage.clear();
    useMissionStore.setState({ missions: [], selectedId: null, loaded: false, error: null });
    useKillSwitchStore.setState({ state: null, error: null });
  });
  afterEach(() => vi.unstubAllGlobals());

  it("format angka biaya dan token", () => {
    expect(formatUsd(0)).toBe("$0");
    expect(formatUsd(0.0042)).toBe("$0.0042");
    expect(formatUsd(1234.5)).toBe("$1,234.50");
    expect(formatTokens(4200)).toBe("4.200");
    expect(formatTokens(25_000)).toBe("25 rb");
    expect(formatTokens(2_500_000)).toBe("2.5 jt");
  });

  it("menampilkan total nyata, catatan MOCK, grafik dengan tabel, rincian, dan batas", async () => {
    mockBackend();
    renderAt("/finance");
    expect(await screen.findByTestId("total-cost")).toHaveTextContent("$0");
    expect(screen.getByTestId("total-calls")).toHaveTextContent("6");
    expect(screen.getByTestId("finance-note")).toHaveTextContent("MOCK");
    // token default; rincian per jenis memakai label manusiawi
    expect(within(screen.getByTestId("by-kind")).getByText("LLM")).toBeInTheDocument();
    expect(within(screen.getByTestId("by-employee")).getByText(/Rina \(Writer\)/)).toBeInTheDocument();
    expect(screen.getByTestId("by-output")).toHaveTextContent("Belum ada biaya");
    // meter batas: 95% = hampir habis (teks, bukan warna saja)
    expect(screen.getByTestId("limit-state")).toHaveTextContent("Hampir habis");
    // tampilan tabel grafik harian
    expect(screen.getAllByTestId("daily-chart-bar")).toHaveLength(30);
    await userEvent.click(screen.getByTestId("daily-chart-toggle"));
    const table = screen.getByTestId("daily-chart-table");
    expect(within(table).getAllByRole("row")).toHaveLength(31);
    expect(table).toHaveTextContent("4.200");
    // catatan pemakaian: token untuk LLM, detik audio untuk TTS lokal
    const rows = screen.getAllByTestId("cost-record");
    expect(rows[0]).toHaveTextContent("700 token");
    expect(rows[0]).toHaveTextContent("MOCK");
    expect(rows[1]).toHaveTextContent("42,5 dtk audio");
    expect(rows[1]).not.toHaveTextContent("MOCK");
  });

  it("Manager mengubah batas global; input tidak valid ditolak di klien", async () => {
    const fetchMock = mockBackend({
      "PUT /api/v1/finance/limits/global": () => json(200, { daily: 3, monthly: null, output: 0.5 }),
    });
    renderAt("/finance");
    const daily = await screen.findByTestId("global-limits-daily");
    await waitFor(() => expect(daily).toHaveValue("5"));
    await userEvent.clear(daily);
    await userEvent.type(daily, "-1");
    await userEvent.click(screen.getByTestId("global-limits-save"));
    expect(await screen.findByText(/masukkan angka ≥ 0/)).toBeInTheDocument();
    expect(fetchMock.mock.calls.some(([, init]) => init?.method === "PUT")).toBe(false);

    await userEvent.clear(daily);
    await userEvent.type(daily, "3");
    await userEvent.type(screen.getByTestId("global-limits-output"), "0,5");
    await userEvent.click(screen.getByTestId("global-limits-save"));
    expect(await screen.findByText(/Batas anggaran disimpan/)).toBeInTheDocument();
    const put = fetchMock.mock.calls.find(([, init]) => init?.method === "PUT");
    expect(JSON.parse(String(put?.[1]?.body))).toEqual({ daily: 3, monthly: null, output: 0.5 });
  });

  it("batas misi muncul saat satu misi dipilih; batas employee bisa diubah", async () => {
    localStorage.setItem("aicos.selectedMission", "m1");
    useMissionStore.setState({ selectedId: "m1" });
    const fetchMock = mockBackend({
      "PUT /api/v1/finance/limits/missions/m1": () => json(200, { daily: 4, monthly: null, total: null }),
      "PUT /api/v1/finance/limits/employees/e1": () => json(200, { daily: 1, monthly: 10 }),
    });
    renderAt("/finance");
    const missionDaily = await screen.findByTestId("mission-limits-daily");
    expect(missionDaily).toHaveValue("2");
    await userEvent.clear(missionDaily);
    await userEvent.type(missionDaily, "4");
    await userEvent.click(screen.getByTestId("mission-limits-save"));
    await waitFor(() => expect(fetchMock.mock.calls.some(([url, init]) => String(url).includes("/limits/missions/m1") && init?.method === "PUT")).toBe(true));
    const reportCall = fetchMock.mock.calls.find(([url]) => String(url).includes("/finance/report"));
    expect(String(reportCall?.[0])).toContain("mission_id=m1");

    const row = screen.getByTestId("employee-budget-row");
    expect(row).toHaveTextContent("$0 / ∞");
    expect(row).toHaveTextContent("$0 / $10.00");
    await userEvent.click(screen.getByRole("button", { name: "Ubah batas Rina" }));
    await userEvent.type(screen.getByTestId("employee-limits-daily"), "1");
    await userEvent.click(screen.getByTestId("employee-limits-save"));
    await waitFor(() => {
      const put = fetchMock.mock.calls.find(([url]) => String(url).includes("/limits/employees/e1"));
      expect(JSON.parse(String(put?.[1]?.body))).toEqual({ daily: 1, monthly: 10 });
    });
  });

  it("viewer hanya membaca: tanpa form ubah batas", async () => {
    mockBackend();
    renderAt("/finance", viewer);
    await screen.findByTestId("total-cost");
    expect(screen.queryByTestId("global-limits")).not.toBeInTheDocument();
    expect(screen.getByText(/budget:manage/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Ubah batas Rina" })).not.toBeInTheDocument();
  });
});
