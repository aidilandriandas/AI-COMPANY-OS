import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api, ApiError } from "../../services/api";
import { useAuthStore } from "../../stores/authStore";
import type { Employee, OfficeEvent, Task, TaskRun } from "../../types/api";
import { ActivityFeed, ProviderLabel, RunControls, RunStatusBadge, StepProgress } from "../orchestration/RunParts";
import { Alert, Button } from "../ui";
import { TalkToEmployee } from "./TalkToEmployee";
import { Avatar } from "./Avatar";
import { EXECUTIVE_LABELS, EmployeeStatusBadge, MockBadge, Pill, RiskBadge, TASK_STATUS_LABELS } from "./labels";
import { ProfileForm } from "./ProfileForm";

interface Props {
  employeeId: string;
  onClose: () => void;
  /** Dipanggil setelah employee berubah (agar daftar/kantor ikut diperbarui). */
  onChanged?: (employee: Employee) => void;
  /** Event real-time terbaru (AI Office): panel dimuat ulang bila ada event untuk employee ini. */
  liveEvents?: OfficeEvent[];
}

const ACTIVE_RUN = ["running", "pausing", "waiting_approval", "paused", "queued"];

/** Panel detail AI Employee: profil, status nyata dari backend, tugas, memori Brain. */
export function EmployeeDetailPanel({ employeeId, onClose, onChanged, liveEvents }: Props) {
  const canManage = useAuthStore((s) => s.can("missions:manage"));
  const canBrain = useAuthStore((s) => s.can("brain:read"));
  const [employee, setEmployee] = useState<Employee | null>(null);
  const [tasks, setTasks] = useState<Task[]>([]);
  const [runs, setRuns] = useState<TaskRun[]>([]);
  const [activity, setActivity] = useState<OfficeEvent[]>([]);
  const [editing, setEditing] = useState(false);
  const [showPrompt, setShowPrompt] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const [emp, list, runList, events] = await Promise.all([
        api.employees.get(employeeId),
        api.tasks.byAssignee(employeeId),
        api.runs.list({ employee_id: employeeId, limit: 20 }),
        api.events({ employee_id: employeeId, limit: 15 }),
      ]);
      setEmployee(emp);
      setTasks(list);
      setRuns(runList);
      setActivity(events);
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Gagal memuat AI Employee.");
    }
  }, [employeeId]);

  useEffect(() => {
    setEditing(false);
    setNotice(null);
    void load();
  }, [load]);

  // Event real-time untuk employee ini → muat ulang (digabung agar tidak membanjiri backend).
  const latestForMe = liveEvents?.find((e) => e.employee_id === employeeId)?.id;
  const reloadTimer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  useEffect(() => {
    if (!latestForMe) return;
    clearTimeout(reloadTimer.current);
    reloadTimer.current = setTimeout(() => void load(), 500);
    return () => clearTimeout(reloadTimer.current);
  }, [latestForMe, load]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  function changed(emp: Employee) {
    setEmployee(emp);
    onChanged?.(emp);
  }

  async function toggleEnabled() {
    if (!employee) return;
    const enabling = employee.status === "disabled";
    if (
      !enabling &&
      !window.confirm(`Nonaktifkan ${employee.name}? Tugas yang belum dikerjakan dilepas (kembali ke "Belum ditugaskan") dan run yang berjalan dijeda.`)
    )
      return;
    setBusy(true);
    try {
      changed(await api.employees.setEnabled(employee.id, enabling));
      setTasks(await api.tasks.byAssignee(employee.id));
      setNotice(enabling ? "Employee diaktifkan kembali." : "Employee dinonaktifkan.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Gagal mengubah status.");
    } finally {
      setBusy(false);
    }
  }

  async function writeNote() {
    if (!employee) return;
    setBusy(true);
    try {
      const result = await api.employees.writeBrainNote(employee.id);
      setNotice(result.brain_note === "created" ? `Catatan Brain dibuat: ${result.brain_path}` : result.brain_note === "existing" ? "Catatan Brain sudah ada." : "Catatan Brain gagal dibuat (lihat log).");
      await load();
    } finally {
      setBusy(false);
    }
  }

  return (
    <aside
      role="dialog"
      aria-label="Detail AI Employee"
      data-testid="employee-panel"
      className="fixed inset-y-0 right-0 z-40 w-full max-w-md overflow-y-auto border-l border-slate-800 bg-slate-950/95 p-4 shadow-2xl backdrop-blur"
    >
      <div className="mb-3 flex items-center justify-between">
        <h2 className="text-sm font-medium text-slate-400">AI Employee</h2>
        <Button onClick={onClose} aria-label="Tutup panel">
          ✕
        </Button>
      </div>
      {error && <Alert>{error}</Alert>}
      {!employee ? (
        !error && <p className="text-sm text-slate-500">Memuat…</p>
      ) : editing ? (
        <ProfileForm
          mode="employee"
          initial={{ ...employee, department: employee.department_name ?? "" }}
          submitLabel="Simpan profil"
          onCancel={() => setEditing(false)}
          onSubmit={async (v) => {
            changed(
              await api.employees.update(employee.id, {
                name: v.name ?? employee.name,
                title: v.title,
                description: v.description,
                system_prompt: v.system_prompt,
                skills: v.skills,
                tools: v.tools,
                max_risk_level: v.max_risk_level,
                provider: v.provider ?? "mock",
                model: v.model ?? "mock-default",
              }),
            );
            setEditing(false);
            setNotice("Profil disimpan.");
          }}
        />
      ) : (
        <div className="space-y-4 text-sm">
          <div className="flex items-start gap-3">
            <Avatar code={employee.code} status={employee.status} executive={!!employee.executive_role} size={52} />
            <div className="min-w-0">
              <p className="text-lg font-semibold text-slate-100" data-testid="employee-name">
                {employee.name}
              </p>
              <p className="text-slate-300">{employee.title}</p>
              <div className="mt-1 flex flex-wrap items-center gap-1.5">
                <EmployeeStatusBadge status={employee.status} />
                {employee.executive_role && <Pill tone="border-amber-500/40 text-amber-300">{EXECUTIVE_LABELS[employee.executive_role]}</Pill>}
                {employee.provider_state === "MOCK" && <MockBadge />}
              </div>
            </div>
          </div>
          {employee.status_message && <p className="rounded-lg border border-slate-800 bg-slate-900/60 px-3 py-2 text-slate-300">{employee.status_message}</p>}
          {(() => {
            const active = runs.find((r) => ACTIVE_RUN.includes(r.status));
            const lastHandoff = runs.find((r) => r.status === "succeeded" && r.handoff_note);
            return (
              <>
                <section data-testid="active-run" className="rounded-lg border border-slate-800 p-2.5">
                  <p className="mb-1 text-slate-500">Tugas aktif</p>
                  {active ? (
                    <div className="space-y-1.5">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-medium text-slate-200">{active.task_title}</span>
                        <RunStatusBadge status={active.status} />
                      </div>
                      <StepProgress index={active.step_index} total={active.step_total} label={`Progres ${active.task_title}`} />
                      <div className="flex flex-wrap items-center gap-2 text-xs text-slate-400">
                        <ProviderLabel provider={active.provider} model={active.model} mock={active.provider_mock} />
                        <span>
                          percobaan {active.attempt}/{active.max_attempts}
                        </span>
                      </div>
                      {active.last_error && <p className="text-xs text-amber-300">{active.last_error}</p>}
                      <RunControls run={active} onDone={() => void load()} />
                    </div>
                  ) : (
                    <p className="text-xs text-slate-500">Tidak ada run aktif. Jalankan tugas dari Mission Center atau Production Monitor.</p>
                  )}
                  {runs
                    .filter((r) => r.status === "failed")
                    .slice(0, 2)
                    .map((r) => (
                      <div key={r.id} className="mt-2 space-y-1 border-t border-slate-800 pt-2 text-xs">
                        <p className="text-rose-300">
                          Gagal: {r.task_title} — {r.last_error}
                        </p>
                        <RunControls run={r} onDone={() => void load()} />
                      </div>
                    ))}
                </section>
                <section>
                  <p className="mb-1 text-slate-500">Handoff note terakhir</p>
                  {lastHandoff ? (
                    <div data-testid="last-handoff" className="max-h-48 overflow-y-auto whitespace-pre-wrap rounded-lg border border-slate-800 bg-slate-900/60 p-2 text-xs text-slate-300">
                      <p className="mb-1 text-[10px] text-slate-500">{lastHandoff.task_title}</p>
                      {lastHandoff.handoff_note}
                    </div>
                  ) : (
                    <p className="text-xs text-slate-500">Belum ada.</p>
                  )}
                </section>
              </>
            );
          })()}
          {notice && <Alert tone="success">{notice}</Alert>}

          <dl className="grid grid-cols-[120px_1fr] gap-y-1">
            <dt className="text-slate-500">Kode</dt>
            <dd className="font-mono text-xs text-slate-300">{employee.code}</dd>
            <dt className="text-slate-500">Penempatan</dt>
            <dd className="text-slate-300">{employee.mission_name ?? "Executive Layer"}</dd>
            <dt className="text-slate-500">Departemen</dt>
            <dd className="text-slate-300">{employee.department_name ?? "—"}</dd>
            <dt className="text-slate-500">Provider</dt>
            <dd className="text-slate-300">
              {employee.provider} / {employee.model}
            </dd>
            <dt className="text-slate-500">Risiko maks.</dt>
            <dd>
              <RiskBadge level={employee.max_risk_level} />
            </dd>
            <dt className="text-slate-500">Template</dt>
            <dd className="text-slate-300">{employee.template_key ?? "—"}</dd>
          </dl>

          {employee.description && <p className="text-slate-300">{employee.description}</p>}

          <div>
            <p className="mb-1 text-slate-500">Skill</p>
            <div className="flex flex-wrap gap-1">{employee.skills.length ? employee.skills.map((s) => <Pill key={s}>{s}</Pill>) : <span className="text-slate-500">—</span>}</div>
          </div>
          <div>
            <p className="mb-1 text-slate-500">Tools</p>
            <div className="flex flex-wrap gap-1">{employee.tools.length ? employee.tools.map((t) => <Pill key={t}>{t}</Pill>) : <span className="text-slate-500">—</span>}</div>
          </div>
          <div>
            <button type="button" className="text-xs text-indigo-300 hover:underline" onClick={() => setShowPrompt((v) => !v)}>
              {showPrompt ? "Sembunyikan system prompt" : "Lihat system prompt"}
            </button>
            {showPrompt && <pre className="mt-1 max-h-60 overflow-auto whitespace-pre-wrap rounded-lg border border-slate-800 bg-slate-900 p-2 text-xs text-slate-300">{employee.system_prompt}</pre>}
          </div>

          <div>
            <p className="mb-1 text-slate-500">Agent Mind View (memori Brain)</p>
            {employee.brain_note_exists ? (
              canBrain ? (
                <Link className="text-indigo-300 hover:underline" to={`/brain?path=${encodeURIComponent(employee.brain_path)}`}>
                  {employee.brain_path}
                </Link>
              ) : (
                <span className="text-slate-300">{employee.brain_path}</span>
              )
            ) : (
              <div className="flex items-center gap-2">
                <span className="text-slate-500">Belum ada ({employee.brain_path})</span>
                {canManage && (
                  <Button disabled={busy} onClick={() => void writeNote()}>
                    Buat catatan Brain
                  </Button>
                )}
              </div>
            )}
          </div>

          <div>
            <p className="mb-1 text-slate-500">Tugas ({tasks.filter((t) => !["done", "cancelled", "failed"].includes(t.status)).length} terbuka)</p>
            {tasks.length === 0 ? (
              <p className="text-slate-500">Belum ada tugas.</p>
            ) : (
              <ul className="space-y-1" data-testid="employee-tasks">
                {tasks.map((t) => (
                  <li key={t.id} className="flex items-center justify-between gap-2 rounded border border-slate-800 px-2 py-1">
                    <span className="truncate text-slate-200">{t.title}</span>
                    <span className="shrink-0 text-xs text-slate-400">
                      {t.risk_level} · {TASK_STATUS_LABELS[t.status]}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </div>

          <section>
            <p className="mb-1 text-slate-500">Log aktivitas</p>
            <div className="max-h-56 overflow-y-auto pr-1">
              <ActivityFeed events={activity} />
            </div>
          </section>

          <TalkToEmployee employee={employee} />

          {canManage && (
            <div className="flex flex-wrap gap-2 border-t border-slate-800 pt-3">
              <Button onClick={() => setEditing(true)} disabled={busy}>
                Ubah profil
              </Button>
              {!employee.executive_role && (
                <Button variant={employee.status === "disabled" ? "primary" : "danger"} disabled={busy} onClick={() => void toggleEnabled()}>
                  {employee.status === "disabled" ? "Aktifkan" : "Nonaktifkan"}
                </Button>
              )}
            </div>
          )}
        </div>
      )}
    </aside>
  );
}
