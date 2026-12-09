import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../App";
import { useAuthStore } from "../stores/authStore";
import { useKillSwitchStore } from "../stores/killSwitchStore";
import { useMissionStore } from "../stores/missionStore";
import type { KillSwitch, Me, Mission, ProjectDetail, ProjectSummary, ProjectTools, TrafficReport } from "../types/api";

const manager: Me = {
  id: "u1", username: "boss", email: "boss@example.com", full_name: "Boss", is_active: true, roles: ["manager"],
  permissions: ["dashboard:read", "missions:manage", "missions:read", "brain:read"],
  last_login_at: null, created_at: "2026-12-05T00:00:00Z", session_id: "s1",
};
const viewer: Me = { ...manager, id: "u3", username: "viewer", roles: ["viewer"], permissions: ["dashboard:read", "missions:read"] };
const ksOff: KillSwitch = { active: false, env_forced: false, reason: "", changed_at: null, changed_by: null, stopped_levels: [] };
const webMission: Mission = {
  id: "m1", slug: "kopi", name: "Blog Kopi", goal: "Situs kopi.", status: "running",
  template_key: "website-growth", template_name: "Website + Growth", kill_switch: false, kill_switch_reason: "",
  budget_daily: null, budget_monthly: null, budget_total: null, currency: "USD", brain_path: "01-missions/kopi/mission.md",
  kpis: [], allowed_actions: [], pending_requests: 0, created_at: "2026-12-09T01:00:00Z", updated_at: "2026-12-09T01:00:00Z",
  started_at: null, paused_at: null, completed_at: null, archived_at: null,
};
const startupMission: Mission = { ...webMission, id: "m2", slug: "ide", name: "Ide Startup", template_key: "startup-builder", template_name: "Startup Builder" };
const tools: ProjectTools = {
  site_builder: { name: "static-site-v1", mock: false },
  article_writer: { name: "mock-article-v1", mock: true },
  startup_writer: { name: "mock-startup-v1", mock: true },
  mvp_generator: { name: "mock-mvp-v1", mock: true },
  promo_writer: { name: "mock-promo-v1", mock: true },
  git: { available: true },
  node: { available: true, version: "v22.1.0" },
  netlify: { configured: false },
  search: { provider: "mock", mock: true },
  storage_bytes: 120_000,
  platforms: { website: "Website", x: "X" },
};
const version = {
  version: 1, status: "ready_for_review", stage: "promo", qc_score: 96.0, qc_passed: true, duration_seconds: null,
  video_sha256: "a".repeat(64), metadata_hash: "b".repeat(64), revision_note: "", last_error: "",
  created_at: "2026-12-09T02:00:00Z", completed_at: "2026-12-09T02:02:00Z",
};
const site: ProjectSummary = {
  id: "p1", mission_id: "m1", mission_name: "Blog Kopi", title: "Kopi Nusantara", slug: "kopi-nusantara", kind: "website",
  topic: "Kopi", status: "ready_for_review", platforms: ["website", "x"], current_version: 1, version,
  stages_done: 7, stages_total: 7, thumbnail_asset_id: "a-og", video_asset_id: "a-zip", preview_asset_id: null,
  voice_label: "", voice_mock: false, size_bytes: 40_000, storage_dir: "storage/websites/kopi/kopi-nusantara/v1",
  created_by_label: "boss", created_at: "2026-12-09T02:00:00Z", updated_at: "2026-12-09T02:02:00Z", site_url: "",
};
const detail: ProjectDetail = {
  ...site,
  brief: { kind: "website", name: "Kopi Nusantara", tagline: "Cerita kopi", description: "", topic: "", base_url: "", contact_email: "" },
  brain_path: "01-missions/kopi/websites/kopi-nusantara.md",
  versions: [version],
  selected_version: 1,
  script: { scenes: [], word_count: 0, mock: true },
  voice: { label: "", mock: false, total_seconds: 0 },
  platform_metadata: {
    platforms: { x: { label: "X (Twitter)", title: "", caption: "Baca Kopi Nusantara {url}", hashtags: [], category: "" } },
    hash: "b".repeat(64), mock: true,
  },
  sources: [],
  claims: [],
  quality: null,
  assets: [
    { id: "a-zip", kind: "site_bundle", path: "storage/websites/kopi/kopi-nusantara/v1/site.zip", name: "site.zip", sha256: "a".repeat(64), size_bytes: 30_000, mime: "application/zip", duration_seconds: null, origin: "generated", license: "owned-generated", provider: "static-site-v1", is_mock: false, producer: "Andi" },
  ],
  stages: [],
  site_url: "",
  project: {
    kind: "website",
    brief: { kind: "website", name: "Kopi Nusantara", tagline: "Cerita kopi", description: "", topic: "", base_url: "", contact_email: "" },
    pages: ["index.html", "artikel/sejarah-kopi.html"],
    site_files: [["index.html", { sha256: "c".repeat(64), bytes: 2048 }], ["sitemap.xml", { sha256: "d".repeat(64), bytes: 300 }]],
    tree_hash: "e".repeat(64),
    articles: [
      { slug: "sejarah-kopi", title: "Sejarah Kopi", written: true, word_count: 320, reason: null, description: "Asal kopi" },
      { slug: "mitos", title: "Mitos Kopi", written: false, word_count: null, reason: "Tidak ada fakta bersumber", description: null },
    ],
    documents: [],
    validation: null,
    prd: null,
    mvp: null,
    hosted: [],
    storage_path: "storage/websites/kopi/kopi-nusantara/v1",
  },
} as unknown as ProjectDetail;
const startup: ProjectSummary = { ...site, id: "p2", mission_id: "m2", mission_name: "Ide Startup", title: "LapakTani", kind: "startup", site_url: "https://lapaktani.netlify.app" };
const startupDetail: ProjectDetail = {
  ...detail,
  ...startup,
  project: {
    ...detail.project,
    kind: "startup",
    pages: ["index.html"],
    articles: [],
    documents: [{ name: "prd.md", title: "PRD" }, { name: "business-plan.md", title: "Business Plan" }],
    validation: { score: 70, verdict: "layak diuji", method: "heuristik", items: [] },
    mvp: {
      files: ["app/index.html", "app/store.js", "tests/store.test.mjs"], commit: "f".repeat(40), branch: "main", note: "",
      tests: { ran: true, passed: true, output: "ok", tests: 4, pass: 4, fail: 0 },
      commits: [{ commit: "f".repeat(40), message: "MVP v1", date: "2026-12-09T02:01:00Z" }], repo_path: "storage/startups/ide/lapaktani/repo",
    },
    hosted: [{ provider: "manual", url: "https://lapaktani.netlify.app", site_name: "lapaktani", last_deployed_at: "2026-12-09T03:00:00Z" }],
  },
} as unknown as ProjectDetail;
const report: TrafficReport = {
  artifact_id: "p1", site_url: "", deploys: [], posts: [], analytics_connected: false,
  note: "Analitik trafik belum terhubung — angka kunjungan TIDAK dikarang.",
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
    "GET /api/v1/missions": () => json(200, [webMission, startupMission]),
    "GET /api/v1/projects/tools": () => json(200, tools),
    "GET /api/v1/projects": (_i, url) => json(200, url.includes("kind=startup") ? [startup] : [site]),
    "GET /api/v1/projects/p1": () => json(200, detail),
    "GET /api/v1/projects/p2": () => json(200, startupDetail),
    "GET /api/v1/projects/p1/preview-url": () => json(200, { url: "/api/v1/sites/v1/sig123/index.html", expires_at: "2026-12-09T04:00:00Z" }),
    "GET /api/v1/projects/p2/preview-url": () => json(200, { url: "/api/v1/sites/v2/sig456/index.html", expires_at: "2026-12-09T04:00:00Z" }),
    "GET /api/v1/projects/p1/report": () => json(200, report),
    "GET /api/v1/projects/p2/report": () => json(200, { ...report, artifact_id: "p2" }),
    "GET /api/v1/projects/p2/documents/prd.md": () => json(200, { name: "prd.md", title: "PRD", text: "# PRD LapakTani\nUS-1 Petani dapat mendaftar" }),
    "GET /api/v1/projects/p2/mvp/app/store.js": () => json(200, { path: "app/store.js", text: "export function addItem() {}" }),
    "GET /api/v1/content/assets/a-og/url": () => json(200, { url: "/api/v1/media/a-og?sig=1.a", expires_at: "x", mime: "image/png", name: "home.png" }),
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

describe("Phase 9: Website & Startup Studio", () => {
  beforeEach(() => {
    localStorage.clear();
    vi.stubGlobal("WebSocket", SilentSocket);
    useMissionStore.setState({ missions: [], selectedId: null, loaded: false, error: null });
    useKillSwitchStore.setState({ state: null, error: null });
  });
  afterEach(() => vi.unstubAllGlobals());

  it("menampilkan alat dengan label MOCK jujur dan status Netlify tanpa token di frontend", async () => {
    mockBackend(routes());
    renderAt("/studio");
    const toolCard = await screen.findByTestId("project-tools");
    expect(toolCard).toHaveTextContent("MOCK");
    expect(toolCard).toHaveTextContent("Node v22.1.0");
    expect(screen.getByTestId("netlify-tool")).toHaveTextContent("NETLIFY_AUTH_TOKEN kosong");
    const cards = await screen.findAllByTestId("project-card");
    expect(cards).toHaveLength(1);
    expect(cards[0]).toHaveTextContent("Kopi Nusantara");
    expect(screen.getByRole("link", { name: /Website & Startup/ })).toBeInTheDocument();
  });

  it("detail website: pratinjau iframe ter-sandbox via URL bertanda tangan, artikel tanpa sumber, laporan trafik jujur", async () => {
    const user = userEvent.setup();
    mockBackend(routes());
    renderAt("/studio");
    await user.click((await screen.findAllByTestId("project-card"))[0]);
    const panel = await screen.findByTestId("project-detail");
    const frame = (await within(panel).findByTitle(/Pratinjau/)) as HTMLIFrameElement;
    expect(frame.getAttribute("sandbox")).toBe("");
    expect(frame.getAttribute("src")).toBe("/api/v1/sites/v1/sig123/index.html");
    expect(frame.getAttribute("src")).not.toContain("tok-1");
    await user.click(within(panel).getByRole("tab", { name: "Halaman & artikel" }));
    const pages = within(panel).getByTestId("project-pages");
    expect(pages).toHaveTextContent("Sejarah Kopi");
    expect(pages).toHaveTextContent("Tidak ada fakta bersumber");
    await user.click(within(panel).getByRole("tab", { name: "Promosi" }));
    expect(within(panel).getByTestId("project-promo")).toHaveTextContent("{url}");
    await user.click(within(panel).getByRole("tab", { name: "Deploy & trafik" }));
    expect(await within(panel).findByTestId("traffic-note")).toHaveTextContent("TIDAK dikarang");
    expect(within(panel).getByText(/Belum ada situs online/)).toBeInTheDocument();
  });

  it("detail startup: dokumen, kode MVP dengan commit git dan hasil node --test", async () => {
    const user = userEvent.setup();
    mockBackend(routes());
    renderAt("/studio");
    await user.click(await screen.findByRole("tab", { name: "Startup Builder" }));
    await user.click(await screen.findByRole("button", { name: "Buka LapakTani" }));
    const panel = await screen.findByTestId("project-detail");
    await user.click(within(panel).getByRole("tab", { name: "Dokumen" }));
    expect(await within(panel).findByTestId("document-text")).toHaveTextContent("PRD LapakTani");
    await user.click(within(panel).getByRole("tab", { name: "Kode MVP" }));
    expect(within(panel).getByTestId("mvp-commit")).toHaveTextContent("ffffffffff");
    expect(within(panel).getByTestId("mvp-tests")).toHaveTextContent("4/4 lulus");
    await user.click(within(panel).getByRole("tab", { name: "Deploy & trafik" }));
    expect(await within(panel).findByTestId("site-url")).toHaveAttribute("href", "https://lapaktani.netlify.app");
  });

  it("form website mengirim artikel + fakta bersumber dan platform promosi ke misi Website + Growth", async () => {
    const user = userEvent.setup();
    let body: Record<string, unknown> | null = null;
    mockBackend(
      routes({
        "POST /api/v1/missions/m1/projects": (init) => {
          body = JSON.parse(String(init?.body));
          return json(201, detail);
        },
      }),
    );
    renderAt("/studio");
    await user.click(await screen.findByTestId("new-project"));
    const form = await screen.findByTestId("project-form");
    expect(within(form).getByRole("option", { name: "Blog Kopi" })).toBeInTheDocument();
    expect(within(form).queryByRole("option", { name: "Ide Startup" })).not.toBeInTheDocument(); // hanya misi template yang cocok
    await user.type(within(form).getByLabelText("Nama"), "Kopi Nusantara");
    await user.type(within(form).getByLabelText("Judul artikel 1"), "Sejarah Kopi");
    await user.type(within(form).getByLabelText("Artikel 1 klaim 1"), "Kopi masuk Jawa abad ke-17.");
    await user.type(within(form).getByLabelText("Artikel 1 URL sumber 1"), "https://contoh.org/kopi");
    await user.click(within(form).getByLabelText("Instagram (feed)"));
    await user.click(within(form).getByTestId("submit-project"));
    await waitFor(() => expect(body).not.toBeNull());
    expect(body!.kind).toBe("website");
    expect(body!.platforms).toEqual(["website", "x", "linkedin", "instagram_post"]);
    const articles = body!.articles as { title: string; facts: { source_url: string }[] }[];
    expect(articles[0].title).toBe("Sejarah Kopi");
    expect(articles[0].facts[0].source_url).toBe("https://contoh.org/kopi");
    expect(await screen.findByTestId("project-detail")).toBeInTheDocument();
  });

  it("viewer tidak melihat tombol buat / produksi ulang", async () => {
    const user = userEvent.setup();
    mockBackend(routes());
    renderAt("/studio", viewer);
    await user.click((await screen.findAllByTestId("project-card"))[0]);
    const panel = await screen.findByTestId("project-detail");
    expect(screen.queryByTestId("new-project")).not.toBeInTheDocument();
    expect(within(panel).queryByRole("button", { name: /Produksi ulang/ })).not.toBeInTheDocument();
  });
});
