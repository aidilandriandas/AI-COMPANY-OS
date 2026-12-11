import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { ActivityFeed, ProviderLabel, RealtimeBadge, RUN_STATUS_LABELS, RunControls, RunStatusBadge, StepProgress } from "../components/orchestration/RunParts";
import { Alert, Button, Card, formatDateTime } from "../components/ui";
import { useAutoRefresh } from "../hooks/useAutoRefresh";
import { api, ApiError } from "../services/api";
import { useRealtime } from "../services/realtime";
import { useAuthStore } from "../stores/authStore";
import { useMissionStore } from "../stores/missionStore";
import type { OfficeEvent, QueueStatus, RunStatus, TaskRun, TaskRunDetail } from "../types/api";

type Filter = "active" | "all" | RunStatus;
const TABS: Filter[] = ["active", "succeeded", "failed", "all"];
const FILTER_LABELS: Record<string, string> = { active: "Aktif", all: "Semua", ...RUN_STATUS_LABELS };
const isFilter = (v: string | null): v is Filter => v !== null && v in FILTER_LABELS;

function QueueCard({
  status,
  onRecovered,
  onFilter,
}: {
  status: QueueStatus | null;
  onRecovered: () => void;
  onFilter: (status: RunStatus) => void;
}) {
  const canManage = useAuthStore((s) => s.can("missions:manage"));
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  if (!status) return <Card title="Antrean & Worker">Memuat…</Card>;
  const noWorker = status.backend === "celery" && status.workers_online === 0;

  async function recover() {
    setBusy(true);
    try {
      const { recovered } = await api.orchestration.recover();
      setNotice(`${recovered} run dipulihkan dari checkpoint.`);
      onRecovered();
    } catch (err) {
      setNotice(err instanceof ApiError ? err.message : "Gagal memulihkan run.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card title="Antrean & Worker">
      <div className="space-y-2 text-sm" data-testid="queue-status">
        <div className="flex flex-wrap items-center gap-2">
          <span
            className={`rounded-full border px-2.5 py-0.5 text-xs ${noWorker ? "border-rose-500/50 text-rose-300" : "border-emerald-500/40 text-emerald-300"}`}
            data-testid="worker-status"
          >
            {status.backend === "celery" ? `Celery · ${status.workers_online} worker aktif` : "Thread pool di proses API"}
          </span>
          <span className="text-xs text-slate-400">concurrency {status.concurrency}</span>
          {status.broker_queue_length !== null && <span className="text-xs text-slate-400">pesan di broker: {status.broker_queue_length}</span>}
        </div>
        <p className={`text-xs ${noWorker ? "text-rose-300" : "text-slate-400"}`}>{status.detail}</p>
        {noWorker && (
          <pre className="overflow-x-auto rounded bg-slate-950 p-2 text-[11px] text-slate-300">uv run celery -A workers.celery_app worker --loglevel=INFO   # Windows: tambah --pool=solo</pre>
        )}
        <div className="flex flex-wrap gap-1.5">
          {(Object.keys(RUN_STATUS_LABELS) as RunStatus[]).map((s) => (
            <button
              key={s}
              type="button"
              onClick={() => onFilter(s)}
              title={`Tampilkan run berstatus ${RUN_STATUS_LABELS[s]}`}
              className="rounded border border-slate-800 px-2 py-0.5 text-xs text-slate-300 hover:border-indigo-400 hover:text-indigo-200"
            >
              {RUN_STATUS_LABELS[s]}: <b data-testid={`count-${s}`}>{status.counts[s] ?? 0}</b>
            </button>
          ))}
        </div>
        {status.kill_switch_active && <Alert>Kill Switch global aktif: tugas berisiko R2–R5 berhenti sebelum langkah berikutnya.</Alert>}
        {status.stale_runs > 0 && (
          <div className="flex flex-wrap items-center gap-2">
            <Alert tone="info">{status.stale_runs} run berstatus berjalan tanpa heartbeat (worker mungkin berhenti).</Alert>
            {canManage && (
              <Button disabled={busy} onClick={() => void recover()}>
                Pulihkan run macet
              </Button>
            )}
          </div>
        )}
        {notice && <Alert tone="success">{notice}</Alert>}
      </div>
    </Card>
  );
}

function RunDetailDrawer({ runId, onClose, onChanged }: { runId: string; onClose: () => void; onChanged: () => void }) {
  const [run, setRun] = useState<TaskRunDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(() => {
    api.runs
      .get(runId)
      .then((r) => {
        setRun(r);
        setError(null);
      })
      .catch((err) => setError(err instanceof ApiError ? err.message : "Gagal memuat run."));
  }, [runId]);
  useAutoRefresh(load, 5000);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <aside role="dialog" aria-label="Detail run" data-testid="run-detail" className="fixed inset-y-0 right-0 z-40 w-full max-w-lg overflow-y-auto border-l border-slate-800 bg-slate-950/95 p-4 shadow-2xl backdrop-blur">
      <div className="mb-3 flex items-center justify-between">
        <h2 className="text-sm font-medium text-slate-400">Detail run</h2>
        <Button onClick={onClose} aria-label="Tutup detail run">
          ✕
        </Button>
      </div>
      {error && <Alert>{error}</Alert>}
      {run && (
        <div className="space-y-3 text-sm">
          <div>
            <p className="text-lg font-semibold text-slate-100">{run.task_title}</p>
            <p className="text-slate-400">
              {run.employee_name} ({run.employee_title}) · {run.mission_name} · tahap {run.task_stage || "—"} · {run.risk_level}
            </p>
            <div className="mt-1 flex flex-wrap items-center gap-2">
              <RunStatusBadge status={run.status} />
              <ProviderLabel provider={run.provider} model={run.model} mock={run.provider_mock} />
              <span className="text-xs text-slate-400">
                percobaan {run.attempt}/{run.max_attempts}
              </span>
            </div>
          </div>
          {run.last_error && <Alert tone={run.status === "failed" ? "error" : "info"}>{run.last_error}</Alert>}
          {run.status === "waiting_approval" && run.action_request_id && (
            <Alert tone="info">
              Menunggu keputusan Manager di antrean approval (Mission Center → Menunggu Keputusan). Run masuk antrean otomatis setelah di-approve.
            </Alert>
          )}
          <RunControls
            run={run}
            onDone={(r) => {
              setRun(r);
              onChanged();
            }}
          />
          <ol className="space-y-2" data-testid="run-steps">
            {run.steps.map((s, i) => (
              <li key={s.key} className={`rounded-lg border p-2 ${s.current ? "border-emerald-500/50" : s.done ? "border-slate-700" : "border-slate-800 opacity-70"}`}>
                <div className="flex items-center justify-between gap-2 text-xs">
                  <span className="font-medium text-slate-200">
                    {i + 1}. {s.name} {s.done ? "✓" : s.current ? "…" : ""}
                  </span>
                  {s.provider && <span className="font-mono text-slate-500">{s.provider}/{s.model} · percobaan {s.attempt}</span>}
                </div>
                {s.summary && <p className="mt-1 whitespace-pre-wrap text-xs text-slate-300">{s.summary}</p>}
              </li>
            ))}
          </ol>
          {run.handoff_note && (
            <section>
              <p className="mb-1 text-slate-500">Handoff note</p>
              <div className="whitespace-pre-wrap rounded-lg border border-slate-800 bg-slate-900/60 p-2 text-xs text-slate-300">{run.handoff_note}</div>
            </section>
          )}
          <dl className="grid grid-cols-[110px_1fr] gap-y-1 text-xs text-slate-400">
            <dt>Diminta</dt>
            <dd>{run.requested_by_label}</dd>
            <dt>Antre</dt>
            <dd>{formatDateTime(run.queued_at)}</dd>
            <dt>Mulai</dt>
            <dd>{formatDateTime(run.started_at)}</dd>
            <dt>Heartbeat</dt>
            <dd>{formatDateTime(run.heartbeat_at)}</dd>
            <dt>Selesai</dt>
            <dd>{formatDateTime(run.finished_at)}</dd>
          </dl>
        </div>
      )}
    </aside>
  );
}

export function ProductionPage() {
  const canManage = useAuthStore((s) => s.can("missions:manage"));
  const { missions, selectedId } = useMissionStore();
  const selected = missions.find((m) => m.id === selectedId) ?? null;
  const [params, setParams] = useSearchParams();
  const [filter, setFilter] = useState<Filter>(() => (isFilter(params.get("status")) ? (params.get("status") as Filter) : "active"));
  const [runs, setRuns] = useState<TaskRun[]>([]);
  const [status, setStatus] = useState<QueueStatus | null>(null);
  const [events, setEvents] = useState<OfficeEvent[]>([]);
  const [detail, setDetail] = useState<string | null>(() => params.get("run"));

  // Tautan dari Activity Feed / AI Office: /production?run=<id> membuka detail run itu
  useEffect(() => {
    const run = params.get("run");
    if (run) setDetail(run);
  }, [params]);

  function showStatus(next: RunStatus) {
    setFilter(next);
    setParams({ status: next });
    document.getElementById("task-runs")?.scrollIntoView?.({ behavior: "smooth", block: "start" });
  }
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);

  const loadSeq = useRef(0);
  const load = useCallback(() => {
    const seq = ++loadSeq.current;
    Promise.all([
      api.runs.list({ mission_id: selectedId, status: filter === "all" ? undefined : filter, limit: 200 }),
      api.orchestration.status(),
    ])
      .then(([list, st]) => {
        if (seq !== loadSeq.current) return; // jawaban usang (filter/misi sudah berganti)
        setRuns(list);
        setStatus(st);
        setError(null);
      })
      .catch((err) => setError(err instanceof ApiError ? err.message : "Gagal memuat Production Monitor."));
  }, [selectedId, filter]);

  useEffect(() => {
    api
      .events({ mission_id: selectedId, limit: 20 })
      .then(setEvents)
      .catch(() => undefined);
  }, [selectedId]);
  useEffect(() => () => clearTimeout(timer.current), []);

  const realtime = useRealtime({
    path: "/api/v1/realtime/ws",
    onEvent: (event) => {
      if (selectedId && event.mission_id && event.mission_id !== selectedId) return;
      setEvents((list) => [event, ...list.filter((e) => e.id !== event.id)].slice(0, 30));
      clearTimeout(timer.current);
      timer.current = setTimeout(load, 400);
    },
    onReconnect: load,
  });
  useAutoRefresh(load, realtime.status === "online" ? 60_000 : 10_000);

  async function runMission() {
    if (!selected) return;
    setBusy(true);
    try {
      const result = await api.runs.startMission(selected.id);
      setNotice(result.message);
      setError(null);
      load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Gagal menjalankan misi.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <RealtimeBadge status={realtime.status} attempts={realtime.attempts} pollSeconds={10} />
          <span className="text-xs text-slate-500">{selected ? `Misi: ${selected.name}` : "Semua misi"}</span>
        </div>
        {canManage && (
          <div className="flex items-center gap-2">
            {selected ? (
              <Button variant="primary" disabled={busy || selected.status !== "running"} onClick={() => void runMission()} title={selected.status !== "running" ? "Misi harus berstatus running" : undefined}>
                ▶ Jalankan misi
              </Button>
            ) : (
              <span className="text-xs text-slate-500">Pilih misi (di atas) untuk menjalankan tugas-tugasnya.</span>
            )}
          </div>
        )}
      </div>
      {error && <Alert>{error}</Alert>}
      {notice && <Alert tone="success">{notice}</Alert>}

      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_340px]">
        <div className="min-w-0 space-y-4">
          <QueueCard status={status} onRecovered={load} onFilter={showStatus} />
          <div id="task-runs" />
          <Card
            title="Task runs"
            actions={
              <div className="flex gap-1" role="tablist" aria-label="Filter run">
                {(TABS.includes(filter) ? TABS : [...TABS, filter]).map((f) => (
                  <button
                    key={f}
                    type="button"
                    role="tab"
                    aria-selected={filter === f}
                    onClick={() => setFilter(f)}
                    className={`rounded-lg px-2.5 py-1 text-xs ${filter === f ? "bg-indigo-500/20 text-indigo-200" : "text-slate-400 hover:bg-slate-800"}`}
                  >
                    {FILTER_LABELS[f]}
                  </button>
                ))}
              </div>
            }
          >
            {runs.length === 0 ? (
              <p className="text-sm text-slate-500">
                {filter === "active" ? "Tidak ada run aktif." : "Belum ada run."} Jalankan misi yang berstatus running, atau tugas dari{" "}
                <Link to="/missions" className="text-indigo-300 hover:underline">
                  Mission Center
                </Link>
                .
              </p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-sm" data-testid="runs-table">
                  <thead className="text-xs text-slate-500">
                    <tr>
                      <th className="py-1 pr-2 font-normal">Tugas</th>
                      <th className="py-1 pr-2 font-normal">AI Employee</th>
                      <th className="py-1 pr-2 font-normal">Status</th>
                      <th className="py-1 pr-2 font-normal">Progres</th>
                      <th className="py-1 pr-2 font-normal">Provider</th>
                      <th className="py-1 font-normal">Aksi</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/70">
                    {runs.map((r) => (
                      <tr key={r.id} data-testid="run-row">
                        <td className="py-1.5 pr-2">
                          <button type="button" className="text-left text-slate-200 hover:underline" onClick={() => setDetail(r.id)}>
                            {r.task_title}
                          </button>
                          <span className="block text-xs text-slate-500">
                            {r.mission_name} · {r.task_stage || "—"} · {r.risk_level}
                          </span>
                        </td>
                        <td className="py-1.5 pr-2 text-slate-300">{r.employee_name ?? "—"}</td>
                        <td className="py-1.5 pr-2">
                          <RunStatusBadge status={r.status} />
                          {r.last_error && r.status !== "succeeded" && <span className="block max-w-[220px] truncate text-[11px] text-amber-300" title={r.last_error}>{r.last_error}</span>}
                        </td>
                        <td className="py-1.5 pr-2">
                          <StepProgress index={r.step_index} total={r.step_total} label={`Progres ${r.task_title}`} />
                        </td>
                        <td className="py-1.5 pr-2">
                          <ProviderLabel provider={r.provider} model={r.model} mock={r.provider_mock} />
                        </td>
                        <td className="py-1.5">
                          <RunControls run={r} onDone={load} />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        </div>
        <Card title="Kejadian terbaru">
          <div className="max-h-[70vh] overflow-y-auto pr-1">
            <ActivityFeed events={events} />
          </div>
        </Card>
      </div>
      {detail && (
        <RunDetailDrawer
          runId={detail}
          onClose={() => {
            setDetail(null);
            if (params.has("run")) setParams({});
          }}
          onChanged={load}
        />
      )}
    </div>
  );
}
