import { useCallback, useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { downloadAsset, MockTag, Thumbnail } from "../components/content/ContentParts";
import { Alert, Button, Card, formatDateTime } from "../components/ui";
import { useAutoRefresh } from "../hooks/useAutoRefresh";
import { api, ApiError } from "../services/api";
import { useAuthStore } from "../stores/authStore";
import { useMissionStore } from "../stores/missionStore";
import type { ChannelUpdateInput, JobStatus, ManualPackage, PublishJob, PublishingChannel, PublishingStatus } from "../types/api";

export const JOB_STATUS_LABELS: Record<JobStatus, string> = {
  scheduled: "Terjadwal",
  queued: "Antre",
  uploading: "Mengunggah",
  published: "Terpublikasi",
  manual_ready: "Siap upload manual",
  failed: "Gagal",
  blocked: "Ditahan",
  cancelled: "Dibatalkan",
};

const JOB_TONE: Record<JobStatus, string> = {
  scheduled: "border-sky-500/50 text-sky-300",
  queued: "border-sky-500/50 text-sky-300",
  uploading: "border-indigo-500/50 text-indigo-300",
  published: "border-emerald-500/50 text-emerald-300",
  manual_ready: "border-amber-500/50 text-amber-300",
  failed: "border-rose-500/50 text-rose-300",
  blocked: "border-rose-500/50 text-rose-300",
  cancelled: "border-slate-600 text-slate-400",
};

function JobStatusBadge({ status }: { status: JobStatus }) {
  return (
    <span className={`inline-block rounded-full border px-2 py-0.5 text-[11px] ${JOB_TONE[status]}`} data-testid="job-status">
      {JOB_STATUS_LABELS[status] ?? status}
    </span>
  );
}

function errorText(err: unknown, fallback: string): string {
  return err instanceof ApiError ? err.message : fallback;
}

type JobFilter = "" | "scheduled" | "manual_ready" | "published" | "failed" | "blocked";
const JOB_FILTERS: Record<JobFilter, string> = {
  "": "Semua",
  scheduled: "Terjadwal",
  manual_ready: "Manual",
  published: "Terpublikasi",
  failed: "Gagal",
  blocked: "Ditahan",
};

// ---------------------------------------------------------------------------- manual package

function CopyField({ label, value, multiline = false }: { label: string; value: string; multiline?: boolean }) {
  const [copied, setCopied] = useState(false);
  async function copy() {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      setCopied(false);
    }
  }
  return (
    <div className="space-y-1">
      <div className="flex items-center justify-between text-xs text-slate-400">
        <span>{label}</span>
        <button className="text-indigo-300 hover:underline" onClick={() => void copy()} aria-label={`Salin ${label}`}>
          {copied ? "Tersalin ✓" : "Salin"}
        </button>
      </div>
      {multiline ? (
        <pre className="max-h-40 overflow-y-auto whitespace-pre-wrap rounded border border-slate-800 bg-slate-950 p-2 font-sans text-xs text-slate-200">{value || "—"}</pre>
      ) : (
        <div className="rounded border border-slate-800 bg-slate-950 px-2 py-1 text-sm text-slate-200">{value || "—"}</div>
      )}
    </div>
  );
}

function ManualPackageDialog({ job, canManage, onClose, onChanged }: { job: PublishJob; canManage: boolean; onClose: () => void; onChanged: () => void }) {
  const [pkg, setPkg] = useState<ManualPackage | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [url, setUrl] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.publishing
      .manualPackage(job.id)
      .then(setPkg)
      .catch((err) => setError(errorText(err, "Gagal memuat paket manual.")));
  }, [job.id]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const kind = pkg?.kind ?? "video";

  async function markPublished() {
    setBusy(true);
    try {
      await api.publishing.markPublished(job.id, url.trim());
      onChanged();
      onClose();
    } catch (err) {
      setError(errorText(err, "Gagal menandai terpublikasi."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="fixed inset-0 z-40 flex items-start justify-center overflow-y-auto bg-black/60 p-4" role="dialog" aria-label="Paket upload manual" data-testid="manual-package">
      <div className="w-full max-w-3xl space-y-3 rounded-xl border border-slate-800 bg-slate-950 p-4 shadow-2xl">
        <div className="flex items-start justify-between gap-2">
          <div>
            <h2 className="text-lg font-semibold text-slate-100">Paket upload manual — {job.platform_label}</h2>
            <p className="text-xs text-slate-400">
              {job.artifact_title} · v{job.version}
            </p>
          </div>
          <Button onClick={onClose} aria-label="Tutup paket manual">
            ✕
          </Button>
        </div>
        {error && <Alert>{error}</Alert>}
        {pkg && (
          <>
            {!pkg.approval_valid && <Alert>Approval sudah tidak berlaku — jangan upload. Minta review ulang di Approval Center.</Alert>}
            {!pkg.hash_ok && <Alert>File {kind === "video" ? "video" : "bundle situs"} berubah sejak disetujui (hash tidak cocok) — jangan publikasikan.</Alert>}
            {pkg.url_missing && (
              <Alert data-testid="url-missing">
                Situs belum online — caption masih berisi <code>{"{url}"}</code>. Deploy situs dulu (job Website), baru posting.
              </Alert>
            )}
            <ol className="list-decimal space-y-1 pl-5 text-xs text-slate-300">
              {kind === "deploy" ? (
                <>
                  <li>Unduh ZIP situs di bawah — ini bundle persis yang disetujui (SHA-256 {pkg.video_sha256.slice(0, 12)}…).</li>
                  <li>Deploy ZIP ke hosting pilihan Anda (mis. drag &amp; drop di {pkg.label} hosting / Netlify Drop).</li>
                  <li>Tempel URL situs yang sudah online lalu klik “Tandai terpublikasi” — URL ini dipakai oleh posting promosi.</li>
                </>
              ) : (
                <>
                  <li>{kind === "social" ? "Unduh gambar promosi (opsional)" : "Unduh video (dan thumbnail)"} di bawah — file persis yang disetujui (SHA-256 {pkg.video_sha256.slice(0, 12)}…).</li>
                  <li>Buka halaman resmi {pkg.label}, lalu tempel {kind === "social" ? "teks posting" : "judul, caption, dan hashtag"}.</li>
                  <li>Setelah tayang, tempel URL postingan dan klik “Tandai terpublikasi”.</li>
                </>
              )}
            </ol>
            <div className="grid gap-3 md:grid-cols-[160px_1fr]">
              <div className="space-y-2">
                <Thumbnail assetId={pkg.thumbnail_asset_id} title={job.artifact_title} />
                {kind !== "social" && (
                  <Button className="w-full" onClick={() => pkg.video_asset_id && void downloadAsset(pkg.video_asset_id)} disabled={!pkg.video_asset_id || !pkg.hash_ok} data-testid="manual-download">
                    {kind === "deploy" ? "⬇ Unduh ZIP situs" : "⬇ Unduh video"}
                  </Button>
                )}
                <Button className="w-full" onClick={() => pkg.thumbnail_asset_id && void downloadAsset(pkg.thumbnail_asset_id)} disabled={!pkg.thumbnail_asset_id}>
                  {kind === "video" ? "⬇ Unduh thumbnail" : "⬇ Unduh gambar OG"}
                </Button>
                <a
                  href={pkg.upload_page}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="block rounded-lg border border-slate-700 px-3 py-1.5 text-center text-sm text-indigo-300 hover:bg-slate-800"
                >
                  Buka {pkg.label} ↗
                </a>
              </div>
              <div className="space-y-2">
                {pkg.title && <CopyField label="Judul" value={pkg.title} />}
                <CopyField label={kind === "deploy" ? "Deskripsi situs" : kind === "social" ? "Teks posting" : "Caption"} value={pkg.caption} multiline />
                {pkg.hashtags.length > 0 && <CopyField label="Hashtag" value={pkg.hashtags.join(" ")} />}
                {pkg.site_url && <CopyField label="URL situs" value={pkg.site_url} />}
                <p className="text-xs text-slate-500">
                  Waktu disarankan: {formatDateTime(pkg.suggested_time)} · approval berlaku s/d {formatDateTime(pkg.expires_at)}
                </p>
              </div>
            </div>
            {canManage && job.actions.includes("mark_published") && (
              <div className="flex flex-wrap items-end gap-2 border-t border-slate-800 pt-3">
                <label className="min-w-[240px] flex-1 text-xs text-slate-400">
                  {kind === "deploy" ? "URL situs yang sudah online (wajib)" : "URL postingan (opsional)"}
                  <input
                    value={url}
                    onChange={(e) => setUrl(e.target.value)}
                    placeholder="https://…"
                    maxLength={512}
                    className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1 text-sm text-slate-100"
                  />
                </label>
                <Button variant="primary" onClick={() => void markPublished()} disabled={busy || !pkg.approval_valid || !pkg.hash_ok || (kind === "deploy" && !/^https?:\/\//.test(url.trim())) || !!pkg.url_missing}
                  data-testid="mark-published"
                >
                  Tandai terpublikasi
                </Button>
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------- channels

const CHANNEL_GROUPS: { kind: "video" | "deploy" | "social"; label: string }[] = [
  { kind: "video", label: "Video" },
  { kind: "deploy", label: "Website (deploy)" },
  { kind: "social", label: "Promosi media sosial" },
];

function ChannelCard({ channel, canManage, onChanged }: { channel: PublishingChannel; canManage: boolean; onChanged: () => void }) {
  const [form, setForm] = useState<ChannelUpdateInput>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const value = { ...channel, ...form };
  const dirty = Object.keys(form).length > 0;

  async function run(action: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await action();
      setForm({});
      onChanged();
    } catch (err) {
      setError(errorText(err, "Aksi gagal."));
    } finally {
      setBusy(false);
    }
  }

  async function connect(adapter: "mock" | "youtube" | "netlify") {
    setBusy(true);
    setError(null);
    try {
      const result = await api.publishing.connect(channel.platform, adapter);
      if (result.authorization_url) {
        // Redirect ke halaman persetujuan resmi Google (OAuth). Token TIDAK pernah lewat frontend.
        window.location.assign(result.authorization_url);
        return;
      }
      onChanged();
    } catch (err) {
      setError(errorText(err, "Gagal menghubungkan akun."));
    } finally {
      setBusy(false);
    }
  }

  const input = "rounded border border-slate-700 bg-slate-950 px-1.5 py-0.5 text-xs text-slate-100";
  return (
    <div className="space-y-2 rounded-lg border border-slate-800 p-3 text-sm" data-testid={`channel-${channel.platform}`}>
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-medium text-slate-100">{channel.label}</span>
        <span className={channel.mode === "api" ? "text-xs text-emerald-300" : "text-xs text-amber-300"}>{channel.mode === "api" ? "Upload otomatis (API)" : "Manual"}</span>
        {channel.connected ? (
          <span className="text-xs text-slate-300">
            Terhubung: {channel.account_label} {channel.mock && <MockTag />}
          </span>
        ) : (
          <span className="text-xs text-slate-500">Belum terhubung</span>
        )}
      </div>
      {channel.manual_reason && <p className="text-xs text-slate-500">{channel.manual_reason}</p>}
      {error && <Alert>{error}</Alert>}
      {canManage && (
        <>
          <div className="flex flex-wrap gap-2">
            {!channel.connected && channel.api_adapters.includes("youtube") && (
              <Button
                variant="primary"
                onClick={() => void connect("youtube")}
                disabled={busy || !channel.oauth_configured}
                title={channel.oauth_configured ? "Login Google resmi (OAuth)" : "Isi YOUTUBE_CLIENT_ID & YOUTUBE_CLIENT_SECRET di .env backend dulu (lihat docs/PUBLISHING.md)"}
                data-testid={`connect-youtube-${channel.platform}`}
              >
                Hubungkan YouTube (OAuth)
              </Button>
            )}
            {!channel.connected && channel.api_adapters.includes("netlify") && (
              <Button
                variant="primary"
                onClick={() => void connect("netlify")}
                disabled={busy || !channel.netlify_configured}
                title={channel.netlify_configured ? "Verifikasi token Netlify di backend (GET /user)" : "Isi NETLIFY_AUTH_TOKEN di .env backend dulu (lihat docs/WEBSITE_STARTUP.md)"}
                data-testid={`connect-netlify-${channel.platform}`}
              >
                Hubungkan Netlify (API resmi)
              </Button>
            )}
            {!channel.connected && channel.api_adapters.includes("mock") && (
              <Button onClick={() => void connect("mock")} disabled={busy} data-testid={`connect-mock-${channel.platform}`}>
                Hubungkan akun MOCK (uji)
              </Button>
            )}
            {channel.connected && (
              <Button
                variant="danger"
                onClick={() => window.confirm(`Putuskan ${channel.label}? Job API yang terjadwal akan ditahan.`) && void run(() => api.publishing.disconnect(channel.platform))}
                disabled={busy}
              >
                Putuskan akun
              </Button>
            )}
          </div>
          {channel.api_adapters.includes("netlify") && !channel.netlify_configured && (
            <p className="text-xs text-slate-500">NETLIFY_AUTH_TOKEN belum diisi di .env backend — deploy situs memakai MOCK atau manual (ZIP). Lihat docs/WEBSITE_STARTUP.md.</p>
          )}
          {channel.api_adapters.includes("youtube") && !channel.oauth_configured && (
            <p className="text-xs text-slate-500">OAuth YouTube belum dikonfigurasi di backend (YOUTUBE_CLIENT_ID/SECRET). Lihat docs/PUBLISHING.md.</p>
          )}
          <div className="grid grid-cols-2 gap-2 text-xs text-slate-400 md:grid-cols-3">
            <label>
              Mode
              <select
                className={`${input} block w-full`}
                value={value.mode}
                onChange={(e) => setForm({ ...form, mode: e.target.value as "manual" | "api" })}
                aria-label={`Mode ${channel.label}`}
              >
                <option value="manual">Manual</option>
                <option value="api" disabled={!channel.connected}>
                  API otomatis
                </option>
              </select>
            </label>
            <label>
              Batas per hari
              <input
                type="number"
                min={0}
                max={100}
                className={`${input} block w-full`}
                value={value.daily_limit}
                onChange={(e) => setForm({ ...form, daily_limit: Number(e.target.value) })}
              />
            </label>
            <label>
              Visibilitas
              <select
                className={`${input} block w-full`}
                value={value.visibility}
                onChange={(e) => setForm({ ...form, visibility: e.target.value as PublishingChannel["visibility"] })}
              >
                <option value="public">Publik</option>
                <option value="unlisted">Tidak tercantum</option>
                <option value="private">Privat</option>
              </select>
            </label>
            <label>
              Jendela mulai
              <input type="time" className={`${input} block w-full`} value={value.window_start} onChange={(e) => setForm({ ...form, window_start: e.target.value })} />
            </label>
            <label>
              Jendela selesai
              <input type="time" className={`${input} block w-full`} value={value.window_end} onChange={(e) => setForm({ ...form, window_end: e.target.value })} />
            </label>
            <label>
              Jam default
              <input type="time" className={`${input} block w-full`} value={value.default_time} onChange={(e) => setForm({ ...form, default_time: e.target.value })} />
            </label>
          </div>
          {dirty && (
            <div className="flex gap-2">
              <Button variant="primary" onClick={() => void run(() => api.publishing.updateChannel(channel.platform, form))} disabled={busy} data-testid={`save-channel-${channel.platform}`}>
                Simpan
              </Button>
              <Button onClick={() => setForm({})} disabled={busy}>
                Batal
              </Button>
            </div>
          )}
        </>
      )}
      {!canManage && (
        <p className="text-xs text-slate-500">
          Jendela {channel.window_start}–{channel.window_end} · {channel.daily_limit}/hari · {channel.visibility}
        </p>
      )}
    </div>
  );
}

function ChecklistEditor({ items, onSaved }: { items: string[]; onSaved: () => void }) {
  const [text, setText] = useState(items.join("\n"));
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  useEffect(() => setText(items.join("\n")), [items]);
  async function save() {
    try {
      await api.approvals.saveChecklist(text.split("\n").map((l) => l.trim()).filter(Boolean));
      setError(null);
      setSaved(true);
      onSaved();
    } catch (err) {
      setError(errorText(err, "Gagal menyimpan checklist."));
    }
  }
  return (
    <Card title="Checklist approval">
      <div className="space-y-2 text-xs">
        <p className="text-slate-500">Satu butir per baris (maks. 10). Semua butir wajib dicentang Manager sebelum tombol Setujui aktif.</p>
        <textarea
          aria-label="Butir checklist"
          value={text}
          onChange={(e) => {
            setText(e.target.value);
            setSaved(false);
          }}
          className="h-28 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1"
        />
        {error && <Alert>{error}</Alert>}
        <div className="flex items-center gap-2">
          <Button onClick={() => void save()} disabled={text.trim() === items.join("\n")}>
            Simpan checklist
          </Button>
          {saved && <span className="text-emerald-300">Tersimpan</span>}
        </div>
      </div>
    </Card>
  );
}

// ---------------------------------------------------------------------------- page

export function PublishingCenterPage() {
  const canManage = useAuthStore((s) => s.can("publishing:manage"));
  const canSettings = useAuthStore((s) => s.can("settings:manage"));
  const selectedMission = useMissionStore((s) => s.selectedId);
  const [params, setParams] = useSearchParams();
  const [status, setStatus] = useState<PublishingStatus | null>(null);
  const [jobs, setJobs] = useState<PublishJob[] | null>(null);
  const [filter, setFilter] = useState<JobFilter>("");
  const [error, setError] = useState<string | null>(null);
  const [packageJob, setPackageJob] = useState<PublishJob | null>(null);
  const [oauthNotice] = useState(() => ({ result: params.get("oauth"), message: params.get("message"), platform: params.get("platform") }));

  useEffect(() => {
    if (params.has("oauth")) setParams({}, { replace: true });
  }, [params, setParams]);

  const load = useCallback(async () => {
    try {
      const [s, j] = await Promise.all([api.publishing.status(), api.publishing.jobs({ status: filter || undefined, mission_id: selectedMission })]);
      setStatus(s);
      setJobs(j);
      setError(null);
    } catch (err) {
      setError(errorText(err, "Gagal memuat Publishing Center."));
    }
  }, [filter, selectedMission]);
  useAutoRefresh(load, 10_000);

  async function act(job: PublishJob, action: "cancel" | "retry") {
    if (action === "cancel" && !window.confirm(`Batalkan upload "${job.artifact_title}" ke ${job.platform_label}?`)) return;
    try {
      await (action === "cancel" ? api.publishing.cancel(job.id) : api.publishing.retry(job.id));
      await load();
    } catch (err) {
      setError(errorText(err, "Aksi gagal."));
    }
  }

  return (
    <div className="space-y-4">
      {oauthNotice.result === "connected" && <Alert tone="success">Akun {oauthNotice.platform} berhasil terhubung lewat OAuth resmi.</Alert>}
      {oauthNotice.result === "error" && <Alert>OAuth gagal: {oauthNotice.message ?? "tidak diketahui"}</Alert>}
      {error && <Alert>{error}</Alert>}
      {status && (
        <div className="grid gap-2 md:grid-cols-3" data-testid="publishing-status">
          <div className={`rounded-lg border p-3 text-sm ${status.publishing_enabled ? "border-emerald-500/40 text-emerald-200" : "border-amber-500/40 text-amber-200"}`}>
            <div className="font-medium">PUBLISHING_ENABLED = {String(status.publishing_enabled)}</div>
            <div className="text-xs opacity-80">
              {status.publishing_enabled ? "Upload API otomatis aktif untuk job yang disetujui." : "Upload API ditahan. Mode manual tetap bisa dipakai. Ubah di .env backend."}
            </div>
          </div>
          <div className={`rounded-lg border p-3 text-sm ${status.kill_switch_active ? "border-rose-500/40 text-rose-200" : "border-slate-800 text-slate-300"}`}>
            <div className="font-medium">Kill Switch {status.kill_switch_active ? "AKTIF" : "mati"}</div>
            <div className="text-xs opacity-80">{status.kill_switch_active ? "Semua upload diblokir." : "Tidak memblokir upload."}</div>
          </div>
          <div className="rounded-lg border border-slate-800 p-3 text-sm text-slate-300">
            <div className="font-medium">
              <Link to="/approvals" className="text-indigo-300 hover:underline">
                {status.pending_reviews} menunggu review
              </Link>
            </div>
            <div className="text-xs text-slate-400">
              Wajib review Manager: {String(status.require_manager_review_before_upload)} · publish tanpa approval: {String(status.allow_unapproved_publish)} · zona {status.timezone}
            </div>
          </div>
        </div>
      )}

      <Card
        title="Antrean publikasi"
        actions={
          <div className="flex flex-wrap gap-1">
            {(Object.keys(JOB_FILTERS) as JobFilter[]).map((f) => (
              <button
                key={f || "all"}
                onClick={() => setFilter(f)}
                className={`rounded px-2 py-0.5 text-xs ${filter === f ? "bg-indigo-600 text-white" : "text-slate-400 hover:bg-slate-800"}`}
              >
                {JOB_FILTERS[f]}
                {f && status?.jobs[f] ? ` (${status.jobs[f]})` : ""}
              </button>
            ))}
          </div>
        }
      >
        {jobs && jobs.length === 0 && <p className="text-sm text-slate-500" data-testid="jobs-empty">Belum ada job publikasi. Job dibuat saat Manager menyetujui konten.</p>}
        {jobs && jobs.length > 0 && (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs" data-testid="jobs-table">
              <thead className="text-slate-500">
                <tr>
                  <th className="py-1 pr-2 font-normal">Konten</th>
                  <th className="py-1 pr-2 font-normal">Platform</th>
                  <th className="py-1 pr-2 font-normal">Status</th>
                  <th className="py-1 pr-2 font-normal">Jadwal</th>
                  <th className="py-1 pr-2 font-normal">Hasil</th>
                  <th className="py-1 font-normal" />
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800">
                {jobs.map((job) => (
                  <tr key={job.id} data-testid="job-row">
                    <td className="py-1.5 pr-2 text-slate-200">
                      {job.artifact_title} <span className="text-slate-500">v{job.version}</span>
                    </td>
                    <td className="py-1.5 pr-2 text-slate-300">
                      {job.platform_label} <span className="text-slate-500">({job.mode === "api" ? job.adapter : "manual"})</span> {job.is_mock && <MockTag />}
                    </td>
                    <td className="py-1.5 pr-2">
                      <JobStatusBadge status={job.status} />
                      {job.attempts > 0 && (
                        <span className="ml-1 text-slate-500">
                          {job.attempts}/{job.max_attempts}
                        </span>
                      )}
                      {job.last_error && <div className="mt-0.5 max-w-xs text-rose-300">{job.last_error}</div>}
                    </td>
                    <td className="py-1.5 pr-2 text-slate-400">{formatDateTime(job.published_at ?? job.scheduled_at)}</td>
                    <td className="py-1.5 pr-2">
                      {job.external_url ? (
                        <a href={job.external_url} target="_blank" rel="noopener noreferrer" className="text-indigo-300 hover:underline">
                          {job.is_mock ? "bukti MOCK" : "lihat"} ↗
                        </a>
                      ) : job.external_id ? (
                        <code className="text-slate-400">{job.external_id}</code>
                      ) : (
                        <span className="text-slate-600">—</span>
                      )}
                    </td>
                    <td className="py-1.5">
                      <div className="flex flex-wrap justify-end gap-1">
                        {job.actions.includes("package") && (
                          <Button onClick={() => setPackageJob(job)} data-testid="open-package">
                            Paket manual
                          </Button>
                        )}
                        {canManage && job.actions.includes("mark_published") && !job.actions.includes("package") && (
                          <Button onClick={() => setPackageJob(job)}>Tandai terpublikasi</Button>
                        )}
                        {canManage && job.actions.includes("retry") && <Button onClick={() => void act(job, "retry")}>Coba lagi</Button>}
                        {canManage && job.actions.includes("cancel") && (
                          <Button variant="danger" onClick={() => void act(job, "cancel")}>
                            Batalkan
                          </Button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <div className="grid gap-4 xl:grid-cols-[1fr_340px]">
        <Card title="Akun & jadwal per platform">
          {CHANNEL_GROUPS.map((g) => {
            const list = status?.channels.filter((c) => (c.kind ?? "video") === g.kind) ?? [];
            if (!list.length) return null;
            return (
              <div key={g.kind} className="mb-4" data-testid={`channel-group-${g.kind}`}>
                <h3 className="mb-2 text-xs font-medium uppercase tracking-wide text-slate-500">{g.label}</h3>
                <div className="grid gap-3 md:grid-cols-2">
                  {list.map((c) => (
                    <ChannelCard key={c.platform} channel={c} canManage={canManage} onChanged={() => void load()} />
                  ))}
                </div>
              </div>
            );
          })}
          <p className="mt-3 text-xs text-slate-500">
            Hanya API resmi (YouTube Data API v3 via OAuth). Tidak ada otomasi browser. Token OAuth disimpan terenkripsi di backend — tidak pernah dikirim ke
            browser. TikTok/Instagram/Facebook memakai Manual Publishing sampai integrasi resmi tersedia. Deploy website memakai Netlify API resmi (token hanya
            di .env backend) atau ZIP manual; posting promosi X/LinkedIn/Facebook/Instagram saat ini MOCK atau manual.
          </p>
        </Card>
        {status && canSettings && <ChecklistEditor items={status.checklist} onSaved={() => void load()} />}
      </div>

      {packageJob && <ManualPackageDialog job={packageJob} canManage={canManage} onClose={() => setPackageJob(null)} onChanged={() => void load()} />}
    </div>
  );
}
