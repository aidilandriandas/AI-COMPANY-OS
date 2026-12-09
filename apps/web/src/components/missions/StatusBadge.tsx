import { STATUS_LABELS, STATUS_TONES } from "../../stores/missionStore";

export function StatusBadge({ status }: { status: string }) {
  return (
    <span
      data-testid="mission-status"
      className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-medium ${STATUS_TONES[status] ?? "border-slate-700 text-slate-300"}`}
    >
      {STATUS_LABELS[status] ?? status}
    </span>
  );
}

export function KillSwitchBadge() {
  return (
    <span className="inline-flex items-center gap-1 rounded-full border border-rose-500/50 bg-rose-500/10 px-2 py-0.5 text-[11px] font-medium text-rose-300">
      <span aria-hidden>■</span> Kill Switch
    </span>
  );
}
