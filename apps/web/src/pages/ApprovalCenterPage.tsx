import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { formatSeconds, MockTag, QcScore, Thumbnail, useMediaUrl, downloadAsset } from "../components/content/ContentParts";
import { DocumentsView, MvpView, PagesView, SiteDownloads, SitePreview } from "../components/projects/ProjectParts";
import { Alert, Button, Card, formatDateTime } from "../components/ui";
import { useAutoRefresh } from "../hooks/useAutoRefresh";
import { api, ApiError } from "../services/api";
import { useAuthStore } from "../stores/authStore";
import { useMissionStore } from "../stores/missionStore";
import type { ReviewBrief, ReviewMark, ReviewPackage, ReviewStatus } from "../types/api";
import { TabBody } from "./LibraryPage";

export const REVIEW_STATUS_LABELS: Record<ReviewStatus, string> = {
  pending_review: "Menunggu review",
  approved: "Disetujui",
  revision_requested: "Diminta revisi",
  rejected: "Ditolak",
  expired: "Kedaluwarsa",
  invalidated: "Tidak valid",
  superseded: "Digantikan versi baru",
};

const REVIEW_TONE: Record<ReviewStatus, string> = {
  pending_review: "border-amber-500/50 text-amber-300",
  approved: "border-emerald-500/50 text-emerald-300",
  revision_requested: "border-sky-500/50 text-sky-300",
  rejected: "border-rose-500/50 text-rose-300",
  expired: "border-slate-600 text-slate-400",
  invalidated: "border-rose-500/50 text-rose-300",
  superseded: "border-slate-600 text-slate-400",
};

export function ReviewStatusBadge({ status }: { status: ReviewStatus }) {
  return (
    <span className={`inline-block rounded-full border px-2 py-0.5 text-[11px] ${REVIEW_TONE[status]}`} data-testid="review-status">
      {REVIEW_STATUS_LABELS[status] ?? status}
    </span>
  );
}

function errorText(err: unknown, fallback: string): string {
  return err instanceof ApiError ? err.message : fallback;
}

type QueueFilter = "pending_review" | "approved" | "";
const QUEUE_FILTERS: Record<QueueFilter, string> = { pending_review: "Menunggu review", approved: "Disetujui", "": "Semua riwayat" };

// ---------------------------------------------------------------------------- player + marks

function ReviewPlayer({ pkg, marks, onMark }: { pkg: ReviewPackage; marks: ReviewMark[]; onMark: (m: ReviewMark) => void }) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const [nonce, setNonce] = useState(0);
  const [note, setNote] = useState("");
  const { url, error } = useMediaUrl(pkg.content.video_asset_id, nonce);

  function addMark() {
    const at = Math.round((videoRef.current?.currentTime ?? 0) * 10) / 10;
    onMark({ at, note: note.trim() || "Perlu diperbaiki" });
    setNote("");
  }

  function seek(at: number) {
    if (videoRef.current) videoRef.current.currentTime = at;
  }

  return (
    <div className="w-full max-w-[340px] space-y-2">
      {url ? (
        <video
          ref={videoRef}
          key={url}
          src={url}
          controls
          playsInline
          preload="metadata"
          className="aspect-[9/16] w-full rounded-xl bg-black"
          data-testid="review-player"
          onError={() => setNonce((n) => n + 1)}
        />
      ) : (
        <div className="flex aspect-[9/16] w-full items-center justify-center rounded-xl bg-black text-xs text-slate-500">
          {error ? "Gagal memuat video" : pkg.content.video_asset_id ? "Memuat…" : "Video tidak tersedia"}
        </div>
      )}
      <div className="flex flex-wrap items-center gap-1.5 text-xs">
        {pkg.content.video_asset_id && (
          <Button onClick={() => void downloadAsset(pkg.content.video_asset_id!)}>⬇ Unduh MP4</Button>
        )}
        <span className="text-slate-500">
          {formatSeconds(pkg.content.version.duration_seconds)} · {pkg.content.voice_mock ? <MockTag>SUARA MOCK</MockTag> : pkg.content.voice_label}
        </span>
      </div>
      {pkg.review.status === "pending_review" && (
        <div className="space-y-1.5 rounded border border-slate-800 p-2" data-testid="marks">
          <div className="text-xs text-slate-400">Tandai bagian video (dipakai saat meminta revisi)</div>
          <div className="flex gap-1.5">
            <input
              aria-label="Catatan penanda"
              value={note}
              maxLength={200}
              onChange={(e) => setNote(e.target.value)}
              placeholder="mis. subtitle terlalu cepat"
              className="min-w-0 flex-1 rounded border border-slate-700 bg-slate-950 px-2 py-1 text-xs"
            />
            <Button onClick={addMark} disabled={!url || marks.length >= 20} data-testid="add-mark">
              + Tandai detik ini
            </Button>
          </div>
          {marks.length > 0 && (
            <ul className="space-y-0.5 text-xs">
              {marks.map((m, i) => (
                <li key={`${m.at}-${i}`} className="flex items-center gap-2 text-slate-300">
                  <button className="font-mono text-indigo-300 hover:underline" onClick={() => seek(m.at)}>
                    {formatSeconds(m.at)}
                  </button>
                  <span className="flex-1">{m.note}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------- tabs

type ReviewTab = "metadata" | "script" | "pages" | "documents" | "mvp" | "facts" | "qc" | "assets" | "plan" | "cost" | "history";
const REVIEW_TABS: Record<ReviewTab, string> = {
  metadata: "Metadata",
  script: "Naskah & subtitle",
  pages: "Halaman",
  documents: "Dokumen",
  mvp: "Kode MVP",
  facts: "Fakta & sumber",
  qc: "QC",
  assets: "Aset & hak",
  plan: "Rencana upload",
  cost: "Biaya",
  history: "Perubahan & riwayat",
};

/** Tab yang relevan per jenis artefak: video punya naskah/subtitle, proyek web punya halaman/dokumen/MVP. */
function tabsFor(pkg: ReviewPackage): ReviewTab[] {
  const kind = pkg.project?.kind;
  const all = Object.keys(REVIEW_TABS) as ReviewTab[];
  if (!kind) return all.filter((t) => t !== "pages" && t !== "documents" && t !== "mvp");
  return all.filter((t) => t !== "script" && (kind === "startup" || (t !== "documents" && t !== "mvp")));
}

function tabLabel(t: ReviewTab, pkg: ReviewPackage): string {
  if (pkg.project && t === "metadata") return "Teks promosi & SEO";
  if (pkg.project && t === "plan") return "Rencana deploy & posting";
  return REVIEW_TABS[t];
}

function MetadataEditor({ pkg, canEdit, onSaved }: { pkg: ReviewPackage; canEdit: boolean; onSaved: (p: ReviewPackage) => void }) {
  const platforms = pkg.content.platform_metadata.platforms ?? {};
  const [editing, setEditing] = useState<string | null>(null);
  const [draft, setDraft] = useState({ title: "", caption: "", hashtags: "", note: "" });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  function start(key: string) {
    const p = platforms[key];
    setDraft({ title: p.title ?? "", caption: p.caption, hashtags: p.hashtags.join(" "), note: "" });
    setEditing(key);
    setError(null);
  }

  async function save() {
    if (!editing) return;
    setBusy(true);
    try {
      const hasTitle = platforms[editing].title !== undefined;
      const next = await api.approvals.editMetadata(pkg.review.id, {
        platform: editing,
        title: hasTitle ? draft.title : null,
        caption: draft.caption,
        hashtags: draft.hashtags.split(/[\s,]+/).filter(Boolean),
        note: draft.note,
      });
      setEditing(null);
      onSaved(next);
    } catch (err) {
      setError(errorText(err, "Gagal menyimpan metadata."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-2 text-sm" data-testid="review-metadata">
      <p className="text-xs text-slate-500">
        Approval terikat ke hash metadata per platform. Setiap edit membuat revisi baru (hash baru) — persetujuan selalu memakai revisi terakhir.
      </p>
      {error && <Alert>{error}</Alert>}
      {Object.entries(platforms).map(([key, p]) => {
        const plan = pkg.plan.find((x) => x.platform === key);
        if (editing === key) {
          return (
            <div key={key} className="space-y-2 rounded border border-indigo-500/40 p-2" data-testid={`metadata-edit-${key}`}>
              <div className="text-xs font-medium text-slate-300">{p.label}</div>
              {p.title !== undefined && (
                <input
                  aria-label={`Judul ${p.label}`}
                  value={draft.title}
                  maxLength={200}
                  onChange={(e) => setDraft({ ...draft, title: e.target.value })}
                  className="w-full rounded border border-slate-700 bg-slate-950 px-2 py-1 text-sm"
                />
              )}
              <textarea
                aria-label={`Caption ${p.label}`}
                value={draft.caption}
                maxLength={5000}
                onChange={(e) => setDraft({ ...draft, caption: e.target.value })}
                className="h-28 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1 text-xs"
              />
              <input
                aria-label={`Hashtag ${p.label}`}
                value={draft.hashtags}
                onChange={(e) => setDraft({ ...draft, hashtags: e.target.value })}
                placeholder="#tag1 #tag2"
                className="w-full rounded border border-slate-700 bg-slate-950 px-2 py-1 text-xs"
              />
              <input
                aria-label="Catatan perubahan"
                value={draft.note}
                maxLength={300}
                onChange={(e) => setDraft({ ...draft, note: e.target.value })}
                placeholder="Alasan perubahan (opsional)"
                className="w-full rounded border border-slate-700 bg-slate-950 px-2 py-1 text-xs"
              />
              <div className="flex gap-2">
                <Button variant="primary" onClick={() => void save()} disabled={busy}>
                  Simpan revisi metadata
                </Button>
                <Button onClick={() => setEditing(null)} disabled={busy}>
                  Batal
                </Button>
              </div>
            </div>
          );
        }
        return (
          <div key={key} className="rounded border border-slate-800 p-2">
            <div className="flex items-center gap-2 text-xs">
              <span className="font-medium text-slate-300">{p.label}</span>
              {plan?.hash && <code className="text-[10px] text-slate-500">hash {plan.hash.slice(0, 12)}…</code>}
              {canEdit && pkg.review.status === "pending_review" && (
                <button className="ml-auto text-indigo-300 hover:underline" onClick={() => start(key)} data-testid={`edit-metadata-${key}`}>
                  Edit
                </button>
              )}
            </div>
            {p.title && <div className="text-slate-100">{p.title}</div>}
            <pre className="mt-1 whitespace-pre-wrap font-sans text-xs text-slate-400">{p.caption}</pre>
          </div>
        );
      })}
      {pkg.metadata_revisions.length > 0 && (
        <div className="text-xs text-slate-500">
          Revisi metadata:{" "}
          {pkg.metadata_revisions.map((r) => (
            <span key={r.revision} className="mr-2">
              r{r.revision} · {r.edited_by_label}
              {r.note ? ` (“${r.note}”)` : ""}
            </span>
          ))}
        </div>
      )}
    </div>
  );
}

function ReviewTabBody({ tab, pkg, canEdit, onChanged }: { tab: ReviewTab; pkg: ReviewPackage; canEdit: boolean; onChanged: (p: ReviewPackage) => void }) {
  if (tab === "metadata") return <MetadataEditor pkg={pkg} canEdit={canEdit} onSaved={onChanged} />;
  if (tab === "script") {
    return (
      <div className="space-y-3">
        <TabBody tab="script" item={pkg.content} onVersion={() => undefined} />
        <div>
          <div className="mb-1 text-xs text-slate-500">Subtitle (SRT)</div>
          <pre className="max-h-64 overflow-y-auto rounded border border-slate-800 bg-slate-950 p-2 text-[11px] text-slate-300" data-testid="review-srt">
            {pkg.subtitles_srt || "Subtitle tidak tersedia."}
          </pre>
        </div>
      </div>
    );
  }
  if (tab === "pages" && pkg.project) return <PagesView project={pkg.project} />;
  if (tab === "documents" && pkg.project) {
    return <DocumentsView artifactId={pkg.content.id} version={pkg.review.version} project={pkg.project} />;
  }
  if (tab === "mvp" && pkg.project) return <MvpView artifactId={pkg.content.id} version={pkg.review.version} project={pkg.project} />;
  if (tab === "facts" || tab === "qc" || tab === "assets") return <TabBody tab={tab} item={pkg.content} onVersion={() => undefined} />;
  if (tab === "plan") {
    return (
      <div className="space-y-2 text-sm" data-testid="review-plan">
        {!pkg.publishing_enabled && (
          <Alert tone="info">
            PUBLISHING_ENABLED=false — setelah disetujui, job tetap dibuat tetapi upload API ditahan (status “blocked”) sampai diaktifkan. Mode manual tetap
            bisa dipakai.
          </Alert>
        )}
        {pkg.plan.map((p) => (
          <div key={p.platform} className="rounded border border-slate-800 p-2 text-xs">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-medium text-slate-200">{p.label}</span>
              <span className={p.mode === "api" ? "text-emerald-300" : "text-amber-300"}>{p.mode === "api" ? `Upload otomatis (${p.adapter})` : "Manual Publishing"}</span>
              {p.mock && <MockTag />}
              {p.account_label && <span className="text-slate-400">akun {p.account_label}</span>}
            </div>
            <div className="mt-1 text-slate-400">
              {p.mode === "api" ? `Slot berikutnya: ${formatDateTime(p.proposed_at)} · jendela ${p.window} · batas ${p.daily_limit}/hari` : p.reason}
            </div>
          </div>
        ))}
        <p className="text-xs text-slate-500">
          Atur akun & jadwal di <Link to="/publishing" className="text-indigo-300 hover:underline">Publishing Center</Link>.
        </p>
      </div>
    );
  }
  if (tab === "cost") {
    return (
      <div className="space-y-1 text-sm" data-testid="review-cost">
        <div className="text-lg font-semibold text-slate-100">
          {pkg.cost.currency} {pkg.cost.total.toFixed(2)}
        </div>
        <div className="text-xs text-slate-400">
          {pkg.cost.runs} task run · provider: {pkg.cost.providers.join(", ") || "—"} · suara: {pkg.cost.voice || "—"}
        </div>
        <p className="text-xs text-slate-500">{pkg.cost.note}</p>
      </div>
    );
  }
  const d = pkg.diff;
  return (
    <div className="space-y-3 text-sm" data-testid="review-history">
      {d ? (
        <div className="space-y-1.5 rounded border border-slate-800 p-2 text-xs">
          <div className="font-medium text-slate-300">
            Perubahan dari v{d.previous_version} → v{pkg.review.version}
          </div>
          {d.revision_note && <div className="text-slate-400">Catatan revisi: {d.revision_note}</div>}
          <div className="text-slate-400">
            QC {d.qc_before?.toFixed(1) ?? "—"} → {d.qc_after?.toFixed(1) ?? "—"} · durasi {formatSeconds(d.duration_before)} → {formatSeconds(d.duration_after)} ·
            video {d.video_changed ? "berubah" : "sama"}
          </div>
          {d.scenes.map((s) => (
            <div key={s.index} className="rounded bg-slate-900 p-1.5">
              <div className="text-slate-500">Adegan {s.index}</div>
              <div className="text-rose-300 line-through">{s.before || "—"}</div>
              <div className="text-emerald-300">{s.after || "—"}</div>
            </div>
          ))}
          {d.metadata_changes.length > 0 && (
            <div className="text-slate-400">Metadata berubah: {d.metadata_changes.map((m) => `${m.platform}.${m.field}`).join(", ")}</div>
          )}
        </div>
      ) : (
        <p className="text-xs text-slate-500">Versi pertama — tidak ada versi sebelumnya untuk dibandingkan.</p>
      )}
      <div>
        <div className="mb-1 text-xs text-slate-500">Riwayat review</div>
        <ul className="space-y-1 text-xs">
          {pkg.history.map((h) => (
            <li key={h.id} className="flex flex-wrap items-center gap-2 rounded border border-slate-800 px-2 py-1">
              <span>v{h.version}</span>
              <ReviewStatusBadge status={h.status} />
              <span className="text-slate-500">{formatDateTime(h.decided_at ?? h.created_at)}</span>
              {h.decided_by_label && <span className="text-slate-400">oleh {h.decided_by_label}</span>}
              {(h.note || h.invalid_reason) && <span className="w-full text-slate-400">{h.note || h.invalid_reason}</span>}
            </li>
          ))}
        </ul>
      </div>
      {pkg.jobs.length > 0 && (
        <div>
          <div className="mb-1 text-xs text-slate-500">Job publikasi</div>
          <ul className="space-y-1 text-xs">
            {pkg.jobs.map((j) => (
              <li key={j.id} className="text-slate-300">
                {j.platform_label} · {j.status} · {formatDateTime(j.scheduled_at)} {j.is_mock && <MockTag />}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------- decision

type Decision = "approve" | "revision" | "reject";

function DecisionPanel({
  pkg,
  marks,
  onDone,
}: {
  pkg: ReviewPackage;
  marks: ReviewMark[];
  onDone: (message: string, next: ReviewPackage | null) => void;
}) {
  const [checked, setChecked] = useState<Set<string>>(new Set());
  const [platforms, setPlatforms] = useState<Set<string>>(new Set(pkg.plan.map((p) => p.platform)));
  const [scheduleMode, setScheduleMode] = useState<"now" | "schedule">("now");
  const [scheduleAt, setScheduleAt] = useState("");
  const [note, setNote] = useState("");
  const [mode, setMode] = useState<Decision>("approve");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const checklistDone = pkg.checklist.every((c) => checked.has(c));
  const blocked = pkg.kill_switch_active || !pkg.integrity.ok;
  const canApprove = checklistDone && platforms.size > 0 && !blocked && (scheduleMode === "now" || scheduleAt !== "");

  function toggle(set: Set<string>, value: string, update: (s: Set<string>) => void) {
    const next = new Set(set);
    if (next.has(value)) next.delete(value);
    else next.add(value);
    update(next);
  }

  async function submit() {
    setBusy(true);
    setError(null);
    try {
      if (mode === "approve") {
        const next = await api.approvals.approve(pkg.review.id, {
          platforms: [...platforms],
          checklist: [...checked],
          schedule_mode: scheduleMode,
          schedule_at: scheduleMode === "schedule" ? new Date(scheduleAt).toISOString() : null,
          note,
        });
        onDone(`Disetujui untuk ${[...platforms].length} platform. Job publikasi dibuat.`, next);
      } else if (mode === "revision") {
        await api.approvals.revision(pkg.review.id, note, marks);
        onDone(`Revisi diminta — tim memproduksi v${pkg.review.version + 1}.`, null);
      } else {
        if (!note.trim()) {
          setError("Alasan penolakan wajib diisi.");
          return;
        }
        if (!window.confirm(`Tolak "${pkg.review.artifact_title}" v${pkg.review.version}? Alasan disimpan ke Brain sebagai pelajaran.`)) return;
        await api.approvals.reject(pkg.review.id, note);
        onDone("Konten ditolak. Alasan dicatat di Brain 05-learnings/content-rejections/.", null);
      }
    } catch (err) {
      setError(errorText(err, "Keputusan gagal disimpan."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card title="Keputusan Manager">
      <div className="space-y-3 text-sm" data-testid="decision-panel">
        <div className="flex gap-1" role="radiogroup" aria-label="Jenis keputusan">
          {(["approve", "revision", "reject"] as Decision[]).map((d) => (
            <button
              key={d}
              role="radio"
              aria-checked={mode === d}
              onClick={() => setMode(d)}
              className={`rounded px-2.5 py-1 text-xs ${mode === d ? (d === "reject" ? "bg-rose-600 text-white" : "bg-indigo-600 text-white") : "text-slate-400 hover:bg-slate-800"}`}
            >
              {d === "approve" ? "Setujui" : d === "revision" ? "Minta revisi" : "Tolak"}
            </button>
          ))}
        </div>

        {mode === "approve" && (
          <>
            <fieldset className="space-y-1" data-testid="checklist">
              <legend className="mb-1 text-xs text-slate-400">Checklist wajib ({[...checked].filter((c) => pkg.checklist.includes(c)).length}/{pkg.checklist.length})</legend>
              {pkg.checklist.map((item) => (
                <label key={item} className="flex items-start gap-2 text-xs text-slate-300">
                  <input type="checkbox" checked={checked.has(item)} onChange={() => toggle(checked, item, setChecked)} className="mt-0.5" />
                  {item}
                </label>
              ))}
            </fieldset>
            <fieldset className="space-y-1">
              <legend className="mb-1 text-xs text-slate-400">Platform yang disetujui</legend>
              {pkg.plan.map((p) => (
                <label key={p.platform} className="flex items-center gap-2 text-xs text-slate-300">
                  <input type="checkbox" checked={platforms.has(p.platform)} onChange={() => toggle(platforms, p.platform, setPlatforms)} />
                  {p.label} <span className="text-slate-500">({p.mode === "api" ? `otomatis via ${p.adapter}` : "manual"})</span>
                  {p.mock && <MockTag />}
                </label>
              ))}
            </fieldset>
            <div className="space-y-1 text-xs">
              <label className="flex items-center gap-2 text-slate-300">
                <input type="radio" name="schedule" checked={scheduleMode === "now"} onChange={() => setScheduleMode("now")} />
                Slot terdekat (sesuai jendela waktu & batas harian)
              </label>
              <label className="flex items-center gap-2 text-slate-300">
                <input type="radio" name="schedule" checked={scheduleMode === "schedule"} onChange={() => setScheduleMode("schedule")} />
                Jadwalkan pada
                <input
                  type="datetime-local"
                  aria-label="Waktu jadwal"
                  value={scheduleAt}
                  disabled={scheduleMode !== "schedule"}
                  onChange={(e) => setScheduleAt(e.target.value)}
                  className="rounded border border-slate-700 bg-slate-950 px-1.5 py-0.5"
                />
              </label>
              <p className="text-slate-500">Approval berlaku {pkg.expiry_days} hari dan terikat ke SHA-256 {pkg.project ? "bundle situs" : "video"} + hash metadata saat ini.</p>
            </div>
          </>
        )}
        {mode === "revision" && (
          <p className="text-xs text-slate-400">
            {pkg.project ? "" : `${marks.length} penanda waktu akan dikirim bersama catatan. `}Versi baru diproduksi otomatis dan masuk antrean review lagi.
          </p>
        )}
        <textarea
          aria-label={mode === "reject" ? "Alasan penolakan" : "Catatan"}
          value={note}
          maxLength={1000}
          onChange={(e) => setNote(e.target.value)}
          placeholder={mode === "reject" ? "Alasan penolakan (wajib)" : mode === "revision" ? "Apa yang harus diperbaiki?" : "Catatan (opsional)"}
          className="h-16 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1 text-xs"
        />
        {error && <Alert>{error}</Alert>}
        <Button
          variant={mode === "reject" ? "danger" : "primary"}
          onClick={() => void submit()}
          disabled={busy || (mode === "approve" && !canApprove) || (mode === "reject" && !note.trim()) || (mode === "revision" && !note.trim() && marks.length === 0)}
          data-testid={`submit-${mode}`}
        >
          {mode === "approve" ? "✓ Setujui & jadwalkan" : mode === "revision" ? "↻ Kirim permintaan revisi" : "✕ Tolak konten"}
        </Button>
        {mode === "approve" && !checklistDone && <p className="text-xs text-amber-300">Centang semua item checklist untuk mengaktifkan tombol Setujui.</p>}
      </div>
    </Card>
  );
}

// ---------------------------------------------------------------------------- review panel

function ReviewPanel({ id, onNavigate, onChanged }: { id: string; onNavigate: (id: string | null) => void; onChanged: () => void }) {
  const canDecide = useAuthStore((s) => s.can("approval:decide"));
  const [pkg, setPkg] = useState<ReviewPackage | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [tab, setTab] = useState<ReviewTab>("metadata");
  const [marks, setMarks] = useState<ReviewMark[]>([]);

  const load = useCallback(async () => {
    try {
      setPkg(await api.approvals.get(id));
      setError(null);
    } catch (err) {
      setError(errorText(err, "Gagal memuat paket review."));
    }
  }, [id]);

  useEffect(() => {
    setPkg(null);
    setMarks([]);
    setNotice(null);
    void load();
  }, [load]);

  function done(message: string, next: ReviewPackage | null) {
    onChanged();
    if (next) {
      setPkg(next);
      setNotice(message);
      return;
    }
    const target = pkg?.next_review_id ?? pkg?.previous_review_id ?? null;
    setNotice(message);
    if (target) onNavigate(target);
    else void load();
  }

  if (error) return <Alert>{error}</Alert>;
  if (!pkg) return <p className="text-sm text-slate-500">Memuat paket review…</p>;
  const r = pkg.review;

  return (
    <div className="space-y-3" data-testid="review-panel">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h2 className="text-lg font-semibold text-slate-100">{r.artifact_title}</h2>
          <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-slate-400">
            <ReviewStatusBadge status={r.status} />
            <span>v{r.version}</span>
            <QcScore score={r.qc_score} passed={pkg.content.version.qc_passed} />
            <span>{r.mission_name}</span>
            <code className="text-[10px] text-slate-500" title={r.video_sha256}>
              SHA-256 {r.video_sha256.slice(0, 12)}…
            </code>
            {r.expires_at && <span>berlaku s/d {formatDateTime(r.expires_at)}</span>}
          </div>
        </div>
        {r.status === "pending_review" && (
          <div className="flex items-center gap-2 text-xs text-slate-400" data-testid="batch-nav">
            <Button onClick={() => pkg.previous_review_id && onNavigate(pkg.previous_review_id)} disabled={!pkg.previous_review_id} aria-label="Review sebelumnya">
              ←
            </Button>
            <span>
              {pkg.queue_position} dari {pkg.queue_total}
            </span>
            <Button onClick={() => pkg.next_review_id && onNavigate(pkg.next_review_id)} disabled={!pkg.next_review_id} aria-label="Review berikutnya">
              →
            </Button>
          </div>
        )}
      </div>

      {notice && <Alert tone="success">{notice}</Alert>}
      {pkg.kill_switch_active && <Alert>Kill Switch aktif — approval dan upload diblokir sampai Kill Switch dimatikan di Settings.</Alert>}
      {!pkg.integrity.ok && <Alert>Integritas gagal: {pkg.integrity.problem}</Alert>}
      {r.status !== "pending_review" && (r.note || r.invalid_reason) && <Alert tone="info">{r.invalid_reason || r.note}</Alert>}

      <div className={`grid gap-4 ${pkg.project ? "xl:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]" : "xl:grid-cols-[340px_1fr]"}`}>
        <div className="space-y-3">
          {pkg.project ? (
            <div className="space-y-2" data-testid="review-site">
              <SitePreview artifactId={pkg.content.id} version={pkg.review.version} pages={pkg.project.pages} />
              <SiteDownloads assets={pkg.content.assets} />
            </div>
          ) : (
            <ReviewPlayer pkg={pkg} marks={marks} onMark={(m) => setMarks((prev) => [...prev, m].sort((a, b) => a.at - b.at))} />
          )}
          {r.status === "pending_review" && canDecide && <DecisionPanel key={r.id} pkg={pkg} marks={marks} onDone={done} />}
          {r.status === "pending_review" && !canDecide && <Alert tone="info">Hanya akun Manager yang dapat menyetujui, menolak, atau meminta revisi.</Alert>}
          {r.status === "approved" && (
            <Alert tone="success">
              Disetujui oleh {r.decided_by_label} untuk {r.approved_platforms.join(", ")}.{" "}
              <Link to="/publishing" className="underline">
                Lihat di Publishing Center
              </Link>
            </Alert>
          )}
        </div>
        <div>
          <div className="mb-3 flex flex-wrap gap-1" role="tablist">
            {tabsFor(pkg).map((t) => (
              <button
                key={t}
                role="tab"
                aria-selected={tab === t}
                onClick={() => setTab(t)}
                className={`rounded px-2.5 py-1 text-xs ${tab === t ? "bg-indigo-600 text-white" : "text-slate-400 hover:bg-slate-800"}`}
              >
                {tabLabel(t, pkg)}
              </button>
            ))}
          </div>
          <ReviewTabBody
            tab={tab}
            pkg={pkg}
            canEdit={canDecide}
            onChanged={(next) => {
              setPkg(next);
              setNotice("Metadata disimpan sebagai revisi baru.");
              onChanged();
            }}
          />
        </div>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------- page

export function ApprovalCenterPage() {
  const [params, setParams] = useSearchParams();
  const selectedMission = useMissionStore((s) => s.selectedId);
  const [filter, setFilter] = useState<QueueFilter>("pending_review");
  const [items, setItems] = useState<ReviewBrief[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const reviewId = params.get("review");

  const load = useCallback(async () => {
    try {
      setItems(await api.approvals.list({ status: filter, mission_id: selectedMission }));
      setError(null);
    } catch (err) {
      setError(errorText(err, "Gagal memuat antrean review."));
    }
  }, [filter, selectedMission]);
  useAutoRefresh(load, 15_000);

  const select = useCallback(
    (id: string | null) => {
      const next = new URLSearchParams(params);
      if (id) next.set("review", id);
      else next.delete("review");
      setParams(next);
    },
    [params, setParams],
  );

  useEffect(() => {
    if (!reviewId && items && items.length > 0 && filter === "pending_review") select(items[0].id);
  }, [reviewId, items, filter, select]);

  return (
    <div className="grid gap-4 lg:grid-cols-[300px_1fr]">
      <div className="space-y-3">
        <div className="flex flex-wrap gap-1">
          {(Object.keys(QUEUE_FILTERS) as QueueFilter[]).map((f) => (
            <button
              key={f || "all"}
              onClick={() => setFilter(f)}
              className={`rounded px-2.5 py-1 text-xs ${filter === f ? "bg-indigo-600 text-white" : "text-slate-400 hover:bg-slate-800"}`}
            >
              {QUEUE_FILTERS[f]}
            </button>
          ))}
        </div>
        {error && <Alert>{error}</Alert>}
        <ul className="space-y-1.5" data-testid="review-queue">
          {items?.map((item) => (
            <li key={item.id}>
              <button
                onClick={() => select(item.id)}
                className={`flex w-full gap-2 rounded-lg border p-2 text-left ${item.id === reviewId ? "border-indigo-500/60 bg-indigo-500/10" : "border-slate-800 hover:bg-slate-900"}`}
                data-testid="review-item"
              >
                <div className="w-12 shrink-0">
                  <Thumbnail assetId={item.thumbnail_asset_id} title={item.artifact_title} />
                </div>
                <div className="min-w-0 flex-1">
                  <div className="truncate text-sm text-slate-100">{item.artifact_title}</div>
                  <div className="mt-0.5 flex flex-wrap items-center gap-1.5 text-[11px] text-slate-400">
                    <ReviewStatusBadge status={item.status} />
                    <span>v{item.version}</span>
                    <span>{formatSeconds(item.duration_seconds)}</span>
                  </div>
                  <div className="truncate text-[11px] text-slate-500">{item.mission_name}</div>
                </div>
              </button>
            </li>
          ))}
        </ul>
        {items && items.length === 0 && (
          <p className="text-sm text-slate-500" data-testid="review-empty">
            {filter === "pending_review" ? "Tidak ada konten yang menunggu review." : "Belum ada data."} Video yang lolos QC otomatis masuk ke sini.
          </p>
        )}
      </div>
      <div>{reviewId ? <ReviewPanel id={reviewId} onNavigate={select} onChanged={() => void load()} /> : <Card>Pilih konten dari antrean untuk mulai review.</Card>}</div>
    </div>
  );
}
