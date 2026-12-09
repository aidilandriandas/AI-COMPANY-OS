import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../App";
import { useAuthStore } from "../stores/authStore";
import { useKillSwitchStore } from "../stores/killSwitchStore";
import { useMissionStore } from "../stores/missionStore";
import type { AnalyticsOverview, AnalyticsReportRecord, KillSwitch, Me } from "../types/api";
import { formatPct } from "./AnalyticsPage";

const manager: Me = {
  id: "u1", username: "boss", email: "boss@example.com", full_name: "Boss", is_active: true, roles: ["manager"],
  permissions: ["dashboard:read", "missions:manage", "missions:read", "brain:read"],
  last_login_at: null, created_at: "2026-12-05T00:00:00Z", session_id: "s1",
};
const viewer: Me = { ...manager, id: "u3", username: "viewer", roles: ["viewer"], permissions: ["dashboard:read", "missions:read"] };
const ksOff: KillSwitch = { active: false, env_forced: false, reason: "", changed_at: null, changed_by: null, stopped_levels: [] };

function overview(days: number): AnalyticsOverview {
  return {
    period: { start: "2026-12-04", end: "2026-12-10", days },
    mission_id: null,
    outputs: { total: 5, by_kind: { video: 3, website: 2 }, by_status: {}, versions: 6, revisions: 1, qc_failed: 1, qc_avg: 88.4 },
    reviews: { decided: 4, approved: 3, revision_requested: 1, rejected: 0, approval_rate: 0.75, revision_rate: 0.25, pending: 1 },
    publishing: {
      platforms: [
        { platform: "youtube_shorts", total: 3, mock: 3, by_status: { published: 3 }, published: 3, failed: 0, manual: 0, success_rate: 1 },
        { platform: "x", total: 2, mock: 0, by_status: { failed: 1, published: 1 }, published: 1, failed: 1, manual: 0, success_rate: 0.5 },
      ],
      published: 4, failed: 1, mock: 3, api_connected: [],
    },
    runs: { by_status: { succeeded: 9, failed: 1 }, succeeded: 9, failed: 1, failure_rate: 0.1, avg_seconds: 3.2 },
    cost: { total: 0, tokens: 1200, calls: 8, mock_calls: 8 },
    series: Array.from({ length: days }, (_, i) => ({
      day: new Date(Date.UTC(2026, 11, 11 - days + i)).toISOString().slice(0, 10),
      outputs: i === days - 1 ? 5 : 0,
      published: i === days - 1 ? 4 : 0,
      failed_runs: 0,
    })),
    by_mission: [{ mission_id: "m1", name: "Blog Kopi", slug: "kopi", status: "running", outputs: 5, published: 4, failed_runs: 1, cost: 0 }],
    external: { connected: false, note: "Statistik platform (views, watch time, klik) belum tersedia." },
    recommendations: [
      { id: "low-qc", severity: "warning", title: "Rata-rata skor QC di bawah ambang 85", detail: "Periksa temuan QC.", evidence: { qc_avg: 80 }, method: "rules-v1" },
      { id: "mock-ai", severity: "info", title: "Semua panggilan AI masih MOCK", detail: "Tetapkan batas.", evidence: { calls: 8 }, method: "rules-v1" },
    ],
    method: "rules-v1",
    method_label: "Aturan deterministik (rules-v1) — bukan LLM",
  };
}

const saved: AnalyticsReportRecord = {
  id: "r1", created_at: "2026-12-09T10:00:00Z", mission_id: null, period_start: "2026-12-04", period_end: "2026-12-10",
  method: "rules-v1", method_label: "Aturan deterministik (rules-v1) — bukan LLM", summary: {},
  recommendations: overview(7).recommendations, brain_path: "05-learnings/analytics/2026-12-10-perusahaan-7h.md", created_by_label: "boss",
};

type Handler = (init: RequestInit | undefined, url: string) => Response | Promise<Response>;
const json = (status: number, body?: unknown) =>
  new Response(body === undefined ? null : JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

function mockBackend(extra: Record<string, Handler> = {}) {
  const routes: Record<string, Handler> = {
    "GET /api/v1/kill-switch": () => json(200, ksOff),
    "GET /api/v1/missions": () => json(200, []),
    "GET /api/v1/analytics/overview": (_i, url) => json(200, overview(Number(new URL(url, "http://x").searchParams.get("days")))),
    "GET /api/v1/analytics/reports": () => json(200, []),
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

describe("Phase 10: Analytics Center", () => {
  beforeEach(() => {
    localStorage.clear();
    useMissionStore.setState({ missions: [], selectedId: null, loaded: false, error: null });
    useKillSwitchStore.setState({ state: null, error: null });
  });
  afterEach(() => vi.unstubAllGlobals());

  it("format persentase", () => {
    expect(formatPct(null)).toBe("—");
    expect(formatPct(0.756)).toBe("76%");
  });

  it("menampilkan metrik nyata, batasan data eksternal, rekomendasi berlabel, dan tabel platform", async () => {
    mockBackend();
    renderAt("/analytics");
    expect(await screen.findByTestId("stat-outputs")).toHaveTextContent("5");
    expect(screen.getByTestId("stat-approval")).toHaveTextContent("75%");
    expect(screen.getByTestId("stat-published")).toHaveTextContent("4");
    expect(screen.getByTestId("external-note")).toHaveTextContent("belum tersedia");
    const recs = screen.getAllByTestId("recommendation");
    expect(recs[0]).toHaveTextContent("Perlu perhatian");
    expect(recs[0]).toHaveTextContent("qc_avg=80");
    expect(screen.getByTestId("recommendations")).toHaveTextContent("bukan LLM");
    const table = screen.getByTestId("platform-table");
    expect(within(table).getAllByRole("row")).toHaveLength(3);
    expect(table).toHaveTextContent("50%");
    expect(screen.getByTestId("runs-failed")).toHaveTextContent("1 (10%)");
    expect(screen.getAllByTestId("daily-chart-bar")).toHaveLength(30);

    await userEvent.click(screen.getByTestId("range-7"));
    await waitFor(() => expect(screen.getAllByTestId("daily-chart-bar")).toHaveLength(7));
    await userEvent.click(screen.getByTestId("series-published"));
    await userEvent.click(screen.getByTestId("daily-chart-toggle"));
    expect(screen.getByTestId("daily-chart-table")).toHaveTextContent("Terpublikasi");
  });

  it("Manager membuat laporan yang disimpan ke Brain; viewer tidak melihat tombolnya", async () => {
    let reports: AnalyticsReportRecord[] = [];
    const fetchMock = mockBackend({
      "GET /api/v1/analytics/reports": () => json(200, reports),
      "POST /api/v1/analytics/reports": () => {
        reports = [saved];
        return json(201, saved);
      },
    });
    renderAt("/analytics");
    await userEvent.click(await screen.findByTestId("create-report"));
    expect(await screen.findByText(/Laporan disimpan ke Brain: 05-learnings\/analytics/)).toBeInTheDocument();
    const post = fetchMock.mock.calls.find(([, init]) => init?.method === "POST");
    expect(JSON.parse(String(post?.[1]?.body))).toEqual({ days: 30, mission_id: null });
    const item = await screen.findByTestId("report-item");
    expect(within(item).getByRole("link", { name: "Buka di Brain" })).toHaveAttribute(
      "href",
      "/brain?path=05-learnings%2Fanalytics%2F2026-12-10-perusahaan-7h.md",
    );
  });

  it("viewer: baca saja", async () => {
    mockBackend();
    renderAt("/analytics", viewer);
    await screen.findByTestId("stat-outputs");
    expect(screen.queryByTestId("create-report")).not.toBeInTheDocument();
  });
});
