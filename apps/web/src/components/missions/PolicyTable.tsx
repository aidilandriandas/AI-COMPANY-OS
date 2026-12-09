import { useCallback, useEffect, useState } from "react";
import { api, ApiError } from "../../services/api";
import { useAuthStore } from "../../stores/authStore";
import { useKillSwitchStore } from "../../stores/killSwitchStore";
import type { LevelPolicy, PolicyMode, PolicyView } from "../../types/api";
import { Alert } from "../ui";

export const MODE_LABELS: Record<PolicyMode, string> = {
  auto: "Otomatis",
  approval: "Butuh approval Manager",
  blocked: "Dilarang",
};

const MODE_TONES: Record<PolicyMode, string> = {
  auto: "text-emerald-300",
  approval: "text-amber-300",
  blocked: "text-rose-300",
};

const SOURCE_LABELS = { default: "bawaan", global: "global", mission: "khusus misi" };

/**
 * Matriks Policy Engine R0–R5. `missionId` null = kebijakan global; selain itu override per misi.
 * Pilihan yang melanggar aturan terkunci (R3/R5 otomatis) tidak ditawarkan, dan tetap ditolak backend.
 */
export function PolicyTable({ missionId, readOnly = false }: { missionId: string | null; readOnly?: boolean }) {
  const canManage = useAuthStore((s) => s.can("settings:manage")) && !readOnly;
  const [view, setView] = useState<PolicyView | null>(null);
  const liveKillSwitch = useKillSwitchStore((s) => s.state);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setView(await api.policy.get(missionId));
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Gagal memuat policy.");
    }
  }, [missionId]);

  useEffect(() => {
    void load();
  }, [load]);

  async function change(level: LevelPolicy, value: string) {
    setSaving(level.code);
    try {
      setView(await api.policy.update(level.code, value === "" ? null : (value as PolicyMode), missionId));
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Gagal menyimpan policy.");
      await load();
    } finally {
      setSaving(null);
    }
  }

  const ownMode = (level: LevelPolicy) => (missionId ? level.mission_mode : level.global_mode);
  const inheritedLabel = (level: LevelPolicy) => {
    const inherited = missionId ? (level.global_mode ?? level.default_mode) : level.default_mode;
    return `Ikuti ${missionId ? "global" : "bawaan"} (${MODE_LABELS[inherited]})`;
  };

  return (
    <div>
      {error && (
        <div className="mb-2">
          <Alert>{error}</Alert>
        </div>
      )}
      <table className="w-full text-sm" aria-label={missionId ? "Policy misi" : "Policy global"}>
        <thead className="text-left text-xs text-slate-500">
          <tr>
            <th className="py-1 font-normal">Level</th>
            <th className="py-1 font-normal">Mode efektif</th>
            <th className="py-1 font-normal">{missionId ? "Override misi" : "Pengaturan global"}</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-800/70">
          {view?.levels.map((level) => (
            <tr key={level.code} data-testid={`policy-${level.code}`}>
              <td className="py-2 pr-3 align-top">
                <div className="font-medium text-slate-200">
                  {level.code} — {level.name}
                  {level.locked && (
                    <span className="ml-2 rounded bg-slate-800 px-1.5 py-0.5 text-[10px] text-slate-400" title={level.locked_reason}>
                      terkunci
                    </span>
                  )}
                </div>
                <div className="text-xs text-slate-500">{level.examples}</div>
                {level.locked && <div className="text-xs text-amber-300/80">{level.locked_reason}</div>}
              </td>
              <td className="py-2 pr-3 align-top">
                <span data-testid={`policy-${level.code}-effective`} className={MODE_TONES[level.effective_mode]}>
                  {MODE_LABELS[level.effective_mode]}
                </span>
                <div className="text-xs text-slate-500">sumber: {SOURCE_LABELS[level.source]}</div>
                {level.stopped_by_kill_switch && ((liveKillSwitch ?? view.kill_switch).active || view.mission_kill_switch) && (
                  <div className="text-xs text-rose-300">Dihentikan Kill Switch</div>
                )}
              </td>
              <td className="py-2 align-top">
                {canManage ? (
                  <select
                    aria-label={`Mode ${level.code}`}
                    data-testid={`policy-${level.code}-select`}
                    value={ownMode(level) ?? ""}
                    disabled={saving !== null}
                    onChange={(e) => void change(level, e.target.value)}
                    className="rounded-lg border border-slate-700 bg-slate-950 px-2 py-1 text-sm text-slate-200"
                  >
                    <option value="">{inheritedLabel(level)}</option>
                    {(Object.keys(MODE_LABELS) as PolicyMode[])
                      .filter((mode) => !(level.locked && mode === "auto"))
                      .map((mode) => (
                        <option key={mode} value={mode}>
                          {MODE_LABELS[mode]}
                        </option>
                      ))}
                  </select>
                ) : (
                  <span className="text-slate-400">
                    {ownMode(level) ? MODE_LABELS[ownMode(level) as PolicyMode] : inheritedLabel(level)}
                  </span>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
