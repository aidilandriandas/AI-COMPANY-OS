import { useKillSwitchStore } from "../../stores/killSwitchStore";
import { formatDateTime } from "../ui";

export function KillSwitchBanner() {
  const state = useKillSwitchStore((s) => s.state);
  if (!state?.active) return null;
  return (
    <div
      role="alert"
      data-testid="kill-switch-banner"
      className="border-b border-rose-500/40 bg-rose-500/15 px-6 py-2 text-sm text-rose-100"
    >
      <strong className="font-semibold">KILL SWITCH AKTIF</strong> — semua tindakan {state.stopped_levels.join(", ")}{" "}
      (belanja API, publikasi, komunikasi eksternal, tindakan kritis) dihentikan.
      {state.reason && <span className="text-rose-200"> Alasan: {state.reason}.</span>}
      {state.env_forced ? (
        <span className="text-rose-200"> Dikunci oleh KILL_SWITCH=true di .env.</span>
      ) : (
        state.changed_at && (
          <span className="text-rose-300/80">
            {" "}
            ({state.changed_by ?? "?"}, {formatDateTime(state.changed_at)})
          </span>
        )
      )}
    </div>
  );
}
