import { useState } from "react";
import { ApiError, api } from "../../services/api";
import type { BrainPreview } from "../../types/api";
import { Alert, Button } from "../ui";
import { DiffView } from "./DiffView";
import { Markdown } from "./Markdown";
import { SECRET_KIND_LABELS } from "./labels";

const FRONTMATTER_RE = /^---[ \t]*\r?\n[\s\S]*?\r?\n---[ \t]*(?:\r?\n|$)/;

interface Props {
  isNew: boolean;
  initialPath: string;
  initialContent: string;
  baseHash: string | null;
  onSaved: (path: string) => void;
  onCancel: () => void;
  onReload: () => void;
}

type Tab = "write" | "preview" | "diff";

export function NoteEditor({ isNew, initialPath, initialContent, baseHash, onSaved, onCancel, onReload }: Props) {
  const [path, setPath] = useState(initialPath);
  const [content, setContent] = useState(initialContent);
  const [message, setMessage] = useState("");
  const [tab, setTab] = useState<Tab>("write");
  const [preview, setPreview] = useState<BrainPreview | null>(null);
  const [previewedFor, setPreviewedFor] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [conflictPath, setConflictPath] = useState<string | null>(null);

  const dirty = content !== initialContent || path !== initialPath;
  const previewFresh = preview !== null && previewedFor === `${path}\u0000${content}`;
  const canSave = previewFresh && preview.errors.length === 0 && dirty && !busy;

  async function runPreview(next: Tab = "diff") {
    setBusy(true);
    setError(null);
    try {
      const result = await api.brain.preview(path, content);
      setPreview(result);
      setPreviewedFor(`${path}\u0000${content}`);
      setTab(next);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  async function save(targetPath = path, hash: string | null = isNew ? null : baseHash) {
    setBusy(true);
    setError(null);
    setConflictPath(null);
    try {
      const result = await api.brain.save({ path: targetPath, content, base_hash: hash, message });
      onSaved(result.path);
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) {
        setConflictPath(typeof e.data.conflict_path === "string" ? e.data.conflict_path : null);
      }
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  const tabClass = (t: Tab) =>
    `rounded-md px-3 py-1 text-sm ${tab === t ? "bg-slate-800 text-slate-100" : "text-slate-400 hover:text-slate-200"}`;

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-end gap-3">
        <label className="block min-w-[18rem] flex-1 text-sm">
          <span className="mb-1 block text-slate-400">Path catatan</span>
          <input
            value={path}
            onChange={(e) => setPath(e.target.value)}
            disabled={!isNew}
            aria-label="Path catatan"
            className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 font-mono text-sm text-slate-100 outline-none focus:border-indigo-400 disabled:opacity-60"
          />
        </label>
        <label className="block min-w-[14rem] flex-1 text-sm">
          <span className="mb-1 block text-slate-400">Keterangan perubahan (opsional)</span>
          <input
            value={message}
            onChange={(e) => setMessage(e.target.value)}
            maxLength={200}
            className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 outline-none focus:border-indigo-400"
          />
        </label>
      </div>

      <div className="flex items-center gap-1 border-b border-slate-800 pb-2" role="tablist">
        <button type="button" role="tab" aria-selected={tab === "write"} className={tabClass("write")} onClick={() => setTab("write")}>
          Tulis
        </button>
        <button type="button" role="tab" aria-selected={tab === "preview"} className={tabClass("preview")} onClick={() => setTab("preview")}>
          Pratinjau
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === "diff"}
          className={tabClass("diff")}
          onClick={() => void runPreview("diff")}
        >
          Perubahan
        </button>
      </div>

      {tab === "write" && (
        <textarea
          value={content}
          onChange={(e) => setContent(e.target.value)}
          spellCheck={false}
          aria-label="Isi catatan (Markdown)"
          className="h-[28rem] w-full resize-y rounded-lg border border-slate-700 bg-slate-950 p-3 font-mono text-sm leading-6 text-slate-100 outline-none focus:border-indigo-400"
        />
      )}
      {tab === "preview" && (
        <div className="min-h-[12rem] rounded-xl border border-slate-800 bg-slate-900/40 p-4">
          <Markdown body={content.replace(FRONTMATTER_RE, "")} links={[]} onOpenNote={() => undefined} />
        </div>
      )}
      {tab === "diff" && preview && (
        <div className="space-y-2">
          <p className="text-xs text-slate-400">
            Diff terhadap file saat ini setelah frontmatter dinormalisasi (id, created, updated diisi otomatis):{" "}
            <span className="text-emerald-300">+{preview.lines_added}</span>{" "}
            <span className="text-rose-300">−{preview.lines_removed}</span>
          </p>
          <DiffView diff={preview.diff} />
        </div>
      )}

      {preview && previewFresh && preview.secret_findings.length > 0 && (
        <Alert>
          Terdeteksi kemungkinan rahasia di baris {preview.secret_findings.map((f) => f.line).join(", ")} (
          {[...new Set(preview.secret_findings.map((f) => SECRET_KIND_LABELS[f.kind] ?? f.kind))].join(", ")}). Rahasia
          dilarang disimpan di Brain — simpan di Settings/.env.
        </Alert>
      )}
      {preview &&
        previewFresh &&
        preview.errors
          .filter((m) => preview.secret_findings.length === 0 || !m.includes("rahasia"))
          .map((m) => <Alert key={m}>{m}</Alert>)}
      {preview && previewFresh && preview.warnings.map((m) => <Alert key={m} tone="info">{m}</Alert>)}
      {error && <Alert>{error}</Alert>}
      {conflictPath && (
        <div className="flex flex-wrap gap-2">
          <Button onClick={onReload}>Muat versi terbaru (buang perubahan saya)</Button>
          <Button variant="primary" onClick={() => void save(conflictPath, null)} disabled={busy}>
            Simpan sebagai salinan konflik
          </Button>
        </div>
      )}

      <div className="flex flex-wrap items-center gap-2">
        {!previewFresh ? (
          <Button variant="primary" onClick={() => void runPreview("diff")} disabled={busy || !dirty}>
            {busy ? "Memeriksa…" : "Lihat perubahan"}
          </Button>
        ) : (
          <Button variant="primary" onClick={() => void save()} disabled={!canSave}>
            {busy ? "Menyimpan…" : isNew ? "Buat catatan" : "Simpan"}
          </Button>
        )}
        <Button onClick={onCancel} disabled={busy}>
          Batal
        </Button>
        <span className="text-xs text-slate-500">
          {dirty
            ? previewFresh
              ? "Perubahan sudah diperiksa. Setiap simpan tercatat di riwayat versi & audit log."
              : "Periksa perubahan (diff & secret scan) sebelum menyimpan."
            : "Belum ada perubahan."}
        </span>
      </div>
    </div>
  );
}
