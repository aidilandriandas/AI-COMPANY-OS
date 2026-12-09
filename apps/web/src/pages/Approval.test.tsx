import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../App";
import { useAuthStore } from "../stores/authStore";
import { useKillSwitchStore } from "../stores/killSwitchStore";
import { useMissionStore } from "../stores/missionStore";
import type {
  ContentDetail,
  KillSwitch,
  Me,
  NotificationList,
  PublishingStatus,
  PublishJob,
  ReviewBrief,
  ReviewPackage,
} from "../types/api";

const manager: Me = {
  id: "u1", username: "boss", email: "boss@example.com", full_name: "Boss", is_active: true, roles: ["manager"],
  permissions: ["dashboard:read", "missions:read", "missions:manage", "approval:decide", "publishing:manage", "settings:manage"],
  last_login_at: null, created_at: "2026-12-05T00:00:00Z", session_id: "s1",
};
const viewer: Me = { ...manager, id: "u3", username: "viewer", roles: ["viewer"], permissions: ["dashboard:read", "missions:read"] };
const ksOff: KillSwitch = { active: false, env_forced: false, reason: "", changed_at: null, changed_by: null, stopped_levels: [] };

const version = {
  version: 2, status: "ready_for_review", stage: "metadata", qc_score: 93.5, qc_passed: true, duration_seconds: 48,
  video_sha256: "a".repeat(64), metadata_hash: "b".repeat(64), revision_note: "hook lebih kuat", last_error: "",
  created_at: "2026-12-09T02:00:00Z", completed_at: "2026-12-09T02:02:00Z",
};
const content: ContentDetail = {
  id: "c1", mission_id: "m1", mission_name: "Sejarah Nusantara", title: "Rahasia Candi Borobudur", slug: "borobudur", topic: "Borobudur",
  status: "ready_for_review", platforms: ["youtube_shorts", "tiktok"], current_version: 2, version, stages_done: 9, stages_total: 9,
  thumbnail_asset_id: "a-thumb", video_asset_id: "a-video", preview_asset_id: null, voice_label: "eSpeak NG", voice_mock: false,
  size_bytes: 2_000_000, storage_dir: "storage/videos/sejarah/borobudur/v2", created_by_label: "boss",
  created_at: "2026-12-09T02:00:00Z", updated_at: "2026-12-09T02:02:00Z",
  brief: { title: "Rahasia Candi Borobudur", topic: "Borobudur", angle: "", facts: [] }, brain_path: "", versions: [version], selected_version: 2,
  script: { scenes: [{ index: 1, kind: "hook", headline: "Borobudur", narration: "Tahukah kamu?", claim_keys: [] }], word_count: 60, mock: true },
  voice: { label: "eSpeak NG", mock: false },
  platform_metadata: {
    platforms: {
      youtube_shorts: { label: "YouTube Shorts", title: "Rahasia Candi Borobudur", caption: "Tahukah kamu", hashtags: ["#Shorts"], category: "Education" },
      tiktok: { label: "TikTok", caption: "Fakta Borobudur", hashtags: ["#fyp"], category: "Education" },
    },
    hash: "b".repeat(64), mock: true,
  },
  sources: [], claims: [], quality: null, assets: [], stages: [],
};
const review: ReviewBrief = {
  id: "r1", status: "pending_review", artifact_id: "c1", artifact_title: content.title, mission_id: "m1", mission_name: "Sejarah Nusantara",
  version: 2, qc_score: 93.5, duration_seconds: 48, thumbnail_asset_id: "a-thumb", platforms: ["youtube_shorts", "tiktok"],
  approved_platforms: [], video_sha256: "a".repeat(64), metadata_hash: "b".repeat(64), note: "", marks: [], decided_by_label: "",
  decided_at: null, expires_at: null, invalid_reason: "", created_at: "2026-12-09T02:02:00Z",
};
const review2: ReviewBrief = { ...review, id: "r2", artifact_id: "c2", artifact_title: "Misteri Gunung Padang" };
const CHECKLIST = ["Fakta penting sudah benar", "Hak aset aman"];
const pkg: ReviewPackage = {
  review, content, subtitles_srt: "1\n00:00:00,000 --> 00:00:02,000\nTahukah kamu?\n",
  plan: [
    { platform: "youtube_shorts", label: "YouTube Shorts", mode: "api", adapter: "mock", mock: true, account_label: "MOCK channel", proposed_at: "2026-12-09T10:00:00Z", window: "08:00–21:00", daily_limit: 5, reason: "", hash: "c".repeat(64) },
    { platform: "tiktok", label: "TikTok", mode: "manual", adapter: "manual", mock: false, account_label: "", proposed_at: null, window: "08:00–21:00", daily_limit: 5, reason: "Belum ada akses API resmi — upload manual.", hash: "d".repeat(64) },
  ],
  cost: { total: 0, currency: "USD", runs: 9, providers: ["mock"], voice: "eSpeak NG", note: "Biaya nyata mulai Phase 10." },
  diff: { previous_version: 1, revision_note: "hook lebih kuat", qc_before: 88, qc_after: 93.5, duration_before: 50, duration_after: 48, video_changed: true, scenes: [{ index: 1, before: "Halo semua", after: "Tahukah kamu?" }], metadata_changes: [] },
  metadata_revisions: [{ revision: 1, metadata_hash: "b".repeat(64), edited_by_label: "SEO Writer", by_manager: false, note: "", created_at: "2026-12-09T02:02:00Z" }],
  history: [review], jobs: [], checklist: CHECKLIST,
  integrity: { ok: true, problem: "", video_sha256: "a".repeat(64), metadata_hash: "b".repeat(64) },
  expiry_days: 7, publishing_enabled: true, auto_upload_after_approval: true, kill_switch_active: false,
  queue_position: 1, queue_total: 2, next_review_id: "r2", previous_review_id: null,
};

const job: PublishJob = {
  id: "j1", approval_id: "r1", artifact_id: "c1", artifact_title: content.title, mission_id: "m1", version: 2, platform: "tiktok",
  platform_label: "TikTok", mode: "manual", adapter: "manual", status: "manual_ready", scheduled_at: "2026-12-09T10:00:00Z",
  started_at: null, published_at: null, attempts: 0, max_attempts: 3, external_id: "", external_url: "", is_mock: false, last_error: "",
  video_sha256: "a".repeat(64), metadata_hash: "d".repeat(64), requested_by_label: "boss", expires_at: "2026-12-16T02:00:00Z",
  actions: ["package", "mark_published", "cancel"],
};
const published: PublishJob = {
  ...job, id: "j2", platform: "youtube_shorts", platform_label: "YouTube Shorts", mode: "api", adapter: "mock", status: "published",
  is_mock: true, external_id: "mock-123", external_url: "", published_at: "2026-12-09T10:01:00Z", actions: [],
};
const status: PublishingStatus = {
  publishing_enabled: false, auto_upload_after_approval: true, require_manager_review_before_upload: true, allow_unapproved_publish: false,
  kill_switch_active: false, pending_reviews: 2, jobs: { manual_ready: 1, published: 1 }, queue_backend: "thread", timezone: "Asia/Makassar",
  checklist: CHECKLIST,
  channels: [
    { platform: "youtube_shorts", label: "YouTube Shorts", mode: "manual", adapter: "none", connected: false, mock: false, account_label: "", connected_at: null, connected_by_label: "", daily_limit: 5, window_start: "08:00", window_end: "21:00", default_time: "18:00", visibility: "public", api_adapters: ["mock", "youtube"], oauth_configured: false, manual_reason: "", upload_page: "https://studio.youtube.com" },
    { platform: "tiktok", label: "TikTok", mode: "manual", adapter: "none", connected: false, mock: false, account_label: "", connected_at: null, connected_by_label: "", daily_limit: 5, window_start: "08:00", window_end: "21:00", default_time: "18:00", visibility: "public", api_adapters: ["mock"], oauth_configured: false, manual_reason: "Belum ada akses API resmi — upload manual.", upload_page: "https://www.tiktok.com/upload" },
  ],
};
const notifications: NotificationList = {
  unread: 1,
  items: [{ id: "n1", kind: "review_ready", level: "info", title: "Konten siap direview", message: "Rahasia Candi Borobudur v2", link: "/approvals", read: false, created_at: "2026-12-09T02:02:00Z" }],
};

type Handler = (init: RequestInit | undefined, url: string) => Response | Promise<Response>;
const json = (code: number, body?: unknown) =>
  new Response(body === undefined ? null : JSON.stringify(body), { status: code, headers: { "Content-Type": "application/json" } });
const signed = (id: string) => () => json(200, { url: `/api/v1/media/${id}?sig=1.a`, expires_at: "2026-12-09T03:00:00Z", mime: "video/mp4", name: "x" });

function mockBackend(extra: Record<string, Handler> = {}) {
  const routes: Record<string, Handler> = {
    "GET /api/v1/kill-switch": () => json(200, ksOff),
    "GET /api/v1/missions": () => json(200, []),
    "GET /api/v1/notifications": () => json(200, notifications),
    "GET /api/v1/approvals": () => json(200, [review, review2]),
    "GET /api/v1/approvals/r1": () => json(200, pkg),
    "GET /api/v1/approvals/r2": () => json(200, { ...pkg, review: review2, queue_position: 2, next_review_id: null, previous_review_id: "r1" }),
    "GET /api/v1/content/assets/a-thumb/url": signed("a-thumb"),
    "GET /api/v1/content/assets/a-video/url": signed("a-video"),
    "GET /api/v1/publishing/status": () => json(200, status),
    "GET /api/v1/publishing/jobs": () => json(200, [job, published]),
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

function bodyOf(fetchMock: ReturnType<typeof mockBackend>, method: string, path: string): unknown {
  const call = fetchMock.mock.calls.find(([u, i]) => String(u).split("?")[0] === path && (i as RequestInit | undefined)?.method === method);
  return call ? JSON.parse(String((call[1] as RequestInit).body)) : undefined;
}

function renderAt(path: string, user: Me = manager) {
  useAuthStore.setState({ accessToken: "tok-1", user, status: "authenticated" });
  return render(
    <MemoryRouter initialEntries={[path]}>
      <AppRoutes />
    </MemoryRouter>,
  );
}

describe("Phase 8: Approval Center", () => {
  beforeEach(() => {
    localStorage.clear();
    useMissionStore.setState({ missions: [], selectedId: null, loaded: false, error: null });
    useKillSwitchStore.setState({ state: ksOff, error: null });
  });
  afterEach(() => vi.unstubAllGlobals());

  it("memuat antrean, memilih review pertama, dan menampilkan paket review", async () => {
    mockBackend();
    renderAt("/approvals");
    expect(await screen.findByTestId("review-panel")).toBeInTheDocument();
    expect(screen.getAllByTestId("review-item")).toHaveLength(2);
    expect(screen.getByTestId("batch-nav")).toHaveTextContent("1 dari 2");
    expect(screen.getByLabelText("Review sebelumnya")).toBeDisabled();
    // tab rencana upload menandai MOCK & manual dengan jelas
    await userEvent.click(screen.getByRole("tab", { name: "Rencana upload" }));
    const plan = screen.getByTestId("review-plan");
    expect(plan).toHaveTextContent("Upload otomatis (mock)");
    expect(plan).toHaveTextContent("MOCK");
    expect(plan).toHaveTextContent("Manual Publishing");
    await userEvent.click(screen.getByRole("tab", { name: "Perubahan & riwayat" }));
    expect(screen.getByTestId("review-history")).toHaveTextContent("Perubahan dari v1 → v2");
    await userEvent.click(screen.getByRole("tab", { name: "Naskah & subtitle" }));
    expect(screen.getByTestId("review-srt")).toHaveTextContent("00:00:00,000");
  });

  it("tombol Setujui baru aktif setelah semua checklist dicentang, lalu mengirim platform & checklist", async () => {
    const fetchMock = mockBackend({
      "POST /api/v1/approvals/r1/approve": () => json(200, { ...pkg, review: { ...review, status: "approved", approved_platforms: ["youtube_shorts"], decided_by_label: "boss" } }),
    });
    renderAt("/approvals?review=r1");
    const submit = await screen.findByTestId("submit-approve");
    expect(submit).toBeDisabled();
    const checklist = screen.getByTestId("checklist");
    for (const item of CHECKLIST) await userEvent.click(within(checklist).getByLabelText(item));
    expect(submit).toBeEnabled();
    await userEvent.click(screen.getByRole("checkbox", { name: /TikTok/ }));
    await userEvent.click(submit);
    await waitFor(() => expect(screen.getByText(/Disetujui untuk 1 platform/)).toBeInTheDocument());
    expect(bodyOf(fetchMock, "POST", "/api/v1/approvals/r1/approve")).toEqual({
      platforms: ["youtube_shorts"], checklist: CHECKLIST, schedule_mode: "now", schedule_at: null, note: "",
    });
  });

  it("tolak wajib alasan; minta revisi mengirim catatan lalu pindah ke review berikutnya", async () => {
    const fetchMock = mockBackend({
      "POST /api/v1/approvals/r1/revision": () => json(200, { ...review, status: "revision_requested" }),
    });
    renderAt("/approvals?review=r1");
    await screen.findByTestId("decision-panel");
    await userEvent.click(screen.getByRole("radio", { name: "Tolak" }));
    expect(screen.getByTestId("submit-reject")).toBeDisabled();
    await userEvent.click(screen.getByRole("radio", { name: "Minta revisi" }));
    expect(screen.getByTestId("submit-revision")).toBeDisabled();
    await userEvent.type(screen.getByLabelText("Catatan"), "Subtitle terlalu cepat");
    await userEvent.click(screen.getByTestId("submit-revision"));
    await waitFor(() => expect(screen.getByTestId("batch-nav")).toHaveTextContent("2 dari 2"));
    expect(bodyOf(fetchMock, "POST", "/api/v1/approvals/r1/revision")).toEqual({ note: "Subtitle terlalu cepat", marks: [] });
  });

  it("Manager dapat mengedit metadata per platform (revisi baru)", async () => {
    const fetchMock = mockBackend({ "POST /api/v1/approvals/r1/metadata": () => json(200, pkg) });
    renderAt("/approvals?review=r1");
    await userEvent.click(await screen.findByTestId("edit-metadata-youtube_shorts"));
    const title = screen.getByLabelText("Judul YouTube Shorts");
    await userEvent.clear(title);
    await userEvent.type(title, "Borobudur: 3 Fakta");
    await userEvent.click(screen.getByRole("button", { name: "Simpan revisi metadata" }));
    await screen.findByText("Metadata disimpan sebagai revisi baru.");
    expect(bodyOf(fetchMock, "POST", "/api/v1/approvals/r1/metadata")).toMatchObject({ platform: "youtube_shorts", title: "Borobudur: 3 Fakta", hashtags: ["#Shorts"] });
  });

  it("viewer tanpa approval:decide tidak melihat tombol keputusan", async () => {
    mockBackend();
    renderAt("/approvals?review=r1", viewer);
    await screen.findByTestId("review-panel");
    expect(screen.queryByTestId("decision-panel")).not.toBeInTheDocument();
    expect(screen.getByText(/Hanya akun Manager/)).toBeInTheDocument();
    expect(screen.queryByTestId("edit-metadata-youtube_shorts")).not.toBeInTheDocument();
  });

  it("Kill Switch aktif memblokir tombol Setujui", async () => {
    mockBackend({ "GET /api/v1/approvals/r1": () => json(200, { ...pkg, kill_switch_active: true }) });
    renderAt("/approvals?review=r1");
    await screen.findByText(/Kill Switch aktif/);
    const checklist = screen.getByTestId("checklist");
    for (const item of CHECKLIST) await userEvent.click(within(checklist).getByLabelText(item));
    expect(screen.getByTestId("submit-approve")).toBeDisabled();
  });
});

describe("Phase 8: Publishing Center & notifikasi", () => {
  beforeEach(() => {
    localStorage.clear();
    useMissionStore.setState({ missions: [], selectedId: null, loaded: false, error: null });
    useKillSwitchStore.setState({ state: ksOff, error: null });
  });
  afterEach(() => vi.unstubAllGlobals());

  it("menampilkan status, job (MOCK ditandai), dan paket manual dengan tandai terpublikasi", async () => {
    const fetchMock = mockBackend({
      "GET /api/v1/publishing/jobs/j1/package": () =>
        json(200, {
          job_id: "j1", platform: "tiktok", label: "TikTok", upload_page: "https://www.tiktok.com/upload", title: "", caption: "Fakta Borobudur",
          hashtags: ["#fyp"], video_asset_id: "a-video", thumbnail_asset_id: "a-thumb", video_sha256: "a".repeat(64), approval_valid: true,
          hash_ok: true, expires_at: "2026-12-16T02:00:00Z", suggested_time: "2026-12-09T10:00:00Z",
        }),
      "POST /api/v1/publishing/jobs/j1/mark-published": () => json(200, { ...job, status: "published" }),
    });
    renderAt("/publishing");
    expect(await screen.findByTestId("publishing-status")).toHaveTextContent("PUBLISHING_ENABLED = false");
    const rows = await screen.findAllByTestId("job-row");
    expect(rows).toHaveLength(2);
    expect(rows[1]).toHaveTextContent("MOCK");
    await userEvent.click(within(rows[0]).getByTestId("open-package"));
    const dialog = await screen.findByTestId("manual-package");
    expect(await within(dialog).findByText("Fakta Borobudur")).toBeInTheDocument();
    expect(within(dialog).getByRole("link", { name: /Buka TikTok/ })).toHaveAttribute("href", "https://www.tiktok.com/upload");
    await userEvent.type(within(dialog).getByPlaceholderText("https://…"), "https://www.tiktok.com/@x/video/1");
    await userEvent.click(within(dialog).getByTestId("mark-published"));
    await waitFor(() => expect(screen.queryByTestId("manual-package")).not.toBeInTheDocument());
    expect(bodyOf(fetchMock, "POST", "/api/v1/publishing/jobs/j1/mark-published")).toEqual({ url: "https://www.tiktok.com/@x/video/1" });
  });

  it("tombol OAuth YouTube nonaktif bila backend belum dikonfigurasi; akun MOCK bisa dihubungkan", async () => {
    const fetchMock = mockBackend({
      "POST /api/v1/publishing/channels/youtube_shorts/connect": () => json(200, { channel: { ...status.channels[0], connected: true, mock: true }, authorization_url: null }),
    });
    renderAt("/publishing");
    const yt = await screen.findByTestId("channel-youtube_shorts");
    expect(within(yt).getByTestId("connect-youtube-youtube_shorts")).toBeDisabled();
    await userEvent.click(within(yt).getByTestId("connect-mock-youtube_shorts"));
    await waitFor(() => expect(bodyOf(fetchMock, "POST", "/api/v1/publishing/channels/youtube_shorts/connect")).toEqual({ adapter: "mock" }));
  });

  it("menampilkan hasil OAuth dari query string", async () => {
    mockBackend();
    renderAt("/publishing?oauth=error&message=State%20kedaluwarsa");
    expect(await screen.findByText(/OAuth gagal: State kedaluwarsa/)).toBeInTheDocument();
  });

  it("lonceng notifikasi menampilkan jumlah belum dibaca dan menandai semua dibaca", async () => {
    const fetchMock = mockBackend({ "POST /api/v1/notifications/read": () => json(200, { marked: 1 }) });
    renderAt("/publishing");
    expect(await screen.findByTestId("notification-count")).toHaveTextContent("1");
    await userEvent.click(screen.getByTestId("notification-bell"));
    const panel = screen.getByTestId("notification-panel");
    expect(panel).toHaveTextContent("Konten siap direview");
    await userEvent.click(within(panel).getByRole("button", { name: "Tandai semua dibaca" }));
    await waitFor(() => expect(bodyOf(fetchMock, "POST", "/api/v1/notifications/read")).toEqual({ ids: [] }));
  });
});
