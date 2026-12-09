import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { BreakdownBars, DailyBarChart } from "../components/charts/Charts";
import { Alert, Button, Card, formatDateTime } from "../components/ui";
import { useAutoRefresh } from "../hooks/useAutoRefresh";
import { api, ApiError } from "../services/api";
import { useAuthStore } from "../stores/authStore";
import { useMissionStore } from "../stores/missionStore";
import type { AnalyticsOverview, AnalyticsRecommendation, AnalyticsReportRecord } from "../types/api";
import { formatUsd } from "./FinancePage";

const RANGES = [7, 30, 90] as const;
type SeriesKey = "outputs" | "published" | "failed_runs";
const SERIES_LABELS: Record<SeriesKey, string> = { outputs: "Output baru", published: "Terpublikasi", failed_runs: "Task run gagal" };
const KIND_LABELS: Record<string, string> = { video: "Video", website: "Situs", startup: "Startup" };

/** Status rekomendasi selalu ikon + label, tidak hanya warna. */
const SEVERITY: Record<AnalyticsRecommendation["severity"], { icon: string; label: string; tone: string }> = {
  warning: { icon: "▲", label: "Perlu perhatian", tone: "border-amber-500/50 text-amber-300" },
  info: { icon: "ℹ", label: "Info", tone: "border-sky-500/50 text-sky-300" },
  good: { icon: "✓", label: "Baik", tone: "border-emerald-500/50 text-emerald-300" },
};

export function formatPct(value: number | null): string {
  return value === null ? "—" : `${Math.round(value * 100)}%`;
}

function errorText(err: unknown, fallback: string): string {
  return err instanceof ApiError ? err.message : fallback;
}

function Stat({ label, value, sub, testId }: { label: string; value: string; sub?: string; testId?: string }) {
  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-4">
      <div className="text-xs text-slate-400">{label}</div>
      <div className="mt-1 text-2xl font-semibold tabular-nums text-slate-100" data-testid={testId}>
        {value}
      </div>
      {sub && <div className="text-xs text-slate-500">{sub}</div>}
    </div>
  );
}

function Recommendations({ items, methodLabel }: { items: AnalyticsRecommendation[]; methodLabel: string }) {
  return (
    <div className="space-y-2" data-testid="recommendations">
      <p className="text-xs text-slate-500">Metode: {methodLabel}. Setiap rekomendasi menyertakan angka yang memicunya.</p>
      <ul className="space-y-2">
        {items.map((r) => {
          const sev = SEVERITY[r.severity] ?? SEVERITY.info;
          return (
            <li key={r.id} className="rounded-lg border border-slate-800 p-3" data-testid="recommendation">
              <div className="flex flex-wrap items-center gap-2">
                <span className={`rounded-full border px-2 py-0.5 text-[11px] ${sev.tone}`}>
                  {sev.icon} {sev.label}
                </span>
                <span className="text-sm font-medium text-slate-100">{r.title}</span>
              </div>
              <p className="mt-1 text-sm text-slate-300">{r.detail}</p>
              <p className="mt-1 text-[11px] text-slate-500">
                Bukti: {Object.entries(r.evidence).map(([k, v]) => `${k}=${String(v)}`).join(", ")}
              </p>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

export function AnalyticsPage() {
  const { missions, selectedId } = useMissionStore();
  const canManage = useAuthStore((s) => s.can("missions:manage"));
  const [days, setDays] = useState<number>(30);
  const [series, setSeries] = useState<SeriesKey>("outputs");
  const [data, setData] = useState<AnalyticsOverview | null>(null);
  const [reports, setReports] = useState<AnalyticsReportRecord[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const mission = missions.find((m) => m.id === selectedId) ?? null;

  const load = useCallback(async () => {
    try {
      const [overview, list] = await Promise.all([api.analytics.overview(days, selectedId), api.analytics.reports(selectedId)]);
      setData(overview);
      setReports(list);
      setError(null);
    } catch (err) {
      setError(errorText(err, "Gagal memuat analytics."));
    }
  }, [days, selectedId]);

  useEffect(() => {
    void load();
  }, [load]);
  useAutoRefresh(load, 60_000);

  async function createReport() {
    setBusy(true);
    setNotice(null);
    try {
      const report = await api.analytics.createReport(days, selectedId);
      setNotice(report.brain_path ? `Laporan disimpan ke Brain: ${report.brain_path}` : "Laporan disimpan (catatan Brain gagal ditulis).");
      await load();
    } catch (err) {
      setError(errorText(err, "Gagal membuat laporan."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-4" data-testid="analytics-page">
      <div className="flex flex-wrap items-center gap-2">
        <div className="flex rounded-lg border border-slate-700 p-0.5" role="group" aria-label="Periode">
          {RANGES.map((d) => (
            <button
              key={d}
              className={`rounded-md px-3 py-1 text-sm ${days === d ? "bg-indigo-500/20 text-indigo-200" : "text-slate-400 hover:text-slate-200"}`}
              aria-pressed={days === d}
              onClick={() => setDays(d)}
              data-testid={`range-${d}`}
            >
              {d} hari
            </button>
          ))}
        </div>
        <span className="text-xs text-slate-500">{mission ? `Misi: ${mission.name}` : "Semua misi"}</span>
        {canManage && (
          <Button variant="primary" className="ml-auto" onClick={() => void createReport()} disabled={busy} data-testid="create-report">
            {busy ? "Menyusun…" : "Buat laporan & simpan ke Brain"}
          </Button>
        )}
      </div>
      {error && <Alert>{error}</Alert>}
      {notice && <Alert tone="success">{notice}</Alert>}

      {data && (
        <>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5" data-testid="analytics-totals">
            <Stat
              label="Output baru"
              value={String(data.outputs.total)}
              sub={Object.entries(data.outputs.by_kind).map(([k, v]) => `${KIND_LABELS[k] ?? k} ${v}`).join(" · ") || "—"}
              testId="stat-outputs"
            />
            <Stat label="Rata-rata QC" value={data.outputs.qc_avg === null ? "—" : String(data.outputs.qc_avg)} sub={`${data.outputs.qc_failed} versi gagal QC`} />
            <Stat
              label="Disetujui Manager"
              value={formatPct(data.reviews.approval_rate)}
              sub={`${data.reviews.decided} keputusan · ${data.reviews.pending} menunggu`}
              testId="stat-approval"
            />
            <Stat label="Terpublikasi" value={String(data.publishing.published)} sub={`${data.publishing.mock} MOCK · ${data.publishing.failed} gagal`} testId="stat-published" />
            <Stat label="Biaya periode" value={formatUsd(data.cost.total)} sub={`${data.cost.mock_calls}/${data.cost.calls} panggilan MOCK`} />
          </div>
          <Alert tone="info">
            <span data-testid="external-note">{data.external.note}</span>
          </Alert>

          <Card title="Aktivitas harian">
            <div className="mb-2 flex flex-wrap gap-1" role="group" aria-label="Seri">
              {(Object.keys(SERIES_LABELS) as SeriesKey[]).map((k) => (
                <button
                  key={k}
                  className={`rounded-md border px-2 py-0.5 text-xs ${series === k ? "border-indigo-400 text-indigo-200" : "border-slate-700 text-slate-400"}`}
                  aria-pressed={series === k}
                  onClick={() => setSeries(k)}
                  data-testid={`series-${k}`}
                >
                  {SERIES_LABELS[k]}
                </button>
              ))}
            </div>
            <DailyBarChart
              data={data.series.map((d) => ({ day: d.day, value: d[series] }))}
              label={SERIES_LABELS[series]}
              format={(v) => (Number.isInteger(v) ? String(v) : v.toFixed(1))}
              range={`${data.period.days} hari (${data.period.start} s.d. ${data.period.end})`}
            />
          </Card>

          <div className="grid gap-4 lg:grid-cols-2">
            <Card title="Rekomendasi">
              <Recommendations items={data.recommendations} methodLabel={data.method_label} />
            </Card>
            <Card title="Publikasi per platform">
              {data.publishing.platforms.length === 0 ? (
                <p className="text-xs text-slate-500">Belum ada job publikasi pada periode ini.</p>
              ) : (
                <div className="space-y-4">
                  <BreakdownBars
                    items={data.publishing.platforms.map((p) => ({ key: p.platform, label: p.platform, value: p.published, mock: p.mock > 0 && p.mock === p.total }))}
                    format={(v) => `${v} tayang`}
                    testId="by-platform"
                  />
                  <table className="w-full text-xs" data-testid="platform-table">
                    <thead className="text-slate-400">
                      <tr>
                        <th className="px-2 py-1 text-left font-normal">Platform</th>
                        <th className="px-2 py-1 text-right font-normal">Tayang</th>
                        <th className="px-2 py-1 text-right font-normal">Gagal/ditahan</th>
                        <th className="px-2 py-1 text-right font-normal">Manual</th>
                        <th className="px-2 py-1 text-right font-normal">MOCK</th>
                        <th className="px-2 py-1 text-right font-normal">Sukses</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.publishing.platforms.map((p) => (
                        <tr key={p.platform} className="border-t border-slate-800 text-slate-200">
                          <td className="px-2 py-1">{p.platform}</td>
                          <td className="px-2 py-1 text-right tabular-nums">{p.published}</td>
                          <td className="px-2 py-1 text-right tabular-nums">{p.failed}</td>
                          <td className="px-2 py-1 text-right tabular-nums">{p.manual}</td>
                          <td className="px-2 py-1 text-right tabular-nums">{p.mock}</td>
                          <td className="px-2 py-1 text-right tabular-nums">{formatPct(p.success_rate)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Card>
          </div>

          <div className="grid gap-4 lg:grid-cols-2">
            <Card title="Output per jenis">
              <BreakdownBars
                items={Object.entries(data.outputs.by_kind).map(([k, v]) => ({ key: k, label: KIND_LABELS[k] ?? k, value: v }))}
                format={(v) => String(v)}
                testId="by-kind"
              />
            </Card>
            <Card title="Runtime agent">
              <dl className="grid grid-cols-2 gap-2 text-sm">
                <dt className="text-slate-400">Berhasil</dt>
                <dd className="text-right tabular-nums text-slate-100">{data.runs.succeeded}</dd>
                <dt className="text-slate-400">Gagal</dt>
                <dd className="text-right tabular-nums text-slate-100" data-testid="runs-failed">
                  {data.runs.failed} ({formatPct(data.runs.failure_rate)})
                </dd>
                <dt className="text-slate-400">Rata-rata durasi</dt>
                <dd className="text-right tabular-nums text-slate-100">{data.runs.avg_seconds === null ? "—" : `${data.runs.avg_seconds} dtk`}</dd>
                <dt className="text-slate-400">Versi revisi dibuat</dt>
                <dd className="text-right tabular-nums text-slate-100">{data.outputs.revisions}</dd>
              </dl>
            </Card>
          </div>

          <Card title="Per misi">
            <div className="overflow-x-auto">
              <table className="w-full text-sm" data-testid="mission-table">
                <thead className="text-xs text-slate-400">
                  <tr>
                    <th className="px-2 py-1 text-left font-normal">Misi</th>
                    <th className="px-2 py-1 text-right font-normal">Output</th>
                    <th className="px-2 py-1 text-right font-normal">Tayang</th>
                    <th className="px-2 py-1 text-right font-normal">Run gagal</th>
                    <th className="px-2 py-1 text-right font-normal">Biaya</th>
                  </tr>
                </thead>
                <tbody>
                  {data.by_mission.map((m) => (
                    <tr key={m.mission_id} className="border-t border-slate-800 text-slate-200">
                      <td className="px-2 py-1.5">
                        {m.name} <span className="text-xs text-slate-500">· {m.status}</span>
                      </td>
                      <td className="px-2 py-1.5 text-right tabular-nums">{m.outputs}</td>
                      <td className="px-2 py-1.5 text-right tabular-nums">{m.published}</td>
                      <td className="px-2 py-1.5 text-right tabular-nums">{m.failed_runs}</td>
                      <td className="px-2 py-1.5 text-right tabular-nums">{formatUsd(m.cost)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
        </>
      )}

      <Card title="Laporan tersimpan (05-learnings/analytics)">
        {reports.length === 0 ? (
          <p className="text-xs text-slate-500">Belum ada laporan. Laporan mingguan juga dibuat otomatis oleh sistem.</p>
        ) : (
          <ul className="space-y-2" data-testid="report-list">
            {reports.map((r) => (
              <li key={r.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-800 p-2 text-sm" data-testid="report-item">
                <span className="text-slate-200">
                  {r.period_start} s.d. {r.period_end}
                  <span className="text-xs text-slate-500">
                    {" "}
                    · {r.recommendations.length} rekomendasi · {r.created_by_label} · {formatDateTime(r.created_at)}
                  </span>
                </span>
                {r.brain_path && (
                  <Link className="text-xs text-indigo-300 hover:underline" to={`/brain?path=${encodeURIComponent(r.brain_path)}`}>
                    Buka di Brain
                  </Link>
                )}
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}
