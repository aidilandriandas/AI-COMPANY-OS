import { useState } from "react";
import { Link, useInRouterContext } from "react-router-dom";
import { api, ApiError } from "../../services/api";
import type { RealtimeStatus } from "../../services/realtime";
import { useAuthStore } from "../../stores/authStore";
import type { OfficeEvent, RunAction, RunStatus, TaskRun, TaskRunDetail } from "../../types/api";
import { MockBadge, Pill } from "../company/labels";
import { Alert, Button, formatDateTime } from "../ui";

export const RUN_STATUS_LABELS: Record<RunStatus, string> = {
  queued: "Antre",
  running: "Berjalan",
  pausing: "Menjeda…",
  paused: "Dijeda",
  waiting_approval: "Menunggu approval",
  succeeded: "Selesai",
  failed: "Gagal",
  cancelled: "Dibatalkan",
};

const RUN_TONES: Record<RunStatus, string> = {
  queued: "border-sky-500/40 text-sky-300",
  running: "border-emerald-500/40 text-emerald-300",
  pausing: "border-amber-500/40 text-amber-300",
  paused: "border-amber-500/40 text-amber-300",
  waiting_approval: "border-amber-500/40 text-amber-300",
  succeeded: "border-slate-600 text-slate-300",
  failed: "border-rose-500/50 text-rose-300",
  cancelled: "border-slate-700 text-slate-500",
};

export function RunStatusBadge({ status }: { status: RunStatus }) {
  return (
    <span data-testid="run-status">
      <Pill tone={RUN_TONES[status]}>{RUN_STATUS_LABELS[status]}</Pill>
    </span>
  );
}

export function StepProgress({ index, total, label }: { index: number; total: number; label?: string }) {
  const pct = total > 0 ? Math.round((index / total) * 100) : 0;
  return (
    <div className="min-w-[90px]" title={label ?? `${index}/${total} langkah`}>
      <div
        className="h-1.5 overflow-hidden rounded bg-slate-800"
        role="progressbar"
        aria-label={label ?? "Progres langkah"}
        aria-valuemin={0}
        aria-valuemax={total}
        aria-valuenow={index}
      >
        <div className="h-full bg-emerald-500 transition-[width]" style={{ width: `${pct}%` }} />
      </div>
      <span className="text-[10px] text-slate-500">
        {index}/{total} langkah
      </span>
    </div>
  );
}

export function ProviderLabel({ provider, model, mock }: { provider: string; model: string; mock: boolean }) {
  return (
    <span className="inline-flex items-center gap-1 text-xs text-slate-400">
      {mock && <MockBadge />}
      <span className="font-mono">
        {provider}/{model}
      </span>
    </span>
  );
}

/** Aksi yang tersedia per status — tombol hanya muncul bila backend memang menerimanya. */
export const RUN_ACTIONS: Record<RunStatus, RunAction[]> = {
  queued: ["pause", "cancel"],
  running: ["pause"],
  pausing: ["resume"],
  paused: ["resume", "cancel"],
  waiting_approval: ["cancel"],
  succeeded: [],
  failed: ["retry", "cancel"],
  cancelled: [],
};

const ACTION_LABELS: Record<RunAction, string> = { pause: "Jeda", resume: "Lanjutkan", retry: "Retry", cancel: "Batalkan" };

export function RunControls({ run, onDone }: { run: TaskRun; onDone: (run: TaskRunDetail) => void }) {
  const canManage = useAuthStore((s) => s.can("missions:manage"));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  if (!canManage) return null;
  const actions = RUN_ACTIONS[run.status];
  if (actions.length === 0) return null;

  async function act(action: RunAction) {
    if (action === "cancel" && !window.confirm(`Batalkan run "${run.task_title}"? Checkpoint dihapus; tugas dapat dijalankan ulang dari awal.`)) return;
    setBusy(true);
    try {
      onDone(await api.runs.control(run.id, action));
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Aksi gagal.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-wrap items-center gap-1.5">
      {actions.map((action) => (
        <Button
          key={action}
          variant={action === "cancel" ? "danger" : action === "retry" || action === "resume" ? "primary" : "default"}
          disabled={busy}
          aria-label={`${ACTION_LABELS[action]} ${run.task_title}`}
          onClick={() => void act(action)}
        >
          {ACTION_LABELS[action]}
        </Button>
      ))}
      {error && <Alert>{error}</Alert>}
    </div>
  );
}

export function RealtimeBadge({ status, attempts, pollSeconds }: { status: RealtimeStatus; attempts: number; pollSeconds: number }) {
  const tone =
    status === "online"
      ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-300"
      : status === "connecting"
        ? "border-sky-500/40 bg-sky-500/10 text-sky-300"
        : "border-rose-500/50 bg-rose-500/10 text-rose-300";
  const text =
    status === "online"
      ? "Real-time: online"
      : status === "connecting"
        ? attempts > 0
          ? `Menghubungkan ulang… (percobaan ${attempts})`
          : "Menghubungkan…"
        : `Offline — reconnect otomatis; data dimuat ulang tiap ${pollSeconds} detik`;
  return (
    <span data-testid="realtime-status" data-status={status} className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs ${tone}`}>
      <span className={`h-2 w-2 rounded-full ${status === "online" ? "bg-emerald-400" : status === "connecting" ? "bg-sky-400" : "bg-rose-400"}`} />
      {text}
    </span>
  );
}

const LEVEL_TONE = { info: "border-slate-800", warn: "border-amber-500/40", error: "border-rose-500/50" } as const;

export function ActivityFeed({ events, emptyText = "Belum ada aktivitas." }: { events: OfficeEvent[]; emptyText?: string }) {
  const inRouter = useInRouterContext();
  if (events.length === 0) return <p className="text-sm text-slate-500">{emptyText}</p>;
  return (
    <ol className="space-y-1.5" data-testid="activity-feed" aria-live="polite">
      {events.map((e) => (
        <li key={e.id} className={`rounded-lg border bg-slate-900/50 px-2.5 py-1.5 text-xs ${LEVEL_TONE[e.level]}`} data-testid="activity-item">
          <div className="flex items-center justify-between gap-2 text-[10px] text-slate-500">
            <span className="font-mono">{e.type}</span>
            <time dateTime={e.created_at}>{formatDateTime(e.created_at)}</time>
          </div>
          <p className={e.level === "error" ? "text-rose-200" : e.level === "warn" ? "text-amber-100" : "text-slate-200"}>{e.message}</p>
          {inRouter && e.run_id && (
            <Link to={`/production?run=${e.run_id}`} className="text-[11px] text-indigo-300 hover:underline">
              Lihat detail run →
            </Link>
          )}
        </li>
      ))}
    </ol>
  );
}
