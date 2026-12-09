import { useCallback, useEffect, useState } from "react";
import { BreakdownBars, LimitMeter } from "../components/charts/Charts";
import { Alert, Button, Card, formatDateTime } from "../components/ui";
import { api, ApiError } from "../services/api";
import { useAuthStore } from "../stores/authStore";
import type { BackupItem, RetentionCandidate, SystemMonitor } from "../types/api";

const GB = 1024 ** 3;

export function formatBytes(value: number): string {
  if (value < 1024) return `${value} B`;
  if (value < 1024 ** 2) return `${(value / 1024).toFixed(1)} KB`;
  if (value < GB) return `${(value / 1024 ** 2).toFixed(1)} MB`;
  return `${(value / GB).toFixed(2)} GB`;
}

const JOB_LABELS: Record<string, string> = {
  temp_cleanup: "Pembersihan temp (tiap jam)",
  analytics_snapshot: "Snapshot analytics (harian)",
  brain_keeper: "Brain Keeper (harian)",
  daily_standup: "Daily Standup (harian)",
  weekly_report: "Laporan analytics mingguan",
  backup: "Backup terjadwal",
};

function StatusDot({ ok, enabled }: { ok?: boolean; enabled: boolean }) {
  if (!enabled) return <span className="text-xs text-slate-500">Nonaktif</span>;
  if (ok === undefined) return <span className="text-xs text-slate-500">Belum berjalan</span>;
  return ok ? (
    <span className="text-xs text-emerald-300">✓ Berhasil</span>
  ) : (
    <span className="text-xs font-medium text-rose-300">✕ Gagal</span>
  );
}

function download(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** Monitoring: pemakaian storage & kuota, pembersihan, retensi (konfirmasi Manager), backup, housekeeping. */
export function MonitoringPage() {
  const canManage = useAuthStore((s) => s.can("settings:manage"));
  const [data, setData] = useState<SystemMonitor | null>(null);
  const [backups, setBackups] = useState<BackupItem[]>([]);
  const [candidates, setCandidates] = useState<RetentionCandidate[] | null>(null);
  const [picked, setPicked] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [monitor, list, retention] = await Promise.all([api.system.monitor(), api.system.backups(), api.system.retention()]);
      setData(monitor);
      setBackups(list);
      setCandidates(retention.candidates);
      setPicked((p) => p.filter((id) => retention.candidates.some((c) => c.version_id === id)));
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Gagal memuat monitoring.");
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function act(key: string, fn: () => Promise<string>) {
    setBusy(key);
    setNotice(null);
    try {
      setNotice(await fn());
      setError(null);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Aksi gagal.");
    } finally {
      setBusy(null);
    }
  }

  const storage = data?.storage;
  const selectedBytes = (candidates ?? []).filter((c) => picked.includes(c.version_id)).reduce((n, c) => n + c.bytes, 0);

  return (
    <div className="space-y-4">
      {error && <Alert>{error}</Alert>}
      {notice && <Alert tone="success">{notice}</Alert>}
      {storage?.warnings.map((w, i) => (
        <div
          key={i}
          role="alert"
          data-testid="storage-warning"
          className={`flex items-center gap-2 rounded-lg border px-3 py-2 text-sm ${w.level === "critical" ? "border-[#dc3c3d]/60 text-rose-100" : "border-[#fbb315]/60 text-amber-100"}`}
        >
          <span aria-hidden style={{ color: w.level === "critical" ? "#dc3c3d" : "#fbb315" }}>
            {w.level === "critical" ? "■" : "▲"}
          </span>
          <span className="font-medium">{w.level === "critical" ? "Kritis" : "Peringatan"}:</span> {w.message}
        </div>
      ))}

      {storage && (
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          {[
            { id: "stat-storage", label: "Storage aplikasi", value: formatBytes(storage.total_bytes) },
            { id: "stat-disk", label: "Ruang disk kosong", value: `${storage.disk.free_gb} GB` },
            { id: "stat-vault", label: "Vault Brain", value: formatBytes(storage.vault.bytes), hint: `riwayat Git ${formatBytes(storage.vault.git_bytes)}` },
            { id: "stat-backups", label: "Arsip backup", value: formatBytes(storage.backups_bytes) },
          ].map((s) => (
            <div key={s.id} className="rounded-xl border border-slate-800 bg-slate-900/60 p-4" data-testid={s.id}>
              <p className="text-xs text-slate-400">{s.label}</p>
              <p className="mt-1 text-2xl font-semibold tabular-nums text-slate-100">{s.value}</p>
              {s.hint && <p className="text-xs text-slate-500">{s.hint}</p>}
            </div>
          ))}
        </div>
      )}

      {storage && (
        <div className="grid gap-4 xl:grid-cols-2">
          <Card title="Pemakaian per folder">
            <BreakdownBars
              testId="by-category"
              items={storage.categories.filter((c) => c.bytes > 0).sort((a, b) => b.bytes - a.bytes).map((c) => ({ key: c.name, label: c.name, value: c.bytes }))}
              format={formatBytes}
              empty="Storage masih kosong."
            />
          </Card>
          <Card title="Kuota">
            <div className="space-y-3" data-testid="quotas">
              {storage.quota.max_gb !== null && <LimitMeter label="Storage aplikasi" spent={storage.total_bytes} limit={storage.quota.max_gb * GB} format={formatBytes} />}
              {storage.quota.max_temp_gb !== null && (
                <LimitMeter label="Folder temp" spent={storage.categories.find((c) => c.name === "temp")?.bytes ?? 0} limit={storage.quota.max_temp_gb * GB} format={formatBytes} />
              )}
              {storage.quota.max_mission_gb !== null &&
                storage.missions.slice(0, 5).map((m) => <LimitMeter key={m.mission_id} label={`Misi: ${m.name}`} spent={m.bytes} limit={storage.quota.max_mission_gb! * GB} format={formatBytes} />)}
              {storage.quota.max_gb === null && storage.quota.max_temp_gb === null && storage.quota.max_mission_gb === null && (
                <p className="text-sm text-slate-500">Belum ada kuota (STORAGE_MAX_GB / STORAGE_MAX_TEMP_GB / STORAGE_MAX_MISSION_GB kosong).</p>
              )}
              <p className="text-xs text-slate-500">
                Kuota habis → produksi versi baru ditolak; pekerjaan berjalan tidak dihentikan. Peringatan bila ruang disk &lt; {storage.quota.warning_free_gb} GB.
              </p>
            </div>
          </Card>
          <Card title="Pemakaian per misi">
            <BreakdownBars
              testId="by-mission-storage"
              items={storage.missions.slice(0, 10).map((m) => ({ key: m.mission_id, label: m.name, value: m.bytes }))}
              format={formatBytes}
              empty="Belum ada file produksi."
            />
            {storage.missions.length > 10 && <p className="mt-2 text-xs text-slate-500">Menampilkan 10 terbesar dari {storage.missions.length} misi.</p>}
          </Card>
          <Card
            title="Pembersihan & retensi"
            actions={
              canManage && (
                <Button disabled={busy !== null} onClick={() => void act("temp", async () => {
                  const r = await api.system.cleanupTemp();
                  return `${r.files} file temp dihapus (${formatBytes(r.bytes)}).`;
                })}>
                  Bersihkan temp sekarang
                </Button>
              )
            }
          >
            <div className="space-y-2 text-sm" data-testid="retention">
              <p className="text-xs text-slate-500">
                Otomatis: hanya file di storage/temp yang lebih tua dari {storage.quota.temp_retention_hours} jam. Versi non-final (ditolak/gagal/dibatalkan/digantikan)
                {storage.quota.retention_days ? ` lebih tua dari ${storage.quota.retention_days} hari` : ""} menjadi kandidat dan dihapus HANYA setelah Manager
                mengonfirmasi. Artefak final, versi yang sedang diproses, dan catatan Brain tidak pernah dihapus.
              </p>
              {candidates?.length === 0 && <p className="text-slate-500" data-testid="retention-empty">Tidak ada kandidat retensi.</p>}
              {candidates && candidates.length > 0 && (
                <>
                  <ul className="max-h-56 space-y-1 overflow-y-auto">
                    {candidates.map((c) => (
                      <li key={c.version_id} className="flex items-center gap-2" data-testid="retention-item">
                        {canManage && (
                          <input
                            type="checkbox"
                            aria-label={`Pilih ${c.artifact} v${c.version}`}
                            checked={picked.includes(c.version_id)}
                            onChange={() => setPicked((p) => (p.includes(c.version_id) ? p.filter((x) => x !== c.version_id) : [...p, c.version_id]))}
                          />
                        )}
                        <span className="min-w-0 flex-1 truncate text-slate-200">
                          {c.artifact} v{c.version} <span className="text-slate-500">· {c.mission} · {c.status}</span>
                        </span>
                        <span className="tabular-nums text-slate-400">{formatBytes(c.bytes)}</span>
                      </li>
                    ))}
                  </ul>
                  {canManage && (
                    <Button
                      variant="danger"
                      disabled={picked.length === 0 || busy !== null}
                      onClick={() => {
                        if (!window.confirm(`Hapus file ${picked.length} versi non-final (${formatBytes(selectedBytes)})? Riwayat versi tetap tercatat, file tidak bisa dikembalikan.`)) return;
                        void act("retention", async () => {
                          const r = await api.system.applyRetention(picked);
                          setPicked([]);
                          return `${r.deleted} versi dihapus, ${formatBytes(r.bytes)} dibebaskan.`;
                        });
                      }}
                    >
                      Hapus {picked.length} versi terpilih
                    </Button>
                  )}
                </>
              )}
            </div>
          </Card>
        </div>
      )}

      {data && (
        <div className="grid gap-4 xl:grid-cols-2">
          <Card
            title="Backup database + vault Brain"
            actions={
              canManage && (
                <Button variant="primary" disabled={busy !== null} onClick={() => void act("backup", async () => {
                  const r = await api.system.runBackup();
                  if (r.status !== "succeeded") throw new ApiError(`Backup gagal: ${r.error}`, 500);
                  return `Backup selesai: ${r.file_name} (${formatBytes(r.size_bytes)}).`;
                })}>
                  {busy === "backup" ? "Membuat backup…" : "Backup sekarang"}
                </Button>
              )
            }
          >
            <p className="mb-2 text-xs text-slate-500" data-testid="backup-schedule">
              {data.backup.interval_hours > 0 ? `Otomatis tiap ${data.backup.interval_hours} jam` : "Backup otomatis nonaktif (BACKUP_INTERVAL_HOURS=0)"} · menyimpan{" "}
              {data.backup.keep} arsip terbaru · isi: pg_dump database + seluruh vault (termasuk riwayat Git). Pemulihan: docs/BACKUP_RESTORE.md.
            </p>
            {backups.length === 0 ? (
              <p className="text-sm text-slate-500" data-testid="backup-empty">
                Belum ada backup.
              </p>
            ) : (
              <table className="w-full text-left text-sm" data-testid="backup-table">
                <thead className="text-xs text-slate-500">
                  <tr>
                    <th className="py-1 pr-2 font-normal">Waktu</th>
                    <th className="py-1 pr-2 font-normal">Status</th>
                    <th className="py-1 pr-2 font-normal">Ukuran</th>
                    <th className="py-1 font-normal">Arsip</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70">
                  {backups.map((b) => (
                    <tr key={b.id} data-testid="backup-row">
                      <td className="py-1.5 pr-2 text-slate-300">
                        {formatDateTime(b.created_at)}
                        <span className="block text-xs text-slate-500">{b.trigger === "schedule" ? "terjadwal" : `manual · ${b.created_by_label}`}</span>
                      </td>
                      <td className="py-1.5 pr-2">
                        {b.status === "succeeded" ? (
                          <span className="text-emerald-300">Berhasil</span>
                        ) : b.status === "failed" ? (
                          <span className="text-rose-300" title={b.error}>
                            Gagal: {b.error.slice(0, 80)}
                          </span>
                        ) : (
                          <span className="text-slate-400">Berjalan…</span>
                        )}
                      </td>
                      <td className="py-1.5 pr-2 tabular-nums text-slate-400">{b.size_bytes ? formatBytes(b.size_bytes) : "—"}</td>
                      <td className="py-1.5">
                        {b.available && canManage ? (
                          <button
                            type="button"
                            className="text-indigo-300 hover:underline"
                            onClick={() => void act("download", async () => {
                              const { blob, filename } = await api.system.downloadBackup(b.id);
                              download(blob, filename);
                              return `Mengunduh ${filename}.`;
                            })}
                          >
                            Unduh
                          </button>
                        ) : (
                          <span className="text-xs text-slate-500">{b.rotated ? "dirotasi" : b.available ? "tersedia" : "—"}</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </Card>
          <Card
            title="Housekeeping terjadwal"
            actions={
              canManage && (
                <Button disabled={busy !== null} onClick={() => void act("hk", async () => {
                  const r = await api.system.runHousekeeping();
                  const names = Object.keys(r.ran);
                  return names.length ? `Dijalankan: ${names.map((n) => JOB_LABELS[n] ?? n).join(", ")}.` : "Tidak ada tugas yang jatuh tempo.";
                })}>
                  Jalankan yang jatuh tempo
                </Button>
              )
            }
          >
            <p className="mb-2 text-xs text-slate-500">Dicek tiap {Math.round(data.housekeeping_interval_seconds / 60)} menit oleh backend.</p>
            <ul className="divide-y divide-slate-800/70" data-testid="housekeeping">
              {data.housekeeping.map((j) => (
                <li key={j.job} className="py-2 text-sm" data-testid="housekeeping-job">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-slate-200">{JOB_LABELS[j.job] ?? j.job}</span>
                    <StatusDot ok={j.ok} enabled={j.enabled} />
                  </div>
                  {j.last_run && (
                    <p className="text-xs text-slate-500">
                      {formatDateTime(j.last_run)} · {j.message}
                    </p>
                  )}
                </li>
              ))}
            </ul>
          </Card>
        </div>
      )}
    </div>
  );
}
