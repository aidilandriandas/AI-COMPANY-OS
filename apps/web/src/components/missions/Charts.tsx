import type { KpiDigest, MissionStatus } from "../../types/api";
import { STATUS_LABELS } from "../../stores/missionStore";

const STATUS_ORDER: MissionStatus[] = ["draft", "planning", "waiting_approval", "running", "paused", "completed", "archived"];

/** Jumlah misi per status: satu seri, satu warna, nilai ditulis sebagai teks (tidak bergantung warna). */
export function MissionStatusBars({ counts }: { counts: Record<MissionStatus, number> }) {
  const max = Math.max(1, ...STATUS_ORDER.map((s) => counts[s] ?? 0));
  return (
    <table className="w-full text-sm" aria-label="Jumlah misi per status">
      <tbody>
        {STATUS_ORDER.map((status) => {
          const value = counts[status] ?? 0;
          return (
            <tr key={status} data-testid={`status-count-${status}`} title={`${STATUS_LABELS[status]}: ${value} misi`}>
              <th scope="row" className="w-40 py-1 pr-3 text-left font-normal text-slate-400">
                {STATUS_LABELS[status]}
              </th>
              <td className="py-1">
                <div className="h-2 w-full rounded-full bg-slate-800/60">
                  {value > 0 && (
                    <div className="h-2 rounded-full bg-indigo-400" style={{ width: `${(value / max) * 100}%` }} />
                  )}
                </div>
              </td>
              <td className="w-10 py-1 pl-3 text-right tabular-nums text-slate-200">{value}</td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

const PERIOD_LABELS: Record<string, string> = { daily: "per hari", weekly: "per minggu", monthly: "per bulan", total: "total" };

export function formatNumber(value: number): string {
  return value.toLocaleString("id-ID", { maximumFractionDigits: 2 });
}

/** Progres KPI. Nilai belum diukur ditampilkan apa adanya — tanpa bar palsu. */
export function KpiProgress({ kpi, showMission = false }: { kpi: Omit<KpiDigest, "mission_id" | "mission_name"> & { mission_name?: string }; showMission?: boolean }) {
  const measured = kpi.current_value !== null;
  const pct = measured && kpi.target_value > 0 ? Math.min(100, ((kpi.current_value ?? 0) / kpi.target_value) * 100) : 0;
  return (
    <div data-testid="kpi" className="py-1.5 text-sm">
      <div className="flex items-baseline justify-between gap-3">
        <span className="text-slate-300">
          {kpi.name}
          {showMission && kpi.mission_name && <span className="text-xs text-slate-500"> · {kpi.mission_name}</span>}
        </span>
        <span className="tabular-nums text-slate-400">
          {measured ? formatNumber(kpi.current_value ?? 0) : "—"} / {formatNumber(kpi.target_value)} {kpi.unit}{" "}
          <span className="text-xs text-slate-500">{PERIOD_LABELS[kpi.period] ?? kpi.period}</span>
        </span>
      </div>
      {measured ? (
        <div className="mt-1 h-1.5 w-full rounded-full bg-slate-800/60" title={`${Math.round(pct)}% dari target`}>
          <div className="h-1.5 rounded-full bg-indigo-400" style={{ width: `${pct}%` }} />
        </div>
      ) : (
        <p className="mt-0.5 text-xs text-slate-500">Belum diukur — pengukuran otomatis oleh Analytics (Phase 10).</p>
      )}
    </div>
  );
}
