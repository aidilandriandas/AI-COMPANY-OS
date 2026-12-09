import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../App";
import { useAuthStore } from "../stores/authStore";
import { useKillSwitchStore } from "../stores/killSwitchStore";
import { useMissionStore } from "../stores/missionStore";
import type { BackupItem, IntegrationsOverview, KillSwitch, Me, RetentionCandidate, SystemMonitor } from "../types/api";
import { formatBytes } from "./MonitoringPage";

const manager: Me = {
  id: "u1", username: "boss", email: "boss@example.com", full_name: "Boss", is_active: true, roles: ["manager"],
  permissions: ["dashboard:read", "missions:manage", "missions:read", "system:read", "settings:manage"],
  last_login_at: null, created_at: "2026-12-05T00:00:00Z", session_id: "s1",
};
const operator: Me = { ...manager, id: "u2", username: "op", roles: ["operator"], permissions: ["dashboard:read", "missions:read", "system:read"] };
const viewer: Me = { ...manager, id: "u3", username: "viewer", roles: ["viewer"], permissions: ["dashboard:read", "missions:read"] };
const ksOff: KillSwitch = { active: false, env_forced: false, reason: "", changed_at: null, changed_by: null, stopped_levels: [] };
const GB = 1024 ** 3;

const monitor: SystemMonitor = {
  storage: {
    provider: "local", total_bytes: 3 * GB, total_gb: 3,
    categories: [{ name: "videos", bytes: 2.5 * GB, gb: 2.5 }, { name: "temp", bytes: 0.5 * GB, gb: 0.5 }, { name: "audio", bytes: 0, gb: 0 }],
    missions: [{ mission_id: "m1", name: "Sejarah Shorts", slug: "sejarah", status: "running", bytes: 2.5 * GB, gb: 2.5 }],
    vault: { bytes: 5_000_000, git_bytes: 3_000_000, notes_bytes: 2_000_000 }, backups_bytes: 40_000_000,
    disk: { total_gb: 100, free_gb: 12.5 },
    quota: { max_gb: 3.6, max_temp_gb: null, max_mission_gb: 2, warning_free_gb: 20, temp_retention_hours: 24, retention_days: 30 },
    warnings: [
      { level: "warning", message: "Ruang disk tersisa 12.5 GB (batas 20 GB)." },
      { level: "critical", message: "Misi 'Sejarah Shorts' melebihi kuota per misi (2 GB)." },
    ],
  },
  housekeeping: [
    { job: "temp_cleanup", enabled: true, ok: true, message: "3 file temp dihapus (120 byte).", last_run: "2026-12-09T10:00:00Z" },
    { job: "brain_keeper", enabled: true, ok: false, message: "BrainConflict: konflik", last_run: "2026-12-09T10:00:00Z" },
    { job: "daily_standup", enabled: false },
    { job: "backup", enabled: true },
  ],
  housekeeping_interval_seconds: 300,
  backup: { interval_hours: 24, keep: 7, last_success: null },
};

const okBackup: BackupItem = {
  id: "b1", status: "succeeded", trigger: "manual", created_at: "2026-12-09T10:00:00Z", finished_at: "2026-12-09T10:00:05Z",
  file_name: "aicos-backup-20261209T100000Z-abc123.tar.gz", available: true, size_bytes: 20_000_000, sha256: "a".repeat(64),
  method: "pg_dump", rotated: false, error: "", created_by_label: "boss",
};
const candidate: RetentionCandidate = {
  version_id: "v1", artifact: "Video Candi", version: 2, status: "rejected", mission: "Sejarah Shorts",
  storage_dir: "videos/sejarah/candi/v2", bytes: 300_000_000, updated_at: "2026-10-01T00:00:00Z",
};

type Handler = (init: RequestInit | undefined, url: string) => Response | Promise<Response>;
const json = (status: number, body?: unknown) =>
  new Response(body === undefined ? null : JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

function mockBackend(extra: Record<string, Handler> = {}) {
  const routes: Record<string, Handler> = {
    "GET /api/v1/kill-switch": () => json(200, ksOff),
    "GET /api/v1/missions": () => json(200, []),
    "GET /api/v1/system/monitor": () => json(200, monitor),
    "GET /api/v1/system/backups": () => json(200, []),
    "GET /api/v1/system/storage/retention": () => json(200, { days: 30, candidates: [] }),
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

describe("Phase 10: Monitoring & Backup, Integrations & Tools", () => {
  beforeEach(() => {
    localStorage.clear();
    useMissionStore.setState({ missions: [], selectedId: null, loaded: false, error: null });
    useKillSwitchStore.setState({ state: null, error: null });
  });
  afterEach(() => vi.unstubAllGlobals());

  it("format ukuran file", () => {
    expect(formatBytes(512)).toBe("512 B");
    expect(formatBytes(2048)).toBe("2.0 KB");
    expect(formatBytes(5 * 1024 ** 2)).toBe("5.0 MB");
    expect(formatBytes(1.5 * GB)).toBe("1.50 GB");
  });

  it("menampilkan pemakaian, peringatan berlabel (bukan warna saja), kuota, dan status housekeeping", async () => {
    mockBackend();
    renderAt("/monitoring");
    expect(await screen.findByTestId("stat-storage")).toHaveTextContent("3.00 GB");
    expect(screen.getByTestId("stat-disk")).toHaveTextContent("12.5 GB");
    const warnings = screen.getAllByTestId("storage-warning");
    expect(warnings[0]).toHaveTextContent("Peringatan:");
    expect(warnings[1]).toHaveTextContent("Kritis:");
    const meters = within(screen.getByTestId("quotas")).getAllByTestId("limit-state");
    expect(meters[0]).toHaveTextContent("Hampir habis"); // 3 / 3.6 GB = 83%
    expect(meters[1]).toHaveTextContent("Habis"); // misi 2.5 / 2 GB
    expect(within(screen.getByTestId("by-category")).queryByText("audio")).not.toBeInTheDocument(); // folder kosong disembunyikan
    const jobs = screen.getAllByTestId("housekeeping-job");
    expect(jobs[0]).toHaveTextContent("Berhasil");
    expect(jobs[1]).toHaveTextContent("Gagal");
    expect(jobs[2]).toHaveTextContent("Nonaktif");
    expect(jobs[3]).toHaveTextContent("Belum berjalan");
    expect(screen.getByTestId("backup-empty")).toBeInTheDocument();
    expect(screen.getByTestId("backup-schedule")).toHaveTextContent("Otomatis tiap 24 jam");
  });

  it("Manager membuat backup lalu bisa mengunduh; retensi butuh pilihan + konfirmasi", async () => {
    let backups: BackupItem[] = [];
    let candidates = [candidate];
    const fetchMock = mockBackend({
      "GET /api/v1/system/backups": () => json(200, backups),
      "POST /api/v1/system/backups": () => {
        backups = [okBackup];
        return json(201, okBackup);
      },
      "GET /api/v1/system/storage/retention": () => json(200, { days: 30, candidates }),
      "POST /api/v1/system/storage/retention": () => {
        candidates = [];
        return json(200, { deleted: 1, bytes: candidate.bytes });
      },
    });
    const confirm = vi.fn(() => true);
    vi.stubGlobal("confirm", confirm);
    renderAt("/monitoring");
    await userEvent.click(await screen.findByRole("button", { name: "Backup sekarang" }));
    expect(await screen.findByText(/Backup selesai: aicos-backup-/)).toBeInTheDocument();
    expect(within(screen.getByTestId("backup-row")).getByRole("button", { name: "Unduh" })).toBeInTheDocument();

    const remove = screen.getByRole("button", { name: "Hapus 0 versi terpilih" });
    expect(remove).toBeDisabled();
    await userEvent.click(screen.getByLabelText("Pilih Video Candi v2"));
    await userEvent.click(screen.getByRole("button", { name: "Hapus 1 versi terpilih" }));
    expect(confirm).toHaveBeenCalledWith(expect.stringContaining("286.1 MB"));
    expect(await screen.findByText(/1 versi dihapus/)).toBeInTheDocument();
    const post = fetchMock.mock.calls.find(([url, init]) => init?.method === "POST" && String(url).includes("retention"));
    expect(JSON.parse(String(post?.[1]?.body))).toEqual({ version_ids: ["v1"] });
    await waitFor(() => expect(screen.getByTestId("retention-empty")).toBeInTheDocument());
  });

  it("operator hanya melihat: tanpa tombol aksi; viewer tidak punya menu Monitoring", async () => {
    mockBackend({
      "GET /api/v1/system/backups": () => json(200, [okBackup]),
      "GET /api/v1/system/storage/retention": () => json(200, { days: 30, candidates: [candidate] }),
    });
    renderAt("/monitoring", operator);
    await screen.findByTestId("stat-storage");
    expect(screen.queryByRole("button", { name: "Backup sekarang" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Bersihkan temp sekarang" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Unduh" })).not.toBeInTheDocument();
    expect(screen.queryByRole("checkbox")).not.toBeInTheDocument();
    expect(screen.getByTestId("retention-item")).toHaveTextContent("Video Candi");
  });

  it("Integrations & Tools: status nyata berlabel MOCK, registry tool, dan pemegang tool", async () => {
    const overview: IntegrationsOverview = {
      connections: [
        { key: "ai.ai", category: "ai", name: "LLM (teks): mock", state: "mock", mock: true, detail: "Mock provider: tanpa biaya.", configure: "AI_PROVIDER di .env backend", link: "/settings" },
        { key: "publishing.youtube_shorts", category: "publishing", name: "YouTube Shorts", state: "manual", mock: false, detail: "Mode manual.", configure: "Publishing Center → Kanal", link: "/publishing" },
        { key: "system.ffmpeg", category: "system", name: "FFmpeg (render video)", state: "available", mock: false, detail: "/usr/bin/ffmpeg", configure: "FFMPEG_PATH", link: null },
      ],
      tools: [
        { key: "brain.read", name: "Baca Brain", description: "Membaca catatan.", risk_level: "R0", available_phase: 3, employees: 2, missions: ["Sejarah"],
          holders: [{ id: "e1", name: "Sari", title: "Riset", mission: "Sejarah" }, { id: "e2", name: "Arsa", title: "AI CEO", mission: "Eksekutif" }] },
        { key: "web.deploy", name: "Deploy", description: "Deploy situs.", risk_level: "R3", available_phase: 9, employees: 0, missions: [], holders: [] },
        { key: "code.write", name: "Tulis kode", description: "Menulis kode.", risk_level: "R1", available_phase: 11, employees: 0, missions: [], holders: [] },
      ],
    };
    mockBackend({ "GET /api/v1/integrations": () => json(200, overview) });
    renderAt("/integrations", viewer);
    const ai = await screen.findByTestId("connections-ai");
    expect(within(ai).getByTestId("connection-state")).toHaveTextContent("MOCK");
    expect(within(screen.getByTestId("connections-publishing")).getByTestId("connection-state")).toHaveTextContent("Manual");
    expect(within(screen.getByTestId("connections-system")).getByTestId("connection-state")).toHaveTextContent("Tersedia");
    expect(screen.getByTestId("integrations-note")).toHaveTextContent("rahasia tidak pernah dikirim ke browser");
    const rows = screen.getAllByTestId("tool-row");
    expect(rows).toHaveLength(3);
    expect(screen.getAllByTestId("tool-declared-only")).toHaveLength(1);
    expect(rows[2]).toHaveTextContent("belum dieksekusi");
    await userEvent.click(within(rows[0]).getByRole("button", { name: "2 AI Employee" }));
    expect(screen.getByTestId("tool-holders")).toHaveTextContent("Arsa · AI CEO · Eksekutif");
    expect(within(rows[1]).getByText("—")).toBeInTheDocument();
    expect(screen.queryByTestId("nav-monitoring")).not.toBeInTheDocument();
  });
});
