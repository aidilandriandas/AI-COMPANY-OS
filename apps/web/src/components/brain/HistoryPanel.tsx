import { useEffect, useState } from "react";
import { api } from "../../services/api";
import type { BrainCommit, BrainVersion } from "../../types/api";
import { Alert, Button, formatDateTime } from "../ui";
import { DiffView } from "./DiffView";

interface Props {
  path: string;
  currentHash: string | null;
  canRestore: boolean;
  onRestored: () => void;
}

export function HistoryPanel({ path, currentHash, canRestore, onRestored }: Props) {
  const [commits, setCommits] = useState<BrainCommit[] | null>(null);
  const [version, setVersion] = useState<BrainVersion | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setCommits(null);
    setVersion(null);
    setError(null);
    api.brain
      .history(path)
      .then((items) => !cancelled && setCommits(items))
      .catch((e: Error) => !cancelled && setError(e.message));
    return () => {
      cancelled = true;
    };
  }, [path]);

  async function open(commit: string) {
    setError(null);
    try {
      setVersion(await api.brain.version(path, commit));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }

  async function restore(commit: string) {
    if (!window.confirm(`Kembalikan catatan ke versi ${commit.slice(0, 7)}? Versi saat ini tetap tersimpan di riwayat.`)) return;
    setBusy(true);
    setError(null);
    try {
      await api.brain.restore(path, commit, currentHash);
      onRestored();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid gap-4 lg:grid-cols-[320px_1fr]">
      <div>
        <p className="mb-2 font-mono text-xs text-slate-500">{path}</p>
        {error && <Alert>{error}</Alert>}
        {commits === null && !error && <p className="text-sm text-slate-500">Memuat riwayat…</p>}
        {commits?.length === 0 && <p className="text-sm text-slate-500">Belum ada riwayat versi untuk catatan ini.</p>}
        <ol className="space-y-1">
          {commits?.map((c, i) => (
            <li key={c.commit}>
              <button
                type="button"
                onClick={() => void open(c.commit)}
                className={`w-full rounded-lg border px-3 py-2 text-left text-sm ${
                  version?.commit === c.commit ? "border-indigo-400/60 bg-indigo-500/10" : "border-slate-800 hover:bg-slate-800/60"
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono text-xs text-slate-400">{c.short}</span>
                  {i === 0 && <span className="text-[11px] text-emerald-300">terbaru</span>}
                </div>
                <div className="truncate text-slate-200">{c.message}</div>
                <div className="text-xs text-slate-500">
                  {c.author} · {formatDateTime(c.date)}
                </div>
              </button>
            </li>
          ))}
        </ol>
      </div>
      <div className="min-w-0 space-y-3">
        {!version && <p className="text-sm text-slate-500">Pilih versi untuk melihat perubahan dan isinya.</p>}
        {version && (
          <>
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="text-sm font-medium text-slate-200">Perubahan di versi {version.commit.slice(0, 7)}</h3>
              {canRestore && commits?.[0]?.commit !== version.commit && (
                <Button variant="primary" onClick={() => void restore(version.commit)} disabled={busy}>
                  {busy ? "Me-restore…" : "Restore versi ini"}
                </Button>
              )}
            </div>
            <DiffView diff={version.diff} emptyText="Tidak ada diff (mis. versi berisi data sensitif disembunyikan)." />
            <details>
              <summary className="cursor-pointer text-sm text-slate-400">Isi lengkap versi ini</summary>
              <pre className="mt-2 max-h-96 overflow-auto whitespace-pre-wrap rounded-lg border border-slate-800 bg-slate-950 p-3 text-xs text-slate-300">
                {version.content}
              </pre>
            </details>
          </>
        )}
      </div>
    </div>
  );
}
