import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../App";
import { groupOf, layout } from "../components/brain/GraphPanel";
import { useAuthStore } from "../stores/authStore";
import { useMissionStore } from "../stores/missionStore";
import type { BrainGraph, BrainNote, Me } from "../types/api";

const manager: Me = {
  id: "u1", username: "boss", email: "boss@example.com", full_name: "Boss", is_active: true, roles: ["manager"],
  permissions: ["dashboard:read", "brain:read", "brain:write", "missions:read"], last_login_at: null,
  created_at: "2026-12-05T00:00:00Z", session_id: "s1",
};
const operator: Me = { ...manager, id: "u2", username: "op", roles: ["operator"], permissions: ["dashboard:read", "brain:read"] };
const HASH = "a".repeat(64);
const note: BrainNote = {
  path: "03-knowledge/kopi.md", content: "# Kopi", content_hash: HASH, frontmatter: { type: "knowledge" }, frontmatter_error: null,
  body: "# Kopi\n\nKopi Gayo.", title: "Kopi", note_type: "knowledge", trust: "verified", locked: false, pinned: false,
  size_bytes: 20, modified_at: null, secret_findings: [], outgoing_links: [], backlinks: [], obsidian_uri: "obsidian://x", can_edit: true,
};
const graph: BrainGraph = {
  nodes: [
    { id: "01-missions/a/mission.md", title: "Misi A", type: "mission", mission: "a", pinned: true, locked: false, archived: false, trust: "verified", degree: 2 },
    { id: "02-agents/w.md", title: "Writer", type: "agent", mission: "a", pinned: false, locked: false, archived: false, trust: "verified", degree: 1 },
    { id: "03-knowledge/kopi.md", title: "Kopi", type: "knowledge", mission: null, pinned: false, locked: false, archived: false, trust: "verified", degree: 1 },
    { id: "07-daily/x.md", title: "Harian", type: "daily", mission: null, pinned: false, locked: false, archived: false, trust: "verified", degree: 0 },
  ],
  edges: [
    { source: "01-missions/a/mission.md", target: "02-agents/w.md" },
    { source: "01-missions/a/mission.md", target: "03-knowledge/kopi.md" },
  ],
  total_notes: 4,
  truncated: false,
};

type Handler = (url: URL, init: RequestInit | undefined) => Response | Promise<Response>;
const json = (status: number, body?: unknown) =>
  new Response(body === undefined ? null : JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

function mockBackend(extra: Record<string, Handler> = {}) {
  const routes: Record<string, Handler> = {
    "GET /api/v1/brain/tree": () => json(200, []),
    "GET /api/v1/brain/facets": () => json(200, { types: ["knowledge"], missions: ["a"], agents: [], tags: [] }),
    "GET /api/v1/brain/health": () => json(500, { detail: "tidak dipakai" }),
    "GET /api/v1/brain/note": () => json(200, note),
    "GET /api/v1/kill-switch": () => json(200, { active: false, env_forced: false, reason: "", changed_at: null, changed_by: null, stopped_levels: [] }),
    "GET /api/v1/missions": () => json(200, []),
    ...extra,
  };
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input), "http://localhost");
    const handler = routes[`${init?.method ?? "GET"} ${url.pathname}`];
    return handler ? handler(url, init) : json(404, { detail: `tidak di-mock: ${url.pathname}` });
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function renderAt(path: string, user: Me = manager) {
  useAuthStore.setState({ accessToken: "tok", user, status: "authenticated" });
  return render(
    <MemoryRouter initialEntries={[path]}>
      <AppRoutes />
    </MemoryRouter>,
  );
}

describe("Phase 10: Brain Explorer lanjutan", () => {
  beforeEach(() => {
    localStorage.clear();
    useMissionStore.setState({ missions: [], selectedId: null, loaded: false, error: null });
  });
  afterEach(() => vi.unstubAllGlobals());

  it("layout graph deterministik dan di dalam kanvas; kelompok warna tetap per tipe", () => {
    const a = layout(graph, 400, 300, 50);
    const b = layout(graph, 400, 300, 50);
    expect(a.map((n) => [n.x, n.y])).toEqual(b.map((n) => [n.x, n.y]));
    for (const n of a) {
      expect(n.x).toBeGreaterThanOrEqual(12);
      expect(n.x).toBeLessThanOrEqual(388);
      expect(n.y).toBeLessThanOrEqual(288);
    }
    expect(groupOf("task").label).toBe("Misi & tugas");
    expect(groupOf("learning").label).toBe("Pengetahuan & aturan");
    expect(groupOf("daily").label).toBe("Lainnya");
  });

  it("Graph: legenda, catatan tanpa tautan disembunyikan default, tabel, klik membuka catatan", async () => {
    mockBackend({ "GET /api/v1/brain/graph": () => json(200, graph) });
    renderAt("/brain");
    await userEvent.click(screen.getByRole("button", { name: "Graph" }));
    expect(await screen.findByTestId("graph-legend")).toHaveTextContent("Agent");
    await waitFor(() => expect(screen.getAllByTestId("graph-node")).toHaveLength(3));
    await userEvent.click(screen.getByTestId("graph-isolated"));
    expect(screen.getAllByTestId("graph-node")).toHaveLength(4);
    await userEvent.click(screen.getByTestId("graph-toggle"));
    const rows = within(screen.getByTestId("graph-table")).getAllByRole("row");
    expect(rows[1]).toHaveTextContent("Misi A");
    await userEvent.click(within(screen.getByTestId("graph-table")).getByRole("button", { name: "Kopi" }));
    expect(await screen.findByRole("heading", { name: "Kopi", level: 2 })).toBeInTheDocument();
  });

  it("Ask the Brain: label MOCK, jawaban bersitasi, filter misi diteruskan", async () => {
    const fetchMock = mockBackend({
      "POST /api/v1/brain/ask": () =>
        json(200, {
          question: "x", answer: "- Kopi Gayo ditanam di Aceh. [1]", provider: "mock-extractive-v1", mock: true,
          note: "MOCK ekstraktif: tanpa LLM.",
          citations: [{ n: 1, path: "03-knowledge/kopi.md", title: "Kopi", trust: "unverified", excerpt: "Kopi Gayo ditanam di Aceh." }],
        }),
    });
    renderAt("/brain", operator);
    await userEvent.selectOptions(await screen.findByLabelText("Filter misi"), "a");
    await userEvent.click(screen.getByRole("button", { name: "Ask the Brain" }));
    await userEvent.type(screen.getByLabelText("Pertanyaan untuk Brain"), "Di mana kopi Gayo?");
    await userEvent.click(screen.getByTestId("ask-submit"));
    const answer = await screen.findByTestId("ask-answer");
    expect(answer).toHaveTextContent("MOCK");
    expect(answer).toHaveTextContent("Kopi Gayo ditanam di Aceh. [1]");
    expect(within(screen.getByTestId("ask-citations")).getByText("(belum terverifikasi)")).toBeInTheDocument();
    expect(screen.getByTestId("mission-memory-hint")).toHaveTextContent("misi a");
    const call = fetchMock.mock.calls.find(([u]) => String(u).includes("/brain/ask"));
    expect(JSON.parse(String(call?.[1]?.body))).toEqual({ question: "Di mana kopi Gayo?", mission: "a" });
  });

  it("Memory Inbox: Manager menyetujui usulan; operator hanya melihat", async () => {
    let status = "pending";
    const fetchMock = mockBackend({
      "GET /api/v1/brain/inbox": () =>
        json(200, status === "pending" ? [{ path: "_inbox/1-hook.md", title: "Usulan perubahan: 06-playbooks/hook.md", status, target: "06-playbooks/hook.md", agent: "ai-writer", created: null, decided_by: null }] : []),
      "POST /api/v1/brain/inbox/resolve": () => {
        status = "approved";
        return json(200, { path: "_inbox/1-hook.md", status: "approved", applied_to: "06-playbooks/hook.md" });
      },
    });
    const view = renderAt("/brain", operator);
    await userEvent.click(screen.getByRole("button", { name: "Memory Inbox" }));
    expect(await screen.findByTestId("inbox-item")).toHaveTextContent("06-playbooks/hook.md");
    expect(screen.queryByRole("button", { name: /^Setujui/ })).not.toBeInTheDocument();
    view.unmount();

    renderAt("/brain");
    await userEvent.click(screen.getByRole("button", { name: "Memory Inbox" }));
    await userEvent.click(await screen.findByRole("button", { name: /^Setujui Usulan/ }));
    expect(await screen.findByText("Usulan diterapkan ke 06-playbooks/hook.md.")).toBeInTheDocument();
    expect(await screen.findByTestId("inbox-empty")).toBeInTheDocument();
    const call = fetchMock.mock.calls.find(([u]) => String(u).includes("/inbox/resolve"));
    expect(JSON.parse(String(call?.[1]?.body))).toEqual({ path: "_inbox/1-hook.md", approve: true, note: "" });
  });

  it("Pin/Kunci/Arsip mengirim base_hash; operator tidak melihat tombolnya", async () => {
    const fetchMock = mockBackend({
      "POST /api/v1/brain/note/flags": () => json(200, { path: note.path, content_hash: "b".repeat(64), changes: ["kunci"] }),
    });
    renderAt(`/brain?path=${encodeURIComponent(note.path)}`);
    await userEvent.click(await screen.findByTestId("flag-lock"));
    expect(await screen.findByText("Diperbarui: kunci.")).toBeInTheDocument();
    const call = fetchMock.mock.calls.find(([u]) => String(u).includes("/note/flags"));
    expect(JSON.parse(String(call?.[1]?.body))).toEqual({ path: note.path, base_hash: HASH, locked: true });
  });

  it("operator: tanpa Pin/Export/Keeper; Timeline menampilkan commit", async () => {
    mockBackend({
      "GET /api/v1/brain/timeline": () =>
        json(200, [{ commit: "c".repeat(40), short: "ccccccc", author: "manager", date: "2026-12-09T10:00:00Z", message: "brain: ubah 03-knowledge/kopi.md", files: ["03-knowledge/kopi.md"], file_count: 1 }]),
    });
    renderAt(`/brain?path=${encodeURIComponent(note.path)}`, operator);
    await screen.findByRole("heading", { name: "Kopi", level: 2 });
    expect(screen.queryByTestId("flag-pin")).not.toBeInTheDocument();
    expect(screen.queryByTestId("export-zip")).not.toBeInTheDocument();
    expect(screen.queryByTestId("run-keeper")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Agent Mind" })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Timeline" }));
    expect(await screen.findByTestId("timeline-entry")).toHaveTextContent("ubah 03-knowledge/kopi.md");
  });

  it("Agent Mind View menampilkan token & bagian konteks; Brain Keeper melaporkan hasil", async () => {
    mockBackend({
      "GET /api/v1/employees": () => json(200, [{ id: "e1", code: "ai-writer", name: "Rina", title: "Writer" }]),
      "GET /api/v1/brain/mind": () =>
        json(200, [{ id: "s1", created_at: "2026-12-09T10:00:00Z", purpose: "task_run", agent: "ai-writer", mission: "a", task_path: null, provider: "mock", model: "mock-1", token_budget: 4000, token_estimate: 1000, sections: [] }]),
      "GET /api/v1/brain/mind/s1": () =>
        json(200, { id: "s1", created_at: null, purpose: "task_run", agent: "ai-writer", mission: "a", task_path: null, provider: "mock", model: "mock-1", token_budget: 4000, token_estimate: 1000, content: "## Pengetahuan\nKopi", sections: [{ key: "knowledge", title: "Pengetahuan relevan", tokens: 300, items: [{ path: note.path, title: "Kopi", trust: "verified", reason: "relevan" }] }] }),
      "POST /api/v1/brain/keeper/run": () => json(200, { path: "07-daily/2026-12-10-brain-keeper.md", changes: 4, stale: 1, duplicates: 0, inbox: 2 }),
    });
    renderAt("/brain");
    await userEvent.click(screen.getByRole("button", { name: "Agent Mind" }));
    await userEvent.click(await screen.findByTestId("mind-item"));
    expect(await screen.findByTestId("mind-tokens")).toHaveTextContent("25%");
    expect(screen.getByTestId("mind-detail")).toHaveTextContent("Pengetahuan relevan");
    expect(screen.getByTestId("mind-detail")).toHaveTextContent("MOCK");
    await userEvent.click(screen.getByTestId("run-keeper"));
    expect(await screen.findByText(/Brain Keeper: 4 perubahan 24 jam, 2 usulan menunggu/)).toBeInTheDocument();
  });
});
