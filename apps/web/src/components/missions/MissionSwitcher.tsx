import { useMissionStore } from "../../stores/missionStore";
import { STATUS_LABELS } from "../../stores/missionStore";

/** Pilih "Semua Misi" atau satu misi; dipakai Executive Dashboard & Mission Center. */
export function MissionSwitcher() {
  const { missions, selectedId, select, loaded } = useMissionStore();
  return (
    <label className="flex items-center gap-2 text-xs text-slate-400">
      <span className="hidden sm:inline">Misi</span>
      <select
        data-testid="mission-switcher"
        aria-label="Mission Switcher"
        value={selectedId ?? ""}
        onChange={(e) => select(e.target.value || null)}
        disabled={!loaded}
        className="max-w-56 rounded-full border border-slate-700 bg-slate-900 px-3 py-1 text-slate-200 outline-none focus:border-indigo-400"
      >
        <option value="">Semua Misi</option>
        {missions.map((m) => (
          <option key={m.id} value={m.id}>
            {m.name} · {STATUS_LABELS[m.status]}
          </option>
        ))}
      </select>
    </label>
  );
}
