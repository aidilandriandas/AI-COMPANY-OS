import type { BrainHealth } from "../../types/api";
import { formatDateTime } from "../ui";
import { TYPE_LABELS, formatBytes } from "./labels";

function Stat({ label, value, tone = "text-slate-100" }: { label: string; value: string | number; tone?: string }) {
  return (
    <div className="rounded-lg border border-slate-800 bg-slate-900/40 px-3 py-2">
      <div className="text-xs text-slate-500">{label}</div>
      <div className={`text-lg font-semibold ${tone}`}>{value}</div>
    </div>
  );
}

function PathList({ title, paths, onOpenNote }: { title: string; paths: string[]; onOpenNote: (p: string) => void }) {
  if (paths.length === 0) return null;
  return (
    <div>
      <h4 className="mb-1 text-xs font-medium uppercase tracking-wide text-slate-500">{title}</h4>
      <ul className="space-y-0.5 text-sm">
        {paths.map((p) => (
          <li key={p}>
            <button type="button" className="wikilink font-mono text-xs" onClick={() => onOpenNote(p)}>
              {p}
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function HealthPanel({ health, onOpenNote }: { health: BrainHealth; onOpenNote: (p: string) => void }) {
  const { vault, index, embeddings, versioning, sync } = health;
  const coverage = embeddings.embeddable_notes ? Math.round((embeddings.embedded_notes / embeddings.embeddable_notes) * 100) : 100;
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-2 md:grid-cols-4">
        <Stat label="Catatan terindeks" value={index.notes} />
        <Stat label="Ukuran vault" value={formatBytes(vault.size_bytes)} />
        <Stat label="Embedding" value={`${coverage}%`} tone={coverage === 100 ? "text-emerald-300" : "text-amber-300"} />
        <Stat
          label="Berisi rahasia"
          value={index.secret_flagged.length}
          tone={index.secret_flagged.length ? "text-rose-300" : "text-emerald-300"}
        />
      </div>

      <div className="grid gap-4 md:grid-cols-2">
        <section className="space-y-1 text-sm">
          <h3 className="text-sm font-medium text-slate-300">Indeks</h3>
          <p className="text-slate-400">
            {Object.entries(index.by_type)
              .map(([t, n]) => `${TYPE_LABELS[t] ?? t}: ${n}`)
              .join(" · ") || "Belum ada catatan."}
          </p>
          <p className="text-slate-400">File belum terindeks: {index.not_indexed} · Tautan belum terhubung: {index.unresolved_links}</p>
          <p className="text-slate-400">Catatan basi (aktif, &gt;90 hari tidak diubah): {index.stale.length}</p>
          <p className="text-slate-400">Duplikat isi: {index.duplicates.length}</p>
        </section>
        <section className="space-y-1 text-sm">
          <h3 className="text-sm font-medium text-slate-300">Embedding</h3>
          <p className="text-slate-400">
            Provider {embeddings.provider}
            {embeddings.model ? ` · model ${embeddings.model}` : " · tidak tersedia (hanya pencarian keyword)"}
            {embeddings.is_mock && " · MOCK"}
          </p>
          <p className="text-slate-400">
            {embeddings.embedded_notes}/{embeddings.embeddable_notes} catatan · menunggu re-index: {embeddings.pending}
          </p>
          {Object.keys(embeddings.models).length > 1 && (
            <p className="text-amber-300">Re-index berjalan: {Object.entries(embeddings.models).map(([m, n]) => `${m} (${n})`).join(", ")}</p>
          )}
        </section>
        <section className="space-y-1 text-sm">
          <h3 className="text-sm font-medium text-slate-300">Versi (Git vault)</h3>
          {!versioning.enabled && <p className="text-slate-400">Nonaktif (BRAIN_GIT_VERSIONING=false).</p>}
          {versioning.enabled && !versioning.git_available && <p className="text-amber-300">git tidak ditemukan — pasang Git agar riwayat versi aktif.</p>}
          {versioning.last_commit && (
            <p className="text-slate-400">
              Terakhir: <span className="font-mono">{versioning.last_commit.short}</span> {versioning.last_commit.message} ·{" "}
              {formatDateTime(versioning.last_commit.date)}
            </p>
          )}
          <p className="text-slate-400">Perubahan belum di-commit: {versioning.uncommitted_changes}</p>
        </section>
        <section className="space-y-1 text-sm">
          <h3 className="text-sm font-medium text-slate-300">Sinkronisasi Obsidian</h3>
          <p className="text-slate-400">
            {sync.watcher_enabled ? `Otomatis setiap ${sync.interval_seconds} detik` : "Otomatis nonaktif — gunakan tombol Sinkronkan"}
          </p>
          {sync.last ? (
            <p className="text-slate-400">
              Terakhir {formatDateTime(sync.last.finished_at)}: +{sync.last.added} baru, {sync.last.updated} diubah, {sync.last.removed} dihapus
            </p>
          ) : (
            <p className="text-slate-500">Belum ada sinkronisasi sejak backend berjalan.</p>
          )}
        </section>
      </div>

      <PathList title="Berisi kemungkinan rahasia (tidak diindeks)" paths={index.secret_flagged} onOpenNote={onOpenNote} />
      <PathList title="Frontmatter rusak" paths={index.frontmatter_errors} onOpenNote={onOpenNote} />
      <PathList title="Catatan basi" paths={index.stale} onOpenNote={onOpenNote} />
      <PathList title="Duplikat" paths={index.duplicates.flat()} onOpenNote={onOpenNote} />
      <p className="text-xs text-slate-500">Vault: {vault.path}</p>
    </div>
  );
}
