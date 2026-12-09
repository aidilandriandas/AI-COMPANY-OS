import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../App";
import { wikilinksToMarkdown } from "../components/brain/Markdown";
import { useAuthStore } from "../stores/authStore";
import type { BrainHealth, BrainNote, BrainTreeNode, Me } from "../types/api";
import { pathForNewLink } from "./BrainPage";

const manager: Me = {
  id: "u1", username: "boss", email: "boss@example.com", full_name: "Boss", is_active: true, roles: ["manager"],
  permissions: ["dashboard:read", "brain:read", "brain:write", "audit:read"], last_login_at: null,
  created_at: "2026-12-05T00:00:00Z", session_id: "s1",
};
const operator: Me = { ...manager, id: "u2", username: "op", roles: ["operator"], permissions: ["dashboard:read", "brain:read"] };
const viewer: Me = { ...manager, id: "u3", username: "tamu", roles: ["viewer"], permissions: ["dashboard:read"] };

const tree: BrainTreeNode[] = [
  {
    kind: "folder", name: "03-knowledge", path: "03-knowledge",
    children: [
      { kind: "note", name: "piramida.md", path: "03-knowledge/piramida.md", title: "Piramida Giza", indexed: true,
        note_type: "knowledge", mission: null, agent: null, tags: ["sejarah"], locked: false, pinned: false,
        trust: "verified", has_secrets: false },
      { kind: "note", name: "khufu.md", path: "03-knowledge/khufu.md", title: "Khufu", indexed: true,
        note_type: "knowledge", mission: null, agent: null, tags: [], locked: false, pinned: false,
        trust: "unverified", has_secrets: false },
    ],
  },
];

const HASH = "a".repeat(64);
const piramida: BrainNote = {
  path: "03-knowledge/piramida.md",
  content: "---\nid: mem_1\ntype: knowledge\n---\n# Piramida Giza\n\nDibangun untuk [[khufu|Firaun Khufu]]. Lihat [[belum-ada]].\n\n<script>alert(1)</script>\n",
  content_hash: HASH,
  frontmatter: { id: "mem_1", type: "knowledge", tags: ["sejarah"], trust: "verified" },
  frontmatter_error: null,
  body: "# Piramida Giza\n\nDibangun untuk [[khufu|Firaun Khufu]]. Lihat [[belum-ada]].\n\n<script>alert(1)</script>\n",
  title: "Piramida Giza", note_type: "knowledge", trust: "verified", locked: false, pinned: false, size_bytes: 120,
  modified_at: "2026-12-05T10:00:00Z", secret_findings: [],
  outgoing_links: [
    { target: "khufu", path: "03-knowledge/khufu.md", heading: null, alias: "Firaun Khufu", origin: "body", resolved: true },
    { target: "belum-ada", path: null, heading: null, alias: null, origin: "body", resolved: false },
  ],
  backlinks: [{ path: "01-missions/content/mission.md", title: "Misi Content" }],
  obsidian_uri: "obsidian://open?vault=brain&file=03-knowledge%2Fpiramida",
  can_edit: true,
};
const khufu: BrainNote = {
  ...piramida, path: "03-knowledge/khufu.md", title: "Khufu", body: "# Khufu\n\nFiraun dinasti ke-4.", content: "# Khufu",
  trust: "unverified", outgoing_links: [], backlinks: [{ path: "03-knowledge/piramida.md", title: "Piramida Giza" }],
};

const health: BrainHealth = {
  vault: { path: "/vault", exists: true, writable: true, file_count: 2, size_bytes: 2048, missing_folders: [] },
  index: { notes: 2, by_type: { knowledge: 2 }, not_indexed: 0, unresolved_links: 1, frontmatter_errors: [],
    secret_flagged: [], duplicates: [], stale: [] },
  embeddings: { provider: "mock", model: "mock-hash-v1", available: true, is_mock: true, embedded_notes: 2,
    embeddable_notes: 2, pending: 0, models: { "mock-hash-v1": 2 } },
  versioning: { enabled: true, git_available: true, initialized: true, last_commit: null, uncommitted_changes: 0 },
  sync: { watcher_enabled: true, interval_seconds: 30, last: null },
};

type Handler = (url: URL, init: RequestInit | undefined) => Response | Promise<Response>;
const json = (status: number, body?: unknown) =>
  new Response(body === undefined ? null : JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

function mockBackend(routes: Record<string, Handler>) {
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input), "http://localhost");
    const key = `${init?.method ?? "GET"} ${url.pathname}`;
    const handler = routes[key];
    if (!handler) return json(404, { detail: `tidak di-mock: ${key}` });
    return handler(url, init);
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

const baseRoutes: Record<string, Handler> = {
  "GET /api/v1/brain/tree": () => json(200, tree),
  "GET /api/v1/brain/facets": () => json(200, { types: ["knowledge"], missions: [], agents: [], tags: ["sejarah"] }),
  "GET /api/v1/brain/health": () => json(200, health),
  "GET /api/v1/brain/note": (url) => {
    const path = url.searchParams.get("path");
    // seperti backend: can_edit mengikuti permission brain:write
    const can_edit = useAuthStore.getState().can("brain:write");
    if (path === piramida.path) return json(200, { ...piramida, can_edit });
    if (path === khufu.path) return json(200, { ...khufu, can_edit });
    return json(404, { detail: "Catatan tidak ditemukan." });
  },
};

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <AppRoutes />
    </MemoryRouter>,
  );
}

const body = (init: RequestInit | undefined) => JSON.parse(String(init?.body)) as Record<string, unknown>;

describe("Brain Explorer", () => {
  afterEach(() => vi.unstubAllGlobals());

  describe("sebagai operator (hanya baca)", () => {
    beforeEach(() => useAuthStore.setState({ accessToken: "t", user: operator, status: "authenticated" }));

    it("menampilkan catatan, properti, backlink, dan wikilink yang dapat diklik — tanpa tombol edit", async () => {
      mockBackend(baseRoutes);
      renderAt("/brain?path=03-knowledge/piramida.md");
      expect(await screen.findByRole("heading", { name: "Piramida Giza", level: 2 })).toBeInTheDocument();
      expect(screen.getByText("Misi Content")).toBeInTheDocument();
      expect(screen.getByRole("link", { name: "Open in Obsidian" })).toHaveAttribute("href", piramida.obsidian_uri);
      expect(screen.queryByRole("button", { name: "Edit" })).not.toBeInTheDocument();
      expect(screen.queryByRole("button", { name: /Catatan baru/ })).not.toBeInTheDocument();
      expect(document.querySelector("script")).toBeNull();
      // HTML mentah di catatan tidak dirender
      expect(document.body.innerHTML).not.toContain("<script>alert(1)</script>");

      const article = screen.getByRole("article");
      await userEvent.click(within(article).getByRole("button", { name: "Firaun Khufu" }));
      expect(await screen.findByRole("heading", { name: "Khufu", level: 2 })).toBeInTheDocument();
      expect(screen.getByText("belum terverifikasi")).toBeInTheDocument();
    });

    it("menu Brain Explorer aktif untuk operator dan tersembunyi untuk viewer", async () => {
      mockBackend(baseRoutes);
      const { unmount } = renderAt("/brain");
      expect((await screen.findByTestId("nav-brain")).tagName).toBe("A");
      unmount();
      useAuthStore.setState({ accessToken: "t", user: viewer, status: "authenticated" });
      renderAt("/brain");
      expect(screen.getByRole("alert")).toHaveTextContent("tidak memiliki izin");
      expect(screen.queryByTestId("nav-brain")).not.toBeInTheDocument();
    });
  });

  describe("sebagai manager", () => {
    beforeEach(() => useAuthStore.setState({ accessToken: "t", user: manager, status: "authenticated" }));

    it("edit wajib melihat diff dulu, lalu menyimpan dengan base_hash", async () => {
      const saved: Record<string, unknown>[] = [];
      mockBackend({
        ...baseRoutes,
        "POST /api/v1/brain/note/preview": (_u, init) =>
          json(200, { path: piramida.path, exists: true, content: String(body(init).content), content_hash: "b".repeat(64),
            diff: "--- a/x\n+++ b/x\n-lama\n+Tambahan baru", lines_added: 1, lines_removed: 1,
            secret_findings: [], errors: [], warnings: [] }),
        "PUT /api/v1/brain/note": (_u, init) => {
          saved.push(body(init));
          return json(200, { path: piramida.path, content_hash: "b".repeat(64), commit: "abc1234", created: false,
            lines_added: 1, lines_removed: 1 });
        },
      });
      renderAt("/brain?path=03-knowledge/piramida.md");
      await userEvent.click(await screen.findByRole("button", { name: "Edit" }));
      const textarea = screen.getByLabelText("Isi catatan (Markdown)");
      await userEvent.type(textarea, "Tambahan baru");
      expect(screen.queryByRole("button", { name: "Simpan" })).not.toBeInTheDocument();
      await userEvent.click(screen.getByRole("button", { name: "Lihat perubahan" }));
      expect(await screen.findByText("+Tambahan baru")).toBeInTheDocument();
      await userEvent.click(screen.getByRole("button", { name: "Simpan" }));
      expect(await screen.findByText(/Tersimpan/)).toBeInTheDocument();
      expect(saved).toHaveLength(1);
      expect(saved[0]).toMatchObject({ path: piramida.path, base_hash: HASH });
      expect(String(saved[0].content)).toContain("Tambahan baru");
    });

    it("rahasia terdeteksi saat pratinjau → tombol simpan nonaktif", async () => {
      const fetchMock = mockBackend({
        ...baseRoutes,
        "POST /api/v1/brain/note/preview": () =>
          json(200, { path: piramida.path, exists: true, content: "x", content_hash: "c".repeat(64), diff: "+key",
            lines_added: 1, lines_removed: 0, secret_findings: [{ kind: "openai_api_key", line: 7 }],
            errors: ["Catatan ditolak: terdeteksi kemungkinan rahasia"], warnings: [] }),
      });
      renderAt("/brain?path=03-knowledge/piramida.md");
      await userEvent.click(await screen.findByRole("button", { name: "Edit" }));
      await userEvent.type(screen.getByLabelText("Isi catatan (Markdown)"), "sk-proj-xxxxxxxxxxxxxxxxxxxxxxxx");
      await userEvent.click(screen.getByRole("button", { name: "Lihat perubahan" }));
      expect(await screen.findByText(/API key OpenAI/)).toBeInTheDocument();
      expect(screen.getByRole("button", { name: "Simpan" })).toBeDisabled();
      expect(fetchMock.mock.calls.some(([, init]) => init?.method === "PUT")).toBe(false);
    });

    it("konflik dengan perubahan dari Obsidian → tidak menimpa, bisa simpan sebagai salinan konflik", async () => {
      const saved: Record<string, unknown>[] = [];
      mockBackend({
        ...baseRoutes,
        "POST /api/v1/brain/note/preview": (_u, init) =>
          json(200, { path: piramida.path, exists: true, content: String(body(init).content), content_hash: "d".repeat(64),
            diff: "+x", lines_added: 1, lines_removed: 0, secret_findings: [], errors: [], warnings: [] }),
        "PUT /api/v1/brain/note": (_u, init) => {
          const payload = body(init);
          saved.push(payload);
          if (payload.path === piramida.path) {
            return json(409, { detail: "Catatan sudah berubah (mungkin diedit di Obsidian)", current_hash: "e".repeat(64),
              conflict_path: "03-knowledge/piramida (konflik 20261205-100000).md" });
          }
          return json(200, { path: payload.path, content_hash: "f".repeat(64), commit: "c0ffee1", created: true,
            lines_added: 3, lines_removed: 0 });
        },
      });
      renderAt("/brain?path=03-knowledge/piramida.md");
      await userEvent.click(await screen.findByRole("button", { name: "Edit" }));
      await userEvent.type(screen.getByLabelText("Isi catatan (Markdown)"), " ubah");
      await userEvent.click(screen.getByRole("button", { name: "Lihat perubahan" }));
      await userEvent.click(await screen.findByRole("button", { name: "Simpan" }));
      expect(await screen.findByText(/diedit di Obsidian/)).toBeInTheDocument();
      await userEvent.click(screen.getByRole("button", { name: "Simpan sebagai salinan konflik" }));
      await waitFor(() => expect(saved).toHaveLength(2));
      expect(saved[1]).toMatchObject({ path: "03-knowledge/piramida (konflik 20261205-100000).md", base_hash: null });
    });

    it("pencarian menyorot kata tanpa merender HTML dari hasil", async () => {
      mockBackend({
        ...baseRoutes,
        "GET /api/v1/brain/search": (url) =>
          json(200, { query: url.searchParams.get("q"), mode: url.searchParams.get("mode"), embedding_model: "mock-hash-v1",
            embedding_is_mock: true,
            results: [{ path: piramida.path, title: "Piramida Giza", note_type: "knowledge", mission: null, trust: "verified",
              score: 1, snippet: "«Piramida» Giza <img src=x onerror=alert(1)>", match: "hybrid" }] }),
      });
      renderAt("/brain");
      await userEvent.click(await screen.findByRole("button", { name: "Cari" }));
      await userEvent.type(screen.getByLabelText("Cari di Brain"), "piramida");
      await userEvent.click(screen.getAllByRole("button", { name: "Cari" }).at(-1)!);
      expect(await screen.findByText("Piramida", { selector: "mark" })).toBeInTheDocument();
      expect(screen.getByText(/MOCK/)).toBeInTheDocument();
      expect(document.querySelector("img")).toBeNull();
    });

    it("catatan berisi rahasia tidak menampilkan isi dan tidak bisa diedit", async () => {
      mockBackend({
        ...baseRoutes,
        "GET /api/v1/brain/note": () =>
          json(200, { ...piramida, content: "", body: "", frontmatter: {}, secret_findings: [{ kind: "github_token", line: 3 }] }),
      });
      renderAt("/brain?path=03-knowledge/piramida.md");
      expect(await screen.findByText(/token GitHub/)).toBeInTheDocument();
      expect(screen.queryByRole("button", { name: "Edit" })).not.toBeInTheDocument();
    });
  });
});

describe("helper Brain", () => {
  it("wikilink diubah jadi tautan kecuali di dalam kode", () => {
    const md = wikilinksToMarkdown("A [[x|Alias]] B `[[kode]]`\n```\n[[blok]]\n```\n[[folder/y#H]]");
    expect(md).toContain("[Alias](wikilink:x)");
    expect(md).toContain("`[[kode]]`");
    expect(md).toContain("[[blok]]");
    expect(md).toContain("(wikilink:folder%2Fy)");
  });

  it("catatan baru dari tautan dibuat di folder catatan asal", () => {
    expect(pathForNewLink("01-missions/content/mission.md", "plan")).toBe("01-missions/content/plan.md");
    expect(pathForNewLink("01-missions/content/mission.md", "Topik Baru!")).toBe("01-missions/content/topik-baru.md");
    expect(pathForNewLink("01-missions/content/mission.md", "03-knowledge/Piramida")).toBe("03-knowledge/piramida.md");
  });
});
