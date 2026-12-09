import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import {
  CONTENT_STATUS_LABELS,
  ContentStatusBadge,
  downloadAsset,
  formatBytes,
  formatSeconds,
  MockTag,
  QcScore,
  Thumbnail,
  useMediaUrl,
} from "../components/content/ContentParts";
import { RealtimeBadge, RunStatusBadge } from "../components/orchestration/RunParts";
import { Alert, Button, Card, formatDateTime } from "../components/ui";
import { useAutoRefresh } from "../hooks/useAutoRefresh";
import { api, ApiError } from "../services/api";
import { useRealtime } from "../services/realtime";
import { useAuthStore } from "../stores/authStore";
import { useMissionStore } from "../stores/missionStore";
import type { ContentDetail, ContentFactInput, ContentStatus, ContentSummary, ContentTools } from "../types/api";

type Filter = "all" | ContentStatus;
const FILTERS: Filter[] = ["all", "producing", "ready_for_review", "approved", "published", "rejected", "qc_failed", "failed", "archived"];
const EMPTY_FACT: ContentFactInput = { claim: "", source_url: "", source_title: "", important: true };

// ---------------------------------------------------------------------------- tools

function ToolsCard({ tools }: { tools: ContentTools | null }) {
  if (!tools) return <Card title="Alat produksi">Memuat…</Card>;
  return (
    <Card title="Alat produksi">
      <div className="grid gap-2 text-xs text-slate-300 sm:grid-cols-2 xl:grid-cols-4" data-testid="content-tools">
        <div>
          <div className="text-slate-500">Render</div>
          {tools.ffmpeg.available ? (
            <span className="text-emerald-300">{tools.ffmpeg.version?.split(" ").slice(0, 3).join(" ")} · preset {tools.render_preset}</span>
          ) : (
            <span className="text-rose-300">FFmpeg tidak ditemukan — pasang FFmpeg atau isi FFMPEG_PATH</span>
          )}
        </div>
        <div data-testid="tts-tool">
          <div className="text-slate-500">Suara (TTS)</div>
          {tools.tts.mock ? <MockTag /> : null} <span className={tools.tts.mock ? "text-amber-300" : "text-emerald-300"}>{tools.tts.label}</span>
          <div className="text-slate-500">{tools.tts.detail}</div>
        </div>
        <div>
          <div className="text-slate-500">Naskah · Metadata · Riset web</div>
          <MockTag /> <span>template (tanpa LLM)</span>
          {tools.search.mock && <div className="text-slate-500">Pencarian web MOCK — fakta dari brief Manager</div>}
        </div>
        <div>
          <div className="text-slate-500">File video</div>
          <code className="text-slate-200">{tools.storage_videos_path}/</code> · {formatBytes(tools.storage_videos_bytes)}
        </div>
      </div>
    </Card>
  );
}

// ---------------------------------------------------------------------------- create form

function CreateForm({ onCreated, onCancel }: { onCreated: (d: ContentDetail) => void; onCancel: () => void }) {
  const { missions, selectedId } = useMissionStore();
  const factories = missions.filter((m) => m.template_key === "content-factory" && m.status === "running");
  const [missionId, setMissionId] = useState<string>(
    factories.find((m) => m.id === selectedId)?.id ?? factories[0]?.id ?? "",
  );
  const [title, setTitle] = useState("");
  const [topic, setTopic] = useState("");
  const [angle, setAngle] = useState("");
  const [facts, setFacts] = useState<ContentFactInput[]>([{ ...EMPTY_FACT }]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function setFact(i: number, patch: Partial<ContentFactInput>) {
    setFacts((list) => list.map((f, j) => (j === i ? { ...f, ...patch } : f)));
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const created = await api.content.create(missionId, {
        title,
        topic,
        angle,
        facts: facts.filter((f) => f.claim.trim()),
        platforms: [],
      });
      onCreated(created);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Gagal membuat produksi.");
    } finally {
      setBusy(false);
    }
  }

  if (!factories.length) {
    return (
      <Card title="Buat video">
        <Alert tone="info">
          Belum ada misi Content Factory yang berjalan. Buat misi dari template <b>Content Factory</b> di Mission Center, minta AI CEO
          menyusun rencana, lalu approve — tim produksi akan direkrut otomatis.
        </Alert>
        <div className="mt-2">
          <Button onClick={onCancel}>Tutup</Button>
        </div>
      </Card>
    );
  }

  return (
    <Card title="Buat video baru">
      <form onSubmit={submit} className="space-y-3 text-sm" data-testid="content-form">
        <div className="grid gap-3 md:grid-cols-2">
          <label className="block">
            <span className="text-xs text-slate-400">Misi</span>
            <select
              aria-label="Misi produksi"
              value={missionId}
              onChange={(e) => setMissionId(e.target.value)}
              className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1.5"
            >
              {factories.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.name}
                </option>
              ))}
            </select>
          </label>
          <label className="block">
            <span className="text-xs text-slate-400">Judul video</span>
            <input aria-label="Judul video" required minLength={3} maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)}
              className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1.5" />
          </label>
          <label className="block">
            <span className="text-xs text-slate-400">Topik</span>
            <input aria-label="Topik" maxLength={300} value={topic} onChange={(e) => setTopic(e.target.value)} placeholder="mis. Candi Borobudur"
              className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1.5" />
          </label>
          <label className="block">
            <span className="text-xs text-slate-400">Sudut cerita / kalimat pembuka (opsional)</span>
            <input aria-label="Sudut cerita" maxLength={300} value={angle} onChange={(e) => setAngle(e.target.value)}
              className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1.5" />
          </label>
        </div>
        <div>
          <div className="mb-1 text-xs text-slate-400">
            Klaim fakta + sumber. Hanya klaim bersumber URL yang masuk naskah; fakta penting tanpa sumber membuat QC gagal (hard-fail).
          </div>
          <div className="space-y-2">
            {facts.map((fact, i) => (
              <div key={i} className="grid gap-2 rounded border border-slate-800 p-2 md:grid-cols-[2fr_1.2fr_1fr_auto_auto]" data-testid="fact-row">
                <input aria-label={`Klaim ${i + 1}`} maxLength={400} value={fact.claim} onChange={(e) => setFact(i, { claim: e.target.value })}
                  placeholder="Klaim fakta" className="rounded border border-slate-700 bg-slate-950 px-2 py-1" />
                <input aria-label={`URL sumber ${i + 1}`} maxLength={500} value={fact.source_url} onChange={(e) => setFact(i, { source_url: e.target.value })}
                  placeholder="https://sumber…" className="rounded border border-slate-700 bg-slate-950 px-2 py-1" />
                <input aria-label={`Nama sumber ${i + 1}`} maxLength={200} value={fact.source_title} onChange={(e) => setFact(i, { source_title: e.target.value })}
                  placeholder="Nama sumber" className="rounded border border-slate-700 bg-slate-950 px-2 py-1" />
                <label className="flex items-center gap-1 text-xs text-slate-400">
                  <input type="checkbox" checked={fact.important} onChange={(e) => setFact(i, { important: e.target.checked })} /> penting
                </label>
                <Button type="button" onClick={() => setFacts((l) => l.filter((_, j) => j !== i))} aria-label={`Hapus klaim ${i + 1}`} disabled={facts.length === 1}>
                  ✕
                </Button>
              </div>
            ))}
          </div>
          <Button type="button" className="mt-2" onClick={() => setFacts((l) => [...l, { ...EMPTY_FACT }])} disabled={facts.length >= 8}>
            + Klaim
          </Button>
        </div>
        {error && <Alert>{error}</Alert>}
        <div className="flex gap-2">
          <Button variant="primary" type="submit" disabled={busy || !missionId}>
            {busy ? "Memulai…" : "Mulai produksi"}
          </Button>
          <Button type="button" onClick={onCancel}>
            Batal
          </Button>
        </div>
        <p className="text-xs text-slate-500">
          Tim AI menjalankan 9 tahap: riset → cek fakta → naskah → suara → visual → subtitle → render FFmpeg → QC → metadata. Video
          disimpan di <code>storage/videos/&lt;misi&gt;/&lt;judul&gt;/v1/</code>. Upload hanya terjadi setelah Manager menyetujui di Approval Center.
        </p>
      </form>
    </Card>
  );
}

// ---------------------------------------------------------------------------- detail

export type Tab = "progress" | "script" | "facts" | "qc" | "assets" | "metadata" | "versions";
const TABS: Record<Tab, string> = {
  progress: "Progres",
  script: "Naskah",
  facts: "Fakta & sumber",
  qc: "QC",
  assets: "Aset & hak",
  metadata: "Metadata",
  versions: "Versi",
};

function Player({ item }: { item: ContentDetail }) {
  const [quality, setQuality] = useState<"final" | "preview">("final");
  const [nonce, setNonce] = useState(0);
  const assetId = quality === "final" ? item.video_asset_id : item.preview_asset_id;
  const { url, error } = useMediaUrl(assetId, nonce);
  if (!item.video_asset_id) {
    return (
      <div className="flex aspect-[9/16] w-full max-w-[340px] flex-col items-center justify-center rounded-xl border border-dashed border-slate-700 bg-slate-950 p-4 text-center text-xs text-slate-400" data-testid="player-empty">
        {item.status === "producing" ? `Video sedang diproduksi (${item.stages_done}/${item.stages_total} tahap)…` : "Video belum dirender."}
      </div>
    );
  }
  return (
    <div className="w-full max-w-[340px] space-y-2">
      {url ? (
        <video
          key={url}
          src={url}
          controls
          playsInline
          preload="metadata"
          className="aspect-[9/16] w-full rounded-xl bg-black"
          data-testid="video-player"
          onError={() => setNonce((n) => n + 1)}
        />
      ) : (
        <div className="flex aspect-[9/16] w-full items-center justify-center rounded-xl bg-black text-xs text-slate-500">{error ? "Gagal memuat video" : "Memuat…"}</div>
      )}
      <div className="flex flex-wrap items-center gap-1.5 text-xs">
        <Button onClick={() => setQuality("final")} variant={quality === "final" ? "primary" : "default"}>
          Final 1080×1920
        </Button>
        <Button onClick={() => setQuality("preview")} variant={quality === "preview" ? "primary" : "default"} disabled={!item.preview_asset_id}>
          Preview ringan
        </Button>
        <Button onClick={() => item.video_asset_id && void downloadAsset(item.video_asset_id)} data-testid="download-video">
          ⬇ Unduh MP4
        </Button>
      </div>
      <div className="text-[11px] text-slate-500">
        {formatSeconds(item.version.duration_seconds)} · {formatBytes(item.size_bytes)} · {item.voice_mock ? <MockTag>SUARA MOCK</MockTag> : item.voice_label}
      </div>
    </div>
  );
}

function DetailPanel({ id, onClose, onChanged }: { id: string; onClose: () => void; onChanged: () => void }) {
  const canManage = useAuthStore((s) => s.can("missions:manage"));
  const [item, setItem] = useState<ContentDetail | null>(null);
  const [version, setVersion] = useState<number | undefined>(undefined);
  const [tab, setTab] = useState<Tab>("progress");
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      setItem(await api.content.get(id, version));
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Gagal memuat konten.");
    }
  }, [id, version]);

  useEffect(() => {
    void load();
  }, [load]);
  useAutoRefresh(load, item?.status === "producing" ? 4000 : 30_000);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  async function act(action: "reproduce" | "archive") {
    if (!item) return;
    if (action === "archive" && !window.confirm(`Arsipkan "${item.title}"? File video tetap disimpan.`)) return;
    setBusy(true);
    try {
      const next = action === "reproduce" ? await api.content.reproduce(item.id, note) : await api.content.archive(item.id);
      setVersion(undefined);
      setItem(next);
      setNote("");
      onChanged();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Aksi gagal.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="fixed inset-0 z-40 flex justify-end bg-black/50" role="dialog" aria-label="Detail konten" data-testid="content-detail">
      <div className="h-full w-full max-w-5xl overflow-y-auto border-l border-slate-800 bg-slate-950 p-4 shadow-2xl">
        <div className="mb-3 flex items-start justify-between gap-2">
          <div>
            <h2 className="text-lg font-semibold text-slate-100">{item?.title ?? "Memuat…"}</h2>
            {item && (
              <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-slate-400">
                <ContentStatusBadge status={item.status} />
                <QcScore score={item.version.qc_score} passed={item.version.qc_passed} />
                <span>v{item.selected_version}</span>
                <span>{item.mission_name}</span>
                <code className="text-slate-300" data-testid="storage-dir">{item.storage_dir}/</code>
              </div>
            )}
          </div>
          <Button onClick={onClose} aria-label="Tutup detail konten">
            ✕
          </Button>
        </div>
        {error && <Alert>{error}</Alert>}
        {item && (
          <div className="grid gap-4 lg:grid-cols-[340px_1fr]">
            <div className="space-y-3">
              <Player item={item} />
              {item.status === "ready_for_review" && (
                <Alert tone="success">
                  Lolos QC. Menunggu review & approval Manager —{" "}
                  <Link to="/approvals" className="underline" data-testid="open-approval">
                    buka Approval Center
                  </Link>
                  . Belum ada upload.
                </Alert>
              )}
              {item.status === "approved" && (
                <Alert tone="info">
                  Disetujui Manager. Lihat jadwal & status upload di{" "}
                  <Link to="/publishing" className="underline">
                    Publishing Center
                  </Link>
                  .
                </Alert>
              )}
              {item.status === "published" && <Alert tone="success">Sudah dipublikasikan (lihat Publishing Center untuk tautan per platform).</Alert>}
              {item.status === "rejected" && <Alert>Ditolak Manager. Alasan dicatat di Brain 05-learnings/content-rejections/.</Alert>}
              {item.status === "qc_failed" && (
                <Alert>QC gagal — tidak masuk antrean review. Perbaiki brief lalu produksi ulang.</Alert>
              )}
              {item.version.last_error && item.status !== "qc_failed" && <Alert>{item.version.last_error}</Alert>}
              {canManage && item.status !== "archived" && (
                <div className="space-y-2 rounded border border-slate-800 p-2">
                  <textarea
                    aria-label="Catatan produksi ulang"
                    value={note}
                    maxLength={1000}
                    onChange={(e) => setNote(e.target.value)}
                    placeholder="Catatan untuk tim (mis. hook kurang kuat)"
                    className="h-16 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1 text-xs"
                  />
                  <div className="flex gap-2">
                    <Button onClick={() => void act("reproduce")} disabled={busy || item.status === "producing"}>
                      ↻ Produksi ulang (v{item.current_version + 1})
                    </Button>
                    <Button variant="danger" onClick={() => void act("archive")} disabled={busy || item.status === "producing"}>
                      Arsipkan
                    </Button>
                  </div>
                </div>
              )}
            </div>
            <div>
              <div className="mb-3 flex flex-wrap gap-1" role="tablist">
                {(Object.keys(TABS) as Tab[]).map((t) => (
                  <button
                    key={t}
                    role="tab"
                    aria-selected={tab === t}
                    onClick={() => setTab(t)}
                    className={`rounded px-2.5 py-1 text-xs ${tab === t ? "bg-indigo-600 text-white" : "text-slate-400 hover:bg-slate-800"}`}
                  >
                    {TABS[t]}
                  </button>
                ))}
              </div>
              <TabBody tab={tab} item={item} onVersion={(v) => setVersion(v)} />
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

export function TabBody({ tab, item, onVersion }: { tab: Tab; item: ContentDetail; onVersion: (v: number) => void }) {
  if (tab === "progress") {
    return (
      <ol className="space-y-1.5 text-sm" data-testid="content-stages">
        {item.stages.map((s, i) => (
          <li key={s.task_id} className="flex flex-wrap items-center gap-2 rounded border border-slate-800 px-2 py-1.5">
            <span className="w-5 text-xs text-slate-500">{i + 1}.</span>
            <span className="min-w-[180px] text-slate-200">{s.title}</span>
            <span className="text-xs text-slate-400">{s.employee_name ? `${s.employee_name} (${s.employee_title})` : "—"}</span>
            <span className="ml-auto">
              {s.run_status ? <RunStatusBadge status={s.run_status} /> : <span className="text-xs text-slate-500">{s.task_status === "cancelled" ? "Dibatalkan" : "Menunggu tahap sebelumnya"}</span>}
            </span>
            {s.last_error && <span className="w-full text-xs text-rose-300">{s.last_error}</span>}
          </li>
        ))}
      </ol>
    );
  }
  if (tab === "script") {
    const scenes = item.script.scenes ?? [];
    if (!scenes.length) return <p className="text-sm text-slate-500">Naskah belum ditulis.</p>;
    return (
      <div className="space-y-2 text-sm" data-testid="content-script">
        <p className="text-xs text-slate-500">
          <MockTag /> Naskah dari MOCK scriptwriter (template): {item.script.word_count} kata. Subtitle dibakar ke video sesuai narasi ini.
        </p>
        {scenes.map((s) => (
          <div key={s.index} className="rounded border border-slate-800 p-2">
            <div className="text-xs text-slate-500">
              Adegan {s.index} · {s.kind} {s.claim_keys.length ? `· klaim ${s.claim_keys.join(", ")}` : ""}
            </div>
            <div className="font-medium text-slate-200">{s.headline}</div>
            <p className="text-slate-300">{s.narration}</p>
          </div>
        ))}
      </div>
    );
  }
  if (tab === "facts") {
    return (
      <div className="space-y-3 text-sm" data-testid="content-facts">
        <table className="w-full text-left text-xs">
          <thead className="text-slate-500">
            <tr>
              <th className="py-1 pr-2 font-normal">Klaim</th>
              <th className="py-1 pr-2 font-normal">Status</th>
              <th className="py-1 font-normal">Alasan</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800">
            {item.claims.map((c) => (
              <tr key={c.key}>
                <td className="py-1.5 pr-2 text-slate-200">
                  <b>{c.key}</b> {c.text} {c.important && <span className="text-amber-300">(penting)</span>}
                  {c.used_in_script && <span className="ml-1 text-emerald-300">· dipakai</span>}
                </td>
                <td className={`py-1.5 pr-2 ${c.status === "verified" ? "text-emerald-300" : "text-rose-300"}`}>
                  {c.status === "verified" ? "Terverifikasi" : "Tidak terverifikasi"} ({Math.round(c.confidence * 100)}%)
                </td>
                <td className="py-1.5 text-slate-400">{c.reason}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <div>
          <div className="mb-1 text-xs text-slate-500">Sumber</div>
          <ul className="space-y-1 text-xs">
            {item.sources.map((s) => (
              <li key={s.key} className="text-slate-300">
                <b>{s.key}</b> {s.title} · {s.kind}
                {s.url && (
                  <a href={s.url} target="_blank" rel="noopener noreferrer" className="ml-1 text-indigo-300 hover:underline">
                    {s.url}
                  </a>
                )}
                {s.note_path && <code className="ml-1 text-slate-400">{s.note_path}</code>}
              </li>
            ))}
          </ul>
        </div>
      </div>
    );
  }
  if (tab === "qc") {
    const q = item.quality;
    if (!q) return <p className="text-sm text-slate-500">QC belum dijalankan.</p>;
    return (
      <div className="space-y-3 text-sm" data-testid="content-qc">
        <div className={`text-base font-semibold ${q.passed ? "text-emerald-300" : "text-rose-300"}`}>
          {q.passed ? "LULUS" : "GAGAL"} — {q.total.toFixed(1)} / 100 (ambang {q.pass_score}, tanpa hard-fail)
        </div>
        <div className="space-y-1">
          {Object.entries(q.weights).map(([key, weight]) => (
            <div key={key} className="flex items-center gap-2 text-xs">
              <span className="w-28 text-slate-400">{q.labels[key] ?? key}</span>
              <div className="h-2 flex-1 overflow-hidden rounded bg-slate-800">
                <div className={`h-full ${q.scores[key] >= 85 ? "bg-emerald-500" : q.scores[key] >= 50 ? "bg-amber-500" : "bg-rose-500"}`} style={{ width: `${q.scores[key]}%` }} />
              </div>
              <span className="w-24 text-right text-slate-300">
                {q.scores[key].toFixed(0)} · bobot {weight}%
              </span>
            </div>
          ))}
        </div>
        {q.hard_fails.length > 0 && (
          <Alert>
            Hard-fail:
            <ul className="list-disc pl-5">
              {q.hard_fails.map((h) => (
                <li key={h}>{h}</li>
              ))}
            </ul>
          </Alert>
        )}
        <ul className="space-y-1 text-xs">
          {q.findings.map((f, i) => (
            <li key={i} className={f.severity === "hard_fail" ? "text-rose-300" : f.severity === "warning" ? "text-amber-300" : "text-slate-400"}>
              [{q.labels[f.category] ?? f.category}] {f.message}
            </li>
          ))}
        </ul>
        <div className="text-xs text-slate-500">
          {q.probe?.video_codec ? (
            <>
              ffprobe: {String(q.probe.video_codec)}/{String(q.probe.audio_codec)} · {String(q.probe.width)}×{String(q.probe.height)} · {String(q.probe.fps)} fps ·{" "}
              {formatSeconds(Number(q.probe.duration))} ·{" "}
            </>
          ) : null}
          oleh {q.checked_by_label}
        </div>
      </div>
    );
  }
  if (tab === "assets") {
    return (
      <table className="w-full text-left text-xs" data-testid="content-assets">
        <thead className="text-slate-500">
          <tr>
            <th className="py-1 pr-2 font-normal">File</th>
            <th className="py-1 pr-2 font-normal">Asal & lisensi</th>
            <th className="py-1 pr-2 font-normal">Ukuran</th>
            <th className="py-1 pr-2 font-normal">SHA-256</th>
            <th className="py-1 font-normal" />
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-800">
          {item.assets.map((a) => (
            <tr key={a.id}>
              <td className="py-1.5 pr-2 text-slate-200">
                {a.path.split("/").slice(-2).join("/")} <span className="text-slate-500">({a.kind})</span>
              </td>
              <td className="py-1.5 pr-2 text-slate-400">
                {a.origin} · {a.license} · {a.provider} {a.is_mock && <MockTag />}
                {a.producer && <span className="block text-slate-500">oleh {a.producer}</span>}
              </td>
              <td className="py-1.5 pr-2 text-slate-400">{formatBytes(a.size_bytes)}</td>
              <td className="py-1.5 pr-2 font-mono text-[10px] text-slate-500" title={a.sha256}>
                {a.sha256.slice(0, 12)}…
              </td>
              <td className="py-1.5">
                <Button onClick={() => void downloadAsset(a.id)} aria-label={`Unduh ${a.name}`}>
                  ⬇
                </Button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    );
  }
  if (tab === "metadata") {
    const platforms = item.platform_metadata.platforms;
    if (!platforms) return <p className="text-sm text-slate-500">Metadata belum dibuat (dibuat setelah QC lulus).</p>;
    return (
      <div className="space-y-2 text-sm" data-testid="content-metadata">
        <p className="text-xs text-slate-500">
          <MockTag /> Metadata dari MOCK SEO writer · hash <code>{item.platform_metadata.hash?.slice(0, 16)}…</code> (approval terikat ke hash ini; edit metadata dilakukan di Approval Center)
        </p>
        {Object.entries(platforms).map(([key, p]) => (
          <div key={key} className="rounded border border-slate-800 p-2">
            <div className="text-xs font-medium text-slate-300">{p.label}</div>
            {p.title && <div className="text-slate-100">{p.title}</div>}
            <pre className="mt-1 whitespace-pre-wrap font-sans text-xs text-slate-400">{p.caption}</pre>
          </div>
        ))}
      </div>
    );
  }
  return (
    <ul className="space-y-1.5 text-sm" data-testid="content-versions">
      {item.versions.map((v) => (
        <li key={v.version} className="flex flex-wrap items-center gap-2 rounded border border-slate-800 px-2 py-1.5">
          <button className="text-indigo-300 hover:underline" onClick={() => onVersion(v.version)}>
            v{v.version}
          </button>
          <span className="text-xs text-slate-400">{v.status}</span>
          <QcScore score={v.qc_score} passed={v.qc_passed} />
          <span className="text-xs text-slate-500">{formatDateTime(v.created_at)}</span>
          {v.video_sha256 && <code className="text-[10px] text-slate-500">{v.video_sha256.slice(0, 12)}…</code>}
          {v.revision_note && <span className="w-full text-xs text-slate-400">Catatan: {v.revision_note}</span>}
        </li>
      ))}
    </ul>
  );
}

// ---------------------------------------------------------------------------- page

export function LibraryPage() {
  const canManage = useAuthStore((s) => s.can("missions:manage"));
  const { selectedId, missions } = useMissionStore();
  const [items, setItems] = useState<ContentSummary[]>([]);
  const [tools, setTools] = useState<ContentTools | null>(null);
  const [filter, setFilter] = useState<Filter>("all");
  const [creating, setCreating] = useState(false);
  const [openId, setOpenId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loaded, setLoaded] = useState(false);

  const load = useCallback(async () => {
    try {
      const list = await api.content.list({
        mission_id: selectedId,
        status: filter === "all" ? undefined : filter,
        include_archived: filter === "archived",
      });
      setItems(list);
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Gagal memuat library.");
    } finally {
      setLoaded(true);
    }
  }, [selectedId, filter]);

  useEffect(() => {
    void load();
  }, [load]);
  useEffect(() => {
    api.content.tools().then(setTools).catch(() => setTools(null));
  }, []);
  const realtime = useRealtime({
    path: "/api/v1/realtime/ws",
    onEvent: (event) => {
      if (event.type.startsWith("content.") || event.type === "run.succeeded" || event.type === "run.failed") void load();
    },
    onReconnect: () => void load(),
  });
  const producing = useMemo(() => items.some((i) => i.status === "producing"), [items]);
  useAutoRefresh(load, realtime.status === "online" ? (producing ? 15_000 : 60_000) : 8000);
  const missionName = missions.find((m) => m.id === selectedId)?.name;

  return (
    <div className="space-y-4">
      <ToolsCard tools={tools} />
      <div className="flex flex-wrap items-center gap-2">
        <RealtimeBadge status={realtime.status} attempts={realtime.attempts} pollSeconds={8} />
        <span className="text-xs text-slate-400">{missionName ? `Misi: ${missionName}` : "Semua misi"}</span>
        <div className="flex flex-wrap gap-1" role="group" aria-label="Filter status">
          {FILTERS.map((f) => (
            <button
              key={f}
              onClick={() => setFilter(f)}
              aria-pressed={filter === f}
              className={`rounded-full px-2.5 py-0.5 text-xs ${filter === f ? "bg-indigo-600 text-white" : "border border-slate-700 text-slate-300 hover:bg-slate-800"}`}
            >
              {f === "all" ? "Semua" : CONTENT_STATUS_LABELS[f]}
            </button>
          ))}
        </div>
        {canManage && (
          <Button variant="primary" className="ml-auto" onClick={() => setCreating(true)} data-testid="new-content">
            + Buat video
          </Button>
        )}
      </div>
      {creating && (
        <CreateForm
          onCancel={() => setCreating(false)}
          onCreated={(d) => {
            setCreating(false);
            void load();
            setOpenId(d.id);
          }}
        />
      )}
      {error && <Alert>{error}</Alert>}
      {loaded && !items.length && !error && (
        <Card>
          <p className="text-sm text-slate-400" data-testid="library-empty">
            Belum ada video{filter !== "all" ? ` berstatus "${CONTENT_STATUS_LABELS[filter as ContentStatus]}"` : ""}. Klik <b>+ Buat video</b> untuk
            meminta tim Content Factory memproduksi video pendek 9:16.
          </p>
        </Card>
      )}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-6" data-testid="library-grid">
        {items.map((item) => (
          <button
            key={item.id}
            onClick={() => setOpenId(item.id)}
            className="group rounded-xl border border-slate-800 bg-slate-900/60 p-2 text-left hover:border-indigo-500/60"
            data-testid="content-card"
            aria-label={`Buka ${item.title}`}
          >
            <Thumbnail assetId={item.thumbnail_asset_id} title={item.title} />
            <div className="mt-2 line-clamp-2 text-sm font-medium text-slate-100">{item.title}</div>
            <div className="mt-1 flex flex-wrap items-center gap-1.5">
              <ContentStatusBadge status={item.status} />
              <QcScore score={item.version.qc_score} passed={item.version.qc_passed} />
              {item.voice_mock && <MockTag>SUARA MOCK</MockTag>}
            </div>
            <div className="mt-1 text-[11px] text-slate-500">
              v{item.current_version} · {formatSeconds(item.version.duration_seconds)} · {item.mission_name}
            </div>
            {item.status === "producing" && (
              <div className="mt-1.5 h-1.5 overflow-hidden rounded bg-slate-800" aria-label={`Progres ${item.stages_done} dari ${item.stages_total}`}>
                <div className="h-full bg-sky-500 transition-all" style={{ width: `${(item.stages_done / Math.max(1, item.stages_total)) * 100}%` }} />
              </div>
            )}
          </button>
        ))}
      </div>
      {openId && <DetailPanel id={openId} onClose={() => setOpenId(null)} onChanged={() => void load()} />}
    </div>
  );
}
