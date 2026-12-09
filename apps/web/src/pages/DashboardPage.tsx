import { Link } from "react-router-dom";
import { MetricCard } from "../components/MetricCard";
import { ActionQueue } from "../components/missions/ActionQueue";
import { KpiProgress, MissionStatusBars } from "../components/missions/Charts";
import { KillSwitchBadge, StatusBadge } from "../components/missions/StatusBadge";
import { SafetyPanel } from "../components/SafetyPanel";
import { StatusCard } from "../components/StatusCard";
import type { DashboardSummary, HealthReport } from "../types/api";

interface DashboardPageProps {
  health: HealthReport | null;
  summary: DashboardSummary | null;
  loading: boolean;
  error: string | null;
  lastUpdated: Date | null;
  onRefresh: () => void;
  canSeeSystem: boolean;
  canReadMissions: boolean;
}

const OVERALL_LABEL = { ok: "Semua sistem normal", degraded: "Sebagian komponen perlu perhatian", down: "Komponen kritis mati" };

export function DashboardPage({
  health,
  summary,
  loading,
  error,
  lastUpdated,
  onRefresh,
  canSeeSystem,
  canReadMissions,
}: DashboardPageProps) {
  const c = health?.components;
  const brain = c?.brain?.details as { note_count?: number; path?: string } | undefined;
  const storage = c?.storage?.details as { disk_free_gb?: number } | undefined;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="text-sm" data-testid="overall-status">
          {summary && (
            <span data-testid="dashboard-scope" className="mr-2 rounded-full bg-indigo-500/15 px-2 py-0.5 text-xs text-indigo-200">
              {summary.scope.mission_name ? `Misi: ${summary.scope.mission_name}` : "Semua Misi"}
            </span>
          )}
          {error ? (
            <span className="text-rose-300">Backend tidak dapat dihubungi: {error}</span>
          ) : health ? (
            <span className="text-slate-300">{OVERALL_LABEL[health.status]}</span>
          ) : summary && !canSeeSystem ? (
            <span className="text-slate-400">Status sistem detail hanya untuk role dengan izin system:read.</span>
          ) : (
            <span className="text-slate-500">Memuat status…</span>
          )}
          {lastUpdated && (
            <span className="ml-2 text-xs text-slate-500">
              · diperbarui {lastUpdated.toLocaleTimeString("id-ID")}
            </span>
          )}
        </div>
        <button
          type="button"
          onClick={onRefresh}
          disabled={loading}
          className="rounded-lg border border-slate-700 px-3 py-1.5 text-sm text-slate-200 hover:bg-slate-800 disabled:opacity-50"
        >
          {loading ? "Memeriksa…" : "Periksa ulang"}
        </button>
      </div>

      {canSeeSystem && (
      <div>
        <h2 className="mb-3 text-xs font-semibold uppercase tracking-wider text-slate-500">Status Sistem</h2>
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          <StatusCard id="backend" title="Backend" component={c?.backend} extra={health ? `v${health.version}` : undefined} />
          <StatusCard id="database" title="Database (PostgreSQL + pgvector)" component={c?.database} />
          <StatusCard id="redis" title="Redis" component={c?.redis} />
          <StatusCard id="ai_provider" title="AI Provider" component={c?.ai_provider} />
          <StatusCard
            id="storage"
            title="Storage"
            component={c?.storage}
            extra={storage?.disk_free_gb != null ? `${storage.disk_free_gb} GB kosong` : undefined}
          />
          <StatusCard
            id="brain"
            title="Brain"
            component={c?.brain}
            extra={brain?.path ? `Vault: ${brain.path}` : undefined}
          />
        </div>
      </div>
      )}

      <div>
        <h2 className="mb-3 text-xs font-semibold uppercase tracking-wider text-slate-500">Operasional</h2>
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {summary?.metrics.map((metric) => <MetricCard key={metric.key} metric={metric} />)}
        </div>
      </div>

      {summary && (
        <div className="grid gap-3 lg:grid-cols-2">
          <section className="rounded-xl border border-slate-800 bg-slate-900/50 p-4" aria-label="Misi per status">
            <h3 className="mb-2 text-sm font-medium text-slate-300">Misi per Status</h3>
            <MissionStatusBars counts={summary.mission_status_counts} />
          </section>
          <section className="rounded-xl border border-slate-800 bg-slate-900/50 p-4" aria-label="KPI misi">
            <h3 className="text-sm font-medium text-slate-300">KPI {summary.scope.mission_name ? "Misi" : "Misi Aktif"}</h3>
            {summary.kpis.length === 0 ? (
              <p className="mt-2 text-sm text-slate-500">
                {summary.scope.mission_name
                  ? "Misi ini belum punya KPI."
                  : "Belum ada misi berjalan/dijeda dengan KPI."}
              </p>
            ) : (
              <div className="mt-1 divide-y divide-slate-800/70">
                {summary.kpis.map((kpi) => (
                  <KpiProgress key={`${kpi.mission_id}-${kpi.name}`} kpi={kpi} showMission={!summary.scope.mission_name} />
                ))}
              </div>
            )}
          </section>
        </div>
      )}

      {summary && (
        <section className="rounded-xl border border-slate-800 bg-slate-900/50 p-4" aria-label="Daftar misi">
          <div className="mb-2 flex items-center justify-between">
            <h3 className="text-sm font-medium text-slate-300">Misi</h3>
            {canReadMissions && (
              <Link to="/missions" className="text-xs text-indigo-300 hover:underline">
                Buka Mission Center →
              </Link>
            )}
          </div>
          {summary.missions.length === 0 ? (
            <p className="text-sm text-slate-500">Belum ada misi. Buat misi pertama di Mission Center.</p>
          ) : (
            <table className="w-full text-sm">
              <thead className="text-left text-xs text-slate-500">
                <tr>
                  <th className="py-1 font-normal">Nama</th>
                  <th className="py-1 font-normal">Status</th>
                  <th className="py-1 text-right font-normal">KPI terukur</th>
                  <th className="py-1 text-right font-normal">Menunggu keputusan</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {summary.missions.map((m) => (
                  <tr key={m.id} data-testid="dashboard-mission">
                    <td className="py-1.5 text-slate-200">{m.name}</td>
                    <td className="py-1.5">
                      <span className="inline-flex gap-1">
                        <StatusBadge status={m.status} />
                        {m.kill_switch && <KillSwitchBadge />}
                      </span>
                    </td>
                    <td className="py-1.5 text-right tabular-nums text-slate-400">
                      {m.kpi_measured}/{m.kpi_total}
                    </td>
                    <td className="py-1.5 text-right tabular-nums text-slate-300">{m.pending_requests}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>
      )}

      {summary && canReadMissions && <ActionQueue missionId={summary.scope.mission_id} refreshKey={lastUpdated?.getTime()} />}

      {summary && (
        <div className="grid gap-3 lg:grid-cols-2">
          <SafetyPanel safety={summary.safety} />
          <section className="rounded-xl border border-slate-800 bg-slate-900/50 p-4" aria-label="Konfigurasi">
            <h3 className="text-sm font-medium text-slate-300">Konfigurasi Operasional</h3>
            <dl className="mt-2 grid grid-cols-2 gap-y-2 text-sm">
              <dt className="text-slate-400">Target video harian</dt>
              <dd className="text-right text-slate-200">{summary.daily_video_target}</dd>
              <dt className="text-slate-400">Maks. worker paralel</dt>
              <dd className="text-right text-slate-200">{summary.max_concurrent_workers}</dd>
              <dt className="text-slate-400">Maks. render paralel</dt>
              <dd className="text-right text-slate-200">{summary.max_concurrent_render_jobs}</dd>
              <dt className="text-slate-400">Zona waktu</dt>
              <dd className="text-right text-slate-200">{summary.timezone}</dd>
            </dl>
          </section>
        </div>
      )}
    </div>
  );
}
