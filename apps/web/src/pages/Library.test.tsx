import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../App";
import { useAuthStore } from "../stores/authStore";
import { useKillSwitchStore } from "../stores/killSwitchStore";
import { useMissionStore } from "../stores/missionStore";
import type { ContentDetail, ContentSummary, ContentTools, KillSwitch, Me, Mission } from "../types/api";

const manager: Me = {
  id: "u1", username: "boss", email: "boss@example.com", full_name: "Boss", is_active: true, roles: ["manager"],
  permissions: ["dashboard:read", "missions:manage", "missions:read", "brain:read"],
  last_login_at: null, created_at: "2026-12-05T00:00:00Z", session_id: "s1",
};
const viewer: Me = { ...manager, id: "u3", username: "viewer", roles: ["viewer"], permissions: ["dashboard:read", "missions:read"] };
const ksOff: KillSwitch = { active: false, env_forced: false, reason: "", changed_at: null, changed_by: null, stopped_levels: [] };
const mission: Mission = {
  id: "m1", slug: "sejarah", name: "Sejarah Nusantara", goal: "Video sejarah.", status: "running",
  template_key: "content-factory", template_name: "Content Factory", kill_switch: false, kill_switch_reason: "",
  budget_daily: null, budget_monthly: null, budget_total: null, currency: "USD", brain_path: "01-missions/sejarah/mission.md",
  kpis: [], allowed_actions: [], pending_requests: 0, created_at: "2026-12-09T01:00:00Z", updated_at: "2026-12-09T01:00:00Z",
  started_at: null, paused_at: null, completed_at: null, archived_at: null,
};
const tools: ContentTools = {
  ffmpeg: { available: true, version: "ffmpeg version 6.1.1 Copyright" },
  tts: { provider: "espeak", label: "eSpeak NG (lokal, gratis)", mock: false, detail: "suara 'id'" },
  script_writer: { name: "mock-template-v1", mock: true },
  metadata_writer: { name: "mock-seo-v1", mock: true },
  search: { provider: "mock", mock: true },
  visuals: { name: "Pillow", mock: false },
  render_preset: "veryfast",
  storage_videos_bytes: 5_200_000,
  storage_videos_path: "storage/videos",
  platforms: { youtube_shorts: "YouTube Shorts" },
};
const version = {
  version: 1, status: "ready_for_review", stage: "metadata", qc_score: 95.0, qc_passed: true, duration_seconds: 48.0,
  video_sha256: "a".repeat(64), metadata_hash: "b".repeat(64), revision_note: "", last_error: "",
  created_at: "2026-12-09T02:00:00Z", completed_at: "2026-12-09T02:02:00Z",
};
const ready: ContentSummary = {
  id: "c1", mission_id: "m1", mission_name: "Sejarah Nusantara", title: "Rahasia Candi Borobudur", slug: "rahasia-candi-borobudur",
  topic: "Candi Borobudur", status: "ready_for_review", platforms: ["youtube_shorts"], current_version: 1, version,
  stages_done: 9, stages_total: 9, thumbnail_asset_id: "a-thumb", video_asset_id: "a-video", preview_asset_id: "a-prev",
  voice_label: "eSpeak NG (lokal, gratis)", voice_mock: false, size_bytes: 2_400_000,
  storage_dir: "storage/videos/sejarah/rahasia-candi-borobudur/v1", created_by_label: "boss",
  created_at: "2026-12-09T02:00:00Z", updated_at: "2026-12-09T02:02:00Z",
};
const failed: ContentSummary = {
  ...ready, id: "c2", title: "Mitos Satu Malam", slug: "mitos", status: "qc_failed", voice_mock: true, voice_label: "MOCK — nada sintetis",
  version: { ...version, qc_score: 40, qc_passed: false, status: "qc_failed" }, video_asset_id: null, preview_asset_id: null,
};
const detail: ContentDetail = {
  ...ready,
  brief: { title: ready.title, topic: ready.topic, angle: "", facts: [] },
  brain_path: "01-missions/sejarah/content/rahasia-candi-borobudur.md",
  versions: [version],
  selected_version: 1,
  script: { scenes: [{ index: 1, kind: "hook", headline: "Rahasia Candi Borobudur", narration: "Tahukah kamu 3 fakta?", claim_keys: [] }], word_count: 70, mock: true },
  voice: { label: "eSpeak NG (lokal, gratis)", mock: false, total_seconds: 48 },
  platform_metadata: { platforms: { youtube_shorts: { label: "YouTube Shorts", title: ready.title, caption: "Tahukah kamu", hashtags: ["#Shorts"], category: "Education" } }, hash: "b".repeat(64), mock: true },
  sources: [{ key: "S1", title: "UNESCO", url: "https://whc.unesco.org/en/list/592/", kind: "manager_brief", trust: "manager", note_path: "" }],
  claims: [
    { key: "C1", text: "Dibangun abad ke-8.", source_key: "S1", important: true, status: "verified", confidence: 0.7, method: "manager_source", reason: "Bersumber URL", used_in_script: true },
    { key: "C2", text: "Lorong rahasia.", source_key: "S2", important: false, status: "unverified", confidence: 0, method: "none", reason: "Tanpa sumber", used_in_script: false },
  ],
  quality: {
    total: 95, passed: true, hard_fail: false, pass_score: 85,
    scores: { facts: 86, storytelling: 100, audio: 100, visual: 90, subtitle: 100, rights: 100, technical: 100 },
    weights: { facts: 25, storytelling: 20, audio: 15, visual: 15, subtitle: 10, rights: 10, technical: 5 },
    labels: { facts: "Akurasi fakta", storytelling: "Storytelling", audio: "Audio", visual: "Visual", subtitle: "Subtitle", rights: "Hak aset", technical: "Teknis" },
    hard_fails: [], findings: [{ category: "visual", severity: "warning", message: "Visual prosedural sederhana" }],
    probe: { video_codec: "h264", audio_codec: "aac", width: 1080, height: 1920, fps: 30, duration: 48 },
    checked_by_label: "Rina (sejarah-content-reviewer)", created_at: "2026-12-09T02:01:00Z",
  },
  assets: [
    { id: "a-video", kind: "video", path: "storage/videos/sejarah/rahasia-candi-borobudur/v1/video.mp4", name: "video.mp4", sha256: "a".repeat(64), size_bytes: 2_400_000, mime: "video/mp4", duration_seconds: 48, origin: "generated", license: "owned-generated", provider: "ffmpeg", is_mock: false, producer: "Dimas" },
    { id: "a-script", kind: "script", path: "storage/videos/sejarah/rahasia-candi-borobudur/v1/script.json", name: "script.json", sha256: "c".repeat(64), size_bytes: 2000, mime: "application/json", duration_seconds: null, origin: "generated", license: "owned-generated", provider: "mock-template-v1", is_mock: true, producer: "Wulan" },
  ],
  stages: [
    { stage: "research", title: "Riset topik & sumber", task_id: "t1", task_status: "done", employee_name: "Oki", employee_title: "Trend Researcher", run_id: "r1", run_status: "succeeded", last_error: "" },
    { stage: "edit", title: "Render video (FFmpeg)", task_id: "t7", task_status: "done", employee_name: "Dimas", employee_title: "Video Editor", run_id: "r7", run_status: "succeeded", last_error: "" },
  ],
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

const signed = (id: string) => () => json(200, { url: `/api/v1/media/${id}?sig=123.abc`, expires_at: "2026-12-09T03:00:00Z", mime: "video/mp4", name: "video.mp4" });

function routes(extra: Record<string, Handler> = {}): Record<string, Handler> {
  return {
    "GET /api/v1/kill-switch": () => json(200, ksOff),
    "GET /api/v1/missions": () => json(200, [mission]),
    "GET /api/v1/content/tools": () => json(200, tools),
    "GET /api/v1/content": () => json(200, [ready, failed]),
    "GET /api/v1/content/c1": () => json(200, detail),
    "GET /api/v1/content/assets/a-thumb/url": signed("a-thumb"),
    "GET /api/v1/content/assets/a-video/url": signed("a-video"),
    "GET /api/v1/content/assets/a-prev/url": signed("a-prev"),
    ...extra,
  };
}

class SilentSocket {
  static OPEN = 1;
  readyState = 0;
  onopen: (() => void) | null = null;
  onmessage: ((m: { data: string }) => void) | null = null;
  onclose: ((c: { code: number }) => void) | null = null;
  send() {}
  close() {}
}

function renderAt(path: string, user: Me = manager) {
  useAuthStore.setState({ accessToken: "tok-1", user, status: "authenticated" });
  return render(
    <MemoryRouter initialEntries={[path]}>
      <AppRoutes />
    </MemoryRouter>,
  );
}

describe("Phase 7: Content & Asset Library", () => {
  beforeEach(() => {
    localStorage.clear();
    vi.stubGlobal("WebSocket", SilentSocket);
    useMissionStore.setState({ missions: [], selectedId: null, loaded: false, error: null });
    useKillSwitchStore.setState({ state: null, error: null });
  });
  afterEach(() => vi.unstubAllGlobals());

  it("menampilkan video, status QC, label MOCK yang jujur, dan alat produksi nyata", async () => {
    mockBackend(routes());
    renderAt("/library");
    const cards = await screen.findAllByTestId("content-card");
    expect(cards).toHaveLength(2);
    expect(within(cards[0]).getByText("Siap review")).toBeInTheDocument();
    expect(within(cards[0]).getByTestId("qc-score")).toHaveTextContent("QC 95.0");
    expect(within(cards[1]).getByText("QC gagal")).toBeInTheDocument();
    expect(within(cards[1]).getByText("SUARA MOCK")).toBeInTheDocument(); // suara MOCK selalu berlabel
    const thumb = await within(cards[0]).findByRole("img", { name: /Thumbnail Rahasia/ });
    expect(thumb.getAttribute("src")).toContain("/api/v1/media/a-thumb?sig=");
    expect(thumb.getAttribute("src")).not.toContain("tok-1"); // token sesi tidak pernah di URL
    const toolCard = screen.getByTestId("content-tools");
    expect(toolCard).toHaveTextContent("eSpeak NG");
    expect(toolCard).toHaveTextContent("MOCK");
    expect(toolCard).toHaveTextContent("storage/videos/");
  });

  it("membuka detail: pemutar 9:16 dengan URL bertanda tangan, QC, fakta, aset, metadata", async () => {
    const user = userEvent.setup();
    mockBackend(routes());
    renderAt("/library");
    await user.click((await screen.findAllByTestId("content-card"))[0]);
    const panel = await screen.findByTestId("content-detail");
    const video = await within(panel).findByTestId("video-player");
    expect(video.getAttribute("src")).toContain("/api/v1/media/a-video?sig=");
    expect(within(panel).getByTestId("storage-dir")).toHaveTextContent("storage/videos/sejarah/rahasia-candi-borobudur/v1/");
    expect(within(panel).getByText(/Menunggu review & approval Manager/)).toBeInTheDocument();
    await user.click(within(panel).getByRole("button", { name: "Preview ringan" }));
    await waitFor(() => expect(within(panel).getByTestId("video-player").getAttribute("src")).toContain("a-prev"));

    await user.click(within(panel).getByRole("tab", { name: "QC" }));
    expect(within(panel).getByTestId("content-qc")).toHaveTextContent("LULUS — 95.0 / 100");
    await user.click(within(panel).getByRole("tab", { name: "Fakta & sumber" }));
    const facts = within(panel).getByTestId("content-facts");
    expect(facts).toHaveTextContent("Terverifikasi (70%)");
    expect(facts).toHaveTextContent("Tidak terverifikasi");
    await user.click(within(panel).getByRole("tab", { name: "Aset & hak" }));
    expect(within(panel).getByTestId("content-assets")).toHaveTextContent("owned-generated");
    await user.click(within(panel).getByRole("tab", { name: "Metadata" }));
    expect(within(panel).getByTestId("content-metadata")).toHaveTextContent("YouTube Shorts");
    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByTestId("content-detail")).not.toBeInTheDocument());
  });

  it("Manager membuat produksi baru dengan klaim + sumber dan detail langsung terbuka", async () => {
    const user = userEvent.setup();
    let body: Record<string, unknown> | null = null;
    mockBackend(
      routes({
        "POST /api/v1/missions/m1/content": (init) => {
          body = JSON.parse(String(init?.body));
          return json(201, { ...detail, status: "producing", video_asset_id: null, stages_done: 0 });
        },
      }),
    );
    renderAt("/library");
    await screen.findAllByTestId("content-card");
    await useMissionStore.getState().load();
    await user.click(screen.getByTestId("new-content"));
    const form = await screen.findByTestId("content-form");
    await user.type(within(form).getByLabelText("Judul video"), "Rahasia Borobudur");
    await user.type(within(form).getByLabelText("Topik"), "Borobudur");
    await user.type(within(form).getByLabelText("Klaim 1"), "Dibangun abad ke-8.");
    await user.type(within(form).getByLabelText("URL sumber 1"), "https://whc.unesco.org/en/list/592/");
    await user.click(within(form).getByRole("button", { name: "+ Klaim" }));
    await user.type(within(form).getByLabelText("Klaim 2"), "   ");
    await user.click(within(form).getByRole("button", { name: "Mulai produksi" }));
    const panel = await screen.findByTestId("content-detail");
    expect(body).toMatchObject({ title: "Rahasia Borobudur", topic: "Borobudur" });
    expect((body as unknown as { facts: unknown[] }).facts).toEqual([
      { claim: "Dibangun abad ke-8.", source_url: "https://whc.unesco.org/en/list/592/", source_title: "", important: true },
    ]); // klaim kosong tidak dikirim
    expect(panel).toBeInTheDocument();
  });

  it("viewer hanya menonton: tanpa tombol buat, produksi ulang, atau arsip", async () => {
    const user = userEvent.setup();
    mockBackend(routes());
    renderAt("/library", viewer);
    await user.click((await screen.findAllByTestId("content-card"))[0]);
    const panel = await screen.findByTestId("content-detail");
    await within(panel).findByTestId("video-player");
    expect(screen.queryByTestId("new-content")).not.toBeInTheDocument();
    expect(within(panel).queryByRole("button", { name: /Produksi ulang/ })).not.toBeInTheDocument();
    expect(within(panel).queryByRole("button", { name: "Arsipkan" })).not.toBeInTheDocument();
  });

  it("tanpa misi Content Factory yang berjalan, form menjelaskan langkah yang benar (bukan tombol palsu)", async () => {
    const user = userEvent.setup();
    mockBackend(routes({ "GET /api/v1/missions": () => json(200, [{ ...mission, template_key: "blank" }]), "GET /api/v1/content": () => json(200, []) }));
    renderAt("/library");
    expect(await screen.findByTestId("library-empty")).toBeInTheDocument();
    await useMissionStore.getState().load();
    await user.click(screen.getByTestId("new-content"));
    expect(await screen.findByText(/Belum ada misi Content Factory yang berjalan/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Mulai produksi" })).not.toBeInTheDocument();
  });
});
