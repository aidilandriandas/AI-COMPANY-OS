import { useCallback, useEffect, useState, type FormEvent } from "react";
import { api, ApiError } from "../../services/api";
import { useAuthStore } from "../../stores/authStore";
import type { Employee, Mission, RiskLevel, Task } from "../../types/api";
import { Alert, Button, Card } from "../ui";
import { Avatar } from "./Avatar";
import { EmployeeDetailPanel } from "./EmployeeDetailPanel";
import { EmployeeStatusBadge, RISK_LEVELS, RiskBadge, TASK_STATUS_LABELS } from "./labels";

const inputClass = "rounded-lg border border-slate-700 bg-slate-950 px-2 py-1 text-sm text-slate-100 outline-none focus:border-indigo-400";
const OPEN = new Set(["todo", "assigned", "in_progress", "waiting"]);

/** Tim misi + tugas. Penugasan oleh Manager; eksekusi oleh runtime agent (Jalankan → Production Monitor). */
export function TaskBoard({ mission, refreshKey = 0 }: { mission: Mission; refreshKey?: number }) {
  const canManage = useAuthStore((s) => s.can("missions:manage"));
  const [tasks, setTasks] = useState<Task[] | null>(null);
  const [team, setTeam] = useState<Employee[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [form, setForm] = useState({ title: "", description: "", risk_level: "R1" as RiskLevel, priority: 3, assignee_id: "" });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const closed = mission.status === "completed" || mission.status === "archived";

  const load = useCallback(async () => {
    try {
      const [list, staff] = await Promise.all([api.tasks.list(mission.id), api.employees.list({ mission_id: mission.id, include_executive: false })]);
      setTasks(list);
      setTeam(staff);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Gagal memuat tugas.");
      setTasks([]);
    }
  }, [mission.id]);

  useEffect(() => {
    void load();
  }, [load, refreshKey]);

  const active = team.filter((e) => e.status !== "disabled");

  async function act(fn: () => Promise<unknown>) {
    setBusy(true);
    try {
      await fn();
      setError(null);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Permintaan gagal.");
    } finally {
      setBusy(false);
    }
  }

  function create(event: FormEvent) {
    event.preventDefault();
    void act(async () => {
      await api.tasks.create(mission.id, { ...form, assignee_id: form.assignee_id || null });
      setForm({ title: "", description: "", risk_level: "R1", priority: 3, assignee_id: "" });
    });
  }

  return (
    <>
      <Card title={`Tim misi (${team.length})`}>
        {team.length === 0 ? (
          <p className="text-sm text-slate-500">Belum ada AI Employee. Approve Mission Plan atau rekrut dari Employee Center.</p>
        ) : (
          <ul className="grid gap-2 sm:grid-cols-2 xl:grid-cols-3" data-testid="mission-team">
            {team.map((e) => (
              <li key={e.id}>
                <button type="button" onClick={() => setSelected(e.id)} className="flex w-full items-center gap-2 rounded-lg border border-slate-800 p-2 text-left hover:bg-slate-800/50">
                  <Avatar code={e.code} status={e.status} />
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-sm text-slate-200">
                      {e.name} <span className="text-slate-500">· {e.title}</span>
                    </span>
                    <span className="text-xs text-slate-500">
                      {e.department_name} · {e.open_tasks} tugas
                    </span>
                  </span>
                  <EmployeeStatusBadge status={e.status} />
                </button>
              </li>
            ))}
          </ul>
        )}
      </Card>

      <Card title="Tugas">
        <p className="mb-2 text-xs text-slate-500">Tugas berstatus “Ditugaskan” dikerjakan runtime agent saat misi dijalankan; hasilnya ada di Production Monitor. Risiko tugas tidak boleh melebihi batas risiko employee.</p>
        {error && (
          <div className="mb-2">
            <Alert>{error}</Alert>
          </div>
        )}
        {tasks === null ? (
          <p className="text-sm text-slate-500">Memuat…</p>
        ) : tasks.length === 0 ? (
          <p className="text-sm text-slate-500">Belum ada tugas.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm" data-testid="task-table">
              <thead className="text-xs text-slate-500">
                <tr>
                  <th className="py-1 pr-2 font-normal">Tugas</th>
                  <th className="py-1 pr-2 font-normal">Risiko</th>
                  <th className="py-1 pr-2 font-normal">P</th>
                  <th className="py-1 pr-2 font-normal">Ditugaskan ke</th>
                  <th className="py-1 pr-2 font-normal">Status</th>
                  <th />
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {tasks.map((t) => (
                  <tr key={t.id} data-testid="task-row">
                    <td className="py-1.5 pr-2 text-slate-200">
                      {t.title}
                      <span className="block text-xs text-slate-500">
                        {t.stage && `${t.stage} · `}dibuat {t.created_by_label}
                      </span>
                    </td>
                    <td className="py-1.5 pr-2">
                      <RiskBadge level={t.risk_level} />
                    </td>
                    <td className="py-1.5 pr-2 text-slate-400">{t.priority}</td>
                    <td className="py-1.5 pr-2">
                      {canManage && !closed && (t.status === "todo" || t.status === "assigned") ? (
                        <select
                          aria-label={`Penugasan ${t.title}`}
                          className={inputClass}
                          value={t.assignee_id ?? ""}
                          disabled={busy}
                          onChange={(e) => void act(() => api.tasks.assign(t.id, e.target.value || null))}
                        >
                          <option value="">(belum ditugaskan)</option>
                          {active.map((e) => (
                            <option key={e.id} value={e.id}>
                              {e.name} · {e.title} ({e.max_risk_level})
                            </option>
                          ))}
                        </select>
                      ) : (
                        <span className="text-slate-300">{t.assignee_name ?? "—"}</span>
                      )}
                    </td>
                    <td className="py-1.5 pr-2 text-xs text-slate-300">{TASK_STATUS_LABELS[t.status]}</td>
                    <td className="space-x-1 py-1.5 text-right">
                      {canManage && t.status === "assigned" && mission.status === "running" && (
                        <Button variant="primary" disabled={busy} aria-label={`Jalankan tugas ${t.title}`} onClick={() => void act(() => api.runs.startTask(t.id))}>
                          ▶ Jalankan
                        </Button>
                      )}
                      {canManage && OPEN.has(t.status) && (
                        <Button
                          variant="danger"
                          disabled={busy}
                          onClick={() => {
                            if (window.confirm(`Batalkan tugas “${t.title}”?`)) void act(() => api.tasks.cancel(t.id));
                          }}
                        >
                          Batalkan
                        </Button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {canManage && !closed && (
          <form onSubmit={create} className="mt-3 grid gap-2 border-t border-slate-800 pt-3 sm:grid-cols-[1fr_80px_70px_1fr_auto]" data-testid="task-form">
            <input required maxLength={200} aria-label="Judul tugas baru" placeholder="Tugas baru…" className={inputClass} value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} />
            <select aria-label="Risiko tugas" className={inputClass} value={form.risk_level} onChange={(e) => setForm({ ...form, risk_level: e.target.value as RiskLevel })}>
              {RISK_LEVELS.map((r) => (
                <option key={r}>{r}</option>
              ))}
            </select>
            <input aria-label="Prioritas tugas" type="number" min={1} max={5} className={inputClass} value={form.priority} onChange={(e) => setForm({ ...form, priority: Number(e.target.value) })} />
            <select aria-label="Tugaskan ke" className={inputClass} value={form.assignee_id} onChange={(e) => setForm({ ...form, assignee_id: e.target.value })}>
              <option value="">(belum ditugaskan)</option>
              {active.map((e) => (
                <option key={e.id} value={e.id}>
                  {e.name} · {e.title} ({e.max_risk_level})
                </option>
              ))}
            </select>
            <Button type="submit" variant="primary" disabled={busy || !form.title.trim()}>
              Tambah
            </Button>
          </form>
        )}
      </Card>
      {selected && <EmployeeDetailPanel employeeId={selected} onClose={() => setSelected(null)} onChanged={() => void load()} />}
    </>
  );
}
