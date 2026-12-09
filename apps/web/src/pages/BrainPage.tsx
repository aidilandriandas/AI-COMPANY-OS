import { useCallback, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { AskPanel } from "../components/brain/AskPanel";
import { ContextPanel } from "../components/brain/ContextPanel";
import { GraphPanel } from "../components/brain/GraphPanel";
import { InboxPanel } from "../components/brain/InboxPanel";
import { MindPanel } from "../components/brain/MindPanel";
import { TimelinePanel } from "../components/brain/TimelinePanel";
import { FileTree, type TreeFilter } from "../components/brain/FileTree";
import { HealthPanel } from "../components/brain/HealthPanel";
import { HistoryPanel } from "../components/brain/HistoryPanel";
import { NoteEditor } from "../components/brain/NoteEditor";
import { NoteViewer } from "../components/brain/NoteViewer";
import { SearchPanel } from "../components/brain/SearchPanel";
import { TYPE_LABELS } from "../components/brain/labels";
import { Alert, Button } from "../components/ui";
import { api } from "../services/api";
import { useAuthStore } from "../stores/authStore";
import type { BrainFacets, BrainHealth, BrainNote, BrainTreeNode } from "../types/api";

type Tab = "note" | "search" | "ask" | "graph" | "mind" | "inbox" | "timeline" | "health" | "context";
type NoteMode = "view" | "edit" | "new" | "history";

const NEW_NOTE_TEMPLATE = "---\ntags: []\n---\n# Judul catatan\n\nTulis isi di sini. Tautkan catatan lain dengan [[nama-catatan]].\n";

function slugify(text: string): string {
  return (
    text
      .toLowerCase()
      .normalize("NFKD")
      .replace(/[^\w\s-]/g, "")
      .trim()
      .replace(/[\s_]+/g, "-")
      .slice(0, 60) || "catatan-baru"
  );
}

/** Catatan baru dari [[tautan]] yang belum ada: path eksplisit dipakai apa adanya, nama saja dibuat di folder catatan asal. */
export function pathForNewLink(sourcePath: string, target: string): string {
  const clean = target.trim().replace(/\\/g, "/").replace(/^\/+/, "");
  if (clean.includes("/")) {
    const parts = clean.split("/");
    const name = slugify(parts.pop() ?? "").replace(/\.md$/, "");
    return `${parts.join("/")}/${name}.md`;
  }
  const folder = sourcePath.includes("/") ? sourcePath.slice(0, sourcePath.lastIndexOf("/")) : "03-knowledge";
  return `${folder}/${slugify(clean)}.md`;
}

export function BrainPage() {
  const canWrite = useAuthStore((s) => s.can("brain:write"));
  const [params, setParams] = useSearchParams();
  const selected = params.get("path");
  const [tab, setTab] = useState<Tab>(selected ? "note" : "health");
  const [mode, setMode] = useState<NoteMode>("view");
  const [tree, setTree] = useState<BrainTreeNode[] | null>(null);
  const [facets, setFacets] = useState<BrainFacets | null>(null);
  const [filter, setFilter] = useState<TreeFilter>({ type: "", mission: "", tag: "" });
  const [note, setNote] = useState<BrainNote | null>(null);
  const [health, setHealth] = useState<BrainHealth | null>(null);
  const [newPath, setNewPath] = useState("03-knowledge/catatan-baru.md");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [syncing, setSyncing] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const canReadMissions = useAuthStore((s) => s.can("missions:read"));

  const loadTree = useCallback(async () => {
    try {
      const [t, f] = await Promise.all([api.brain.tree(), api.brain.facets()]);
      setTree(t);
      setFacets(f);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }, []);

  const loadHealth = useCallback(async () => {
    try {
      setHealth(await api.brain.health());
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }, []);

  const loadNote = useCallback(async (path: string) => {
    setError(null);
    try {
      setNote(await api.brain.note(path));
    } catch (e) {
      setNote(null);
      setError(e instanceof Error ? e.message : String(e));
    }
  }, []);

  useEffect(() => {
    void loadTree();
    void loadHealth();
  }, [loadTree, loadHealth]);

  useEffect(() => {
    if (selected) void loadNote(selected);
    else setNote(null);
  }, [selected, loadNote]);

  function openNote(path: string) {
    setNotice(null);
    setMode("view");
    setTab("note");
    setParams({ path });
  }

  function startNew(path = "03-knowledge/catatan-baru.md") {
    setNotice(null);
    setError(null);
    setNewPath(path);
    setMode("new");
    setTab("note");
  }

  async function onSaved(path: string) {
    setNotice("Tersimpan. Perubahan tercatat di riwayat versi dan audit log.");
    setMode("view");
    await loadTree();
    void loadHealth();
    if (path === selected) await loadNote(path);
    else setParams({ path });
  }

  async function onDelete() {
    if (!note) return;
    const ok = window.confirm(
      `Hapus "${note.title}" dari Brain?\n\nFile dihapus dari vault dan indeks. Riwayat versinya tetap ada di Git vault, dan tindakan ini tercatat di audit log.`,
    );
    if (!ok) return;
    try {
      await api.brain.remove(note.path, note.content_hash);
      setNotice(`Catatan ${note.path} dihapus.`);
      setParams({});
      await loadTree();
      void loadHealth();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }

  async function onSync() {
    setSyncing(true);
    setError(null);
    try {
      const r = await api.brain.sync();
      setNotice(
        r.error
          ? `Sinkronisasi: ${r.error}`
          : `Sinkronisasi selesai: ${r.added} baru, ${r.updated} diubah, ${r.removed} dihapus` +
              (r.secret_flagged ? `, ${r.secret_flagged} berisi rahasia (tidak diindeks)` : "") +
              ".",
      );
      await loadTree();
      await loadHealth();
      if (selected) await loadNote(selected);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setSyncing(false);
    }
  }

  async function onFlags(flags: { pinned?: boolean; locked?: boolean; archived?: boolean }) {
    if (!note) return;
    setError(null);
    try {
      const r = await api.brain.flags({ path: note.path, base_hash: note.content_hash, ...flags });
      setNotice(r.changes.length ? `Diperbarui: ${r.changes.join(", ")}.` : "Tidak ada perubahan.");
      await loadNote(note.path);
      await loadTree();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }

  async function onExport() {
    setBusy("export");
    setError(null);
    try {
      const { blob, filename } = await api.brain.exportZip();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      a.click();
      URL.revokeObjectURL(url);
      setNotice(`Ekspor ZIP siap (${filename}). Ekstrak lalu buka folder brain/ sebagai vault Obsidian.`);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(null);
    }
  }

  async function onKeeper() {
    setBusy("keeper");
    setError(null);
    try {
      const r = await api.brain.runKeeper();
      setNotice(
        `Brain Keeper: ${r.changes} perubahan 24 jam, ${r.inbox} usulan menunggu, ${r.stale} catatan usang, ${r.duplicates} duplikat. Ringkasan: ${r.path}`,
      );
      await loadTree();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(null);
    }
  }

  const tabClass = (t: Tab) =>
    `rounded-lg px-3 py-1.5 text-sm ${tab === t ? "bg-indigo-500/15 text-indigo-200" : "text-slate-400 hover:bg-slate-800/60 hover:text-slate-200"}`;

  const select = (key: keyof TreeFilter, label: string, values: string[], render?: (v: string) => string) => (
    <select
      value={filter[key]}
      onChange={(e) => setFilter({ ...filter, [key]: e.target.value })}
      aria-label={`Filter ${label}`}
      className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2 py-1.5 text-xs text-slate-200"
    >
      <option value="">Semua {label}</option>
      {values.map((v) => (
        <option key={v} value={v}>
          {render ? render(v) : v}
        </option>
      ))}
    </select>
  );

  return (
    <div className="grid gap-4 lg:grid-cols-[290px_1fr]">
      <aside className="space-y-3 rounded-xl border border-slate-800 bg-slate-900/50 p-3">
        <div className="flex flex-wrap gap-2">
          {canWrite && (
            <Button variant="primary" onClick={() => startNew()}>
              + Catatan baru
            </Button>
          )}
          {canWrite && (
            <Button onClick={() => void onSync()} disabled={syncing} title="Pindai perubahan dari Obsidian & perbarui indeks">
              {syncing ? "Menyinkronkan…" : "Sinkronkan"}
            </Button>
          )}
          {canWrite && (
            <Button onClick={() => void onKeeper()} disabled={busy !== null} data-testid="run-keeper" title="Ringkasan harian Brain Keeper ke 07-daily/">
              {busy === "keeper" ? "Brain Keeper…" : "Brain Keeper"}
            </Button>
          )}
          {canWrite && (
            <Button onClick={() => void onExport()} disabled={busy !== null} data-testid="export-zip" title="Unduh seluruh vault sebagai ZIP (kompatibel Obsidian)">
              {busy === "export" ? "Mengekspor…" : "Export ZIP"}
            </Button>
          )}
        </div>
        {facets && (
          <div className="grid gap-1.5">
            {select("type", "tipe", facets.types, (t) => TYPE_LABELS[t] ?? t)}
            {select("mission", "misi", facets.missions)}
            {select("tag", "tag", facets.tags, (t) => `#${t}`)}
          </div>
        )}
        <div className="max-h-[70vh] overflow-auto">
          {tree === null ? (
            <p className="text-sm text-slate-500">Memuat vault…</p>
          ) : (
            <FileTree nodes={tree} selected={selected} filter={filter} onSelect={openNote} />
          )}
        </div>
      </aside>

      <section className="min-w-0 space-y-4 rounded-xl border border-slate-800 bg-slate-900/30 p-4">
        <nav className="flex flex-wrap gap-1" aria-label="Bagian Brain Explorer">
          <button type="button" className={tabClass("note")} onClick={() => setTab("note")}>
            Catatan
          </button>
          <button type="button" className={tabClass("search")} onClick={() => setTab("search")}>
            Cari
          </button>
          <button type="button" className={tabClass("ask")} onClick={() => setTab("ask")}>
            Ask the Brain
          </button>
          <button type="button" className={tabClass("graph")} onClick={() => setTab("graph")}>
            Graph
          </button>
          {canReadMissions && (
            <button type="button" className={tabClass("mind")} onClick={() => setTab("mind")}>
              Agent Mind
            </button>
          )}
          <button type="button" className={tabClass("inbox")} onClick={() => setTab("inbox")}>
            Memory Inbox
          </button>
          <button type="button" className={tabClass("timeline")} onClick={() => setTab("timeline")}>
            Timeline
          </button>
          <button type="button" className={tabClass("health")} onClick={() => { setTab("health"); void loadHealth(); }}>
            Brain Health
          </button>
          <button type="button" className={tabClass("context")} onClick={() => setTab("context")}>
            Context Builder
          </button>
        </nav>

        {notice && <Alert tone="success">{notice}</Alert>}
        {error && <Alert>{error}</Alert>}

        {tab === "note" && mode === "new" && (
          <NoteEditor
            key={`new-${newPath}`}
            isNew
            initialPath={newPath}
            initialContent={NEW_NOTE_TEMPLATE.replace("Judul catatan", newPath.split("/").pop()?.replace(/\.md$/, "") ?? "Judul")}
            baseHash={null}
            onSaved={(p) => void onSaved(p)}
            onCancel={() => setMode("view")}
            onReload={() => setMode("view")}
          />
        )}
        {tab === "note" && mode !== "new" && !note && (
          <p className="text-sm text-slate-500">Pilih catatan di panel kiri, atau gunakan Cari.</p>
        )}
        {tab === "note" && mode === "view" && note && (
          <NoteViewer
            note={note}
            onOpenNote={openNote}
            onCreateFromLink={canWrite ? (target) => startNew(pathForNewLink(note.path, target)) : undefined}
            onEdit={() => {
              setNotice(null);
              setMode("edit");
            }}
            onHistory={() => setMode("history")}
            onDelete={() => void onDelete()}
            onFlags={canWrite ? (f) => void onFlags(f) : undefined}
          />
        )}
        {tab === "note" && mode === "edit" && note && (
          <NoteEditor
            key={`edit-${note.path}-${note.content_hash}`}
            isNew={false}
            initialPath={note.path}
            initialContent={note.content}
            baseHash={note.content_hash}
            onSaved={(p) => void onSaved(p)}
            onCancel={() => setMode("view")}
            onReload={() => {
              setMode("view");
              void loadNote(note.path);
            }}
          />
        )}
        {tab === "note" && mode === "history" && note && (
          <div className="space-y-3">
            <Button onClick={() => setMode("view")}>← Kembali ke catatan</Button>
            <HistoryPanel
              path={note.path}
              currentHash={note.content_hash}
              canRestore={canWrite}
              onRestored={() => void onSaved(note.path)}
            />
          </div>
        )}
        {tab === "search" && (
          <SearchPanel
            onOpenNote={openNote}
            filters={{ type: filter.type || undefined, mission: filter.mission || undefined, tag: filter.tag || undefined }}
          />
        )}
        {tab === "health" && (health ? <HealthPanel health={health} onOpenNote={openNote} /> : <p className="text-sm text-slate-500">Memuat…</p>)}
        {tab === "context" && <ContextPanel onOpenNote={openNote} />}
        {tab === "ask" && <AskPanel mission={filter.mission || undefined} onOpenNote={openNote} />}
        {tab === "graph" && <GraphPanel mission={filter.mission || undefined} onOpenNote={openNote} />}
        {tab === "mind" && <MindPanel onOpenNote={openNote} />}
        {tab === "inbox" && <InboxPanel canWrite={canWrite} onOpenNote={openNote} onChanged={() => void loadTree()} />}
        {tab === "timeline" && <TimelinePanel mission={filter.mission || undefined} onOpenNote={openNote} />}
        {filter.mission && ["ask", "graph", "timeline"].includes(tab) && (
          <p className="text-xs text-slate-500" data-testid="mission-memory-hint">
            Mission Memory: tampilan dibatasi ke misi {filter.mission} (filter misi di panel kiri).
          </p>
        )}
      </section>
    </div>
  );
}
