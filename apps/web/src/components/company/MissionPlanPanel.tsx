import { useCallback, useEffect, useMemo, useState } from "react";
import { api, ApiError } from "../../services/api";
import { useAuthStore } from "../../stores/authStore";
import type { AgentTemplate, Mission, MissionPlan, PlanTask, PlanUpdate, RiskLevel } from "../../types/api";
import { formatNumber } from "../missions/Charts";
import { Alert, Button, Card, formatDateTime } from "../ui";
import { MockBadge, PLAN_STATUS_LABELS, Pill, RISK_LEVELS, RiskBadge } from "./labels";

const PLANNABLE = new Set(["draft", "waiting_approval", "running", "paused"]);
const inputClass = "rounded-lg border border-slate-700 bg-slate-950 px-2 py-1 text-sm text-slate-100 outline-none focus:border-indigo-400";

function toEdit(plan: MissionPlan): PlanUpdate {
  return {
    summary: plan.summary,
    departments: plan.plan.departments.map((d) => ({ name: d.name, employees: d.employees.map((e) => ({ template_key: e.template_key })) })),
    initial_tasks: plan.plan.initial_tasks.map((t) => ({ ...t })),
  };
}

/** Tugas yang perannya sudah dihapus dari rencana kembali "belum ditugaskan" (agar rencana tetap valid). */
function normalize(draft: PlanUpdate): PlanUpdate {
  const roles = new Set(draft.departments.flatMap((d) => d.employees.map((e) => e.template_key)));
  return { ...draft, initial_tasks: draft.initial_tasks.map((t) => (t.role && !roles.has(t.role) ? { ...t, role: null } : t)) };
}

function PlanEditor({ plan, templates, onSaved, onCancel }: { plan: MissionPlan; templates: AgentTemplate[]; onSaved: (p: MissionPlan) => void; onCancel: () => void }) {
  const [draft, setDraftRaw] = useState<PlanUpdate>(() => toEdit(plan));
  const setDraft = (next: PlanUpdate | ((d: PlanUpdate) => PlanUpdate)) =>
    setDraftRaw((current) => normalize(typeof next === "function" ? next(current) : next));
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const byKey = useMemo(() => new Map(templates.map((t) => [t.key, t])), [templates]);
  const roles = [...new Set(draft.departments.flatMap((d) => d.employees.map((e) => e.template_key)))];

  function updateDept(index: number, change: Partial<PlanUpdate["departments"][number]>) {
    setDraft((d) => ({ ...d, departments: d.departments.map((x, i) => (i === index ? { ...x, ...change } : x)) }));
  }
  function updateTask(index: number, change: Partial<PlanTask>) {
    setDraft((d) => ({ ...d, initial_tasks: d.initial_tasks.map((x, i) => (i === index ? { ...x, ...change } : x)) }));
  }

  async function save() {
    setBusy(true);
    try {
      onSaved(await api.plans.update(plan.id, draft));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Gagal menyimpan rencana.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-4 text-sm" data-testid="plan-editor">
      <label className="block">
        <span className="mb-1 block text-slate-400">Ringkasan</span>
        <textarea rows={2} className={`${inputClass} w-full`} value={draft.summary} onChange={(e) => setDraft({ ...draft, summary: e.target.value })} />
      </label>
      <div>
        <p className="mb-2 text-slate-400">Departemen &amp; AI Employee</p>
        <div className="space-y-2">
          {draft.departments.map((dept, i) => (
            <div key={i} className="rounded-lg border border-slate-800 p-2">
              <div className="flex gap-2">
                <input aria-label="Nama departemen" className={`${inputClass} flex-1`} value={dept.name} onChange={(e) => updateDept(i, { name: e.target.value })} />
                <Button
                  variant="danger"
                  aria-label={`Hapus departemen ${dept.name}`}
                  onClick={() => setDraft({ ...draft, departments: draft.departments.filter((_, j) => j !== i) })}
                >
                  Hapus
                </Button>
              </div>
              <div className="mt-2 flex flex-wrap gap-1">
                {dept.employees.map((emp, j) => (
                  <span key={`${emp.template_key}-${j}`} className="inline-flex items-center gap-1 rounded-full border border-slate-700 px-2 py-0.5 text-xs text-slate-200">
                    {byKey.get(emp.template_key)?.title ?? emp.template_key}
                    <button
                      type="button"
                      aria-label={`Hapus ${emp.template_key}`}
                      className="text-slate-500 hover:text-rose-300"
                      onClick={() => updateDept(i, { employees: dept.employees.filter((_, k) => k !== j) })}
                    >
                      ×
                    </button>
                  </span>
                ))}
                <select
                  aria-label={`Tambah employee ke ${dept.name}`}
                  className={`${inputClass} text-xs`}
                  value=""
                  onChange={(e) => e.target.value && updateDept(i, { employees: [...dept.employees, { template_key: e.target.value }] })}
                >
                  <option value="">+ tambah…</option>
                  {templates
                    .filter((t) => t.department !== "Executive")
                    .map((t) => (
                      <option key={t.key} value={t.key}>
                        {t.title} ({t.key})
                      </option>
                    ))}
                </select>
              </div>
            </div>
          ))}
          <Button onClick={() => setDraft({ ...draft, departments: [...draft.departments, { name: "Departemen Baru", employees: [] }] })}>+ Departemen</Button>
        </div>
      </div>
      <div>
        <p className="mb-2 text-slate-400">Tugas awal</p>
        <div className="space-y-2">
          {draft.initial_tasks.map((task, i) => (
            <div key={i} className="grid gap-2 rounded-lg border border-slate-800 p-2 sm:grid-cols-[1fr_160px_70px_60px_auto]">
              <input aria-label="Judul tugas" className={inputClass} value={task.title} onChange={(e) => updateTask(i, { title: e.target.value })} />
              <select aria-label="Peran" className={inputClass} value={task.role ?? ""} onChange={(e) => updateTask(i, { role: e.target.value || null })}>
                <option value="">(belum ditugaskan)</option>
                {roles.map((r) => (
                  <option key={r} value={r}>
                    {byKey.get(r)?.title ?? r}
                  </option>
                ))}
              </select>
              <select aria-label="Risiko" className={inputClass} value={task.risk_level} onChange={(e) => updateTask(i, { risk_level: e.target.value as RiskLevel })}>
                {RISK_LEVELS.map((r) => (
                  <option key={r}>{r}</option>
                ))}
              </select>
              <input aria-label="Prioritas" type="number" min={1} max={5} className={inputClass} value={task.priority} onChange={(e) => updateTask(i, { priority: Number(e.target.value) })} />
              <Button
                variant="danger"
                aria-label={`Hapus tugas ${task.title}`}
                onClick={() => setDraft({ ...draft, initial_tasks: draft.initial_tasks.filter((_, j) => j !== i) })}
              >
                Hapus
              </Button>
            </div>
          ))}
          <Button
            onClick={() =>
              setDraft({ ...draft, initial_tasks: [...draft.initial_tasks, { title: "Tugas baru", role: null, stage: "", risk_level: "R1", priority: 3, description: "" }] })
            }
          >
            + Tugas
          </Button>
        </div>
      </div>
      {error && <Alert>{error}</Alert>}
      <div className="flex gap-2">
        <Button variant="primary" disabled={busy} onClick={() => void save()}>
          Simpan perubahan rencana
        </Button>
        <Button disabled={busy} onClick={onCancel}>
          Batal
        </Button>
      </div>
    </div>
  );
}

function PlanView({ plan }: { plan: MissionPlan }) {
  const content = plan.plan;
  const total = content.departments.reduce((n, d) => n + d.employees.length, 0);
  return (
    <div className="space-y-4 text-sm" data-testid="plan-view">
      <p className="text-slate-200">{plan.summary}</p>
      <div className="grid gap-3 sm:grid-cols-3">
        <div className="rounded-lg border border-slate-800 p-2">
          <p className="text-xs text-slate-500">Organisasi</p>
          <p className="text-slate-100">
            {content.departments.length} departemen · {total} AI Employee
          </p>
        </div>
        <div className="rounded-lg border border-slate-800 p-2">
          <p className="text-xs text-slate-500">Estimasi biaya</p>
          <p className="text-slate-100">
            {formatNumber(content.estimated_cost.per_day)} {content.estimated_cost.currency}/hari
          </p>
          <p className="text-[11px] text-slate-500">{content.estimated_cost.basis}</p>
        </div>
        <div className="rounded-lg border border-slate-800 p-2">
          <p className="text-xs text-slate-500">Konteks Brain</p>
          <p className="text-slate-100">
            {content.context.notes.length} catatan · ±{formatNumber(content.context.tokens)} token
          </p>
        </div>
      </div>
      <div>
        <p className="mb-1 text-slate-400">Departemen</p>
        <ul className="space-y-1">
          {content.departments.map((d) => (
            <li key={d.name} className="flex flex-wrap items-center gap-1">
              <span className="mr-1 font-medium text-slate-200">{d.name}:</span>
              {d.employees.map((e, i) => (
                <Pill key={`${e.template_key}-${i}`}>{e.title}</Pill>
              ))}
            </li>
          ))}
        </ul>
      </div>
      <div>
        <p className="mb-1 text-slate-400">Workflow (dijalankan runtime agent)</p>
        <ol className="space-y-1">
          {content.workflow.map((s, i) => (
            <li key={s.key} className="flex flex-wrap items-center gap-2">
              <span className="w-5 text-right text-slate-500">{i + 1}.</span>
              <span className="text-slate-200">{s.name}</span>
              <RiskBadge level={s.risk_level} />
              {s.note && <span className="text-xs text-slate-500">{s.note}</span>}
            </li>
          ))}
        </ol>
      </div>
      {content.approvals_required.length > 0 && (
        <div>
          <p className="mb-1 text-slate-400">Butuh approval Manager</p>
          <ul className="list-inside list-disc text-slate-300">
            {content.approvals_required.map((a) => (
              <li key={a.stage}>
                {a.name} ({a.risk_level} · mode {a.mode})
              </li>
            ))}
          </ul>
        </div>
      )}
      <div>
        <p className="mb-1 text-slate-400">Risiko</p>
        <ul className="list-inside list-disc text-slate-300">
          {content.risks.map((r) => (
            <li key={r}>{r}</li>
          ))}
        </ul>
      </div>
      <div>
        <p className="mb-1 text-slate-400">Tugas awal ({content.initial_tasks.length})</p>
        <ul className="space-y-1">
          {content.initial_tasks.map((t, i) => (
            <li key={i} className="flex items-center justify-between gap-2 rounded border border-slate-800 px-2 py-1">
              <span className="text-slate-200">{t.title}</span>
              <span className="text-xs text-slate-500">
                {t.role ?? "belum ditugaskan"} · {t.risk_level} · P{t.priority}
              </span>
            </li>
          ))}
        </ul>
      </div>
      <p className="text-xs text-slate-500">Tools: {content.tools.join(", ") || "—"}</p>
    </div>
  );
}

/** Mission Builder: AI CEO (MOCK) menyusun rencana → Manager mengedit → approve/reject. */
export function MissionPlanPanel({ mission, onMissionChange }: { mission: Mission; onMissionChange: (m: Mission) => void }) {
  const canManage = useAuthStore((s) => s.can("missions:manage"));
  const [plans, setPlans] = useState<MissionPlan[] | null>(null);
  const [templates, setTemplates] = useState<AgentTemplate[]>([]);
  const [editing, setEditing] = useState(false);
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      setPlans(await api.plans.list(mission.id));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Gagal memuat rencana.");
      setPlans([]);
    }
  }, [mission.id]);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    if (editing && templates.length === 0) api.agentTemplates.list().then(setTemplates).catch(() => setTemplates([]));
  }, [editing, templates.length]);

  async function run(action: () => Promise<string>) {
    setBusy(true);
    setError(null);
    try {
      setNotice(await action());
      await load();
      onMissionChange(await api.missions.get(mission.id));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Permintaan gagal.");
    } finally {
      setBusy(false);
    }
  }

  const current = plans?.[0] ?? null;
  const proposed = current?.status === "proposed" ? current : null;
  const canPlan = canManage && PLANNABLE.has(mission.status);

  return (
    <Card
      title="Mission Plan (AI CEO)"
      actions={
        canPlan && !editing ? (
          <Button
            data-testid="generate-plan"
            variant={current ? "default" : "primary"}
            disabled={busy}
            onClick={() =>
              void run(async () => {
                const plan = await api.plans.generate(mission.id);
                return `AI CEO menyusun Mission Plan v${plan.version} (MOCK). Tinjau, ubah bila perlu, lalu approve atau tolak.`;
              })
            }
          >
            {current ? "Susun ulang rencana" : "Minta AI CEO menyusun rencana"}
          </Button>
        ) : undefined
      }
    >
      {error && <Alert>{error}</Alert>}
      {notice && (
        <div className="mb-3">
          <Alert tone="success">{notice}</Alert>
        </div>
      )}
      {plans === null ? (
        <p className="text-sm text-slate-500">Memuat…</p>
      ) : !current ? (
        <p className="text-sm text-slate-400">
          Belum ada rencana. AI CEO membaca Brain + template misi + Policy Engine lalu menyusun departemen, AI Employee, workflow, estimasi biaya, risiko, dan tugas awal.
          Planner saat ini <strong>MOCK</strong> (tanpa LLM).
        </p>
      ) : (
        <div className="space-y-3" data-testid="mission-plan">
          <div className="flex flex-wrap items-center gap-2 text-xs text-slate-400">
            <span className="text-sm font-medium text-slate-200">v{current.version}</span>
            <Pill tone={current.status === "proposed" ? "border-amber-500/40 text-amber-300" : current.status === "approved" ? "border-emerald-500/40 text-emerald-300" : "border-slate-700 text-slate-400"}>
              {PLAN_STATUS_LABELS[current.status]}
            </Pill>
            {current.is_mock && <MockBadge label="MOCK PLANNER" />}
            {current.edited && <Pill>diedit Manager</Pill>}
            <span>
              oleh {current.author_label} · {current.provider}/{current.model} · {formatDateTime(current.created_at)}
            </span>
          </div>
          {editing && proposed ? (
            <PlanEditor
              plan={proposed}
              templates={templates}
              onCancel={() => setEditing(false)}
              onSaved={(p) => {
                setPlans((list) => (list ? [p, ...list.slice(1)] : [p]));
                setEditing(false);
                setNotice("Perubahan rencana disimpan.");
              }}
            />
          ) : (
            <PlanView plan={current} />
          )}
          {current.decision_note && <p className="text-xs text-slate-400">Catatan keputusan: {current.decision_note}</p>}
          {proposed && canManage && !editing && (
            <div className="space-y-2 border-t border-slate-800 pt-3">
              <input
                aria-label="Catatan keputusan"
                placeholder="Catatan keputusan (opsional)"
                value={note}
                onChange={(e) => setNote(e.target.value)}
                className={`${inputClass} w-full`}
              />
              <div className="flex flex-wrap gap-2">
                <Button
                  variant="primary"
                  data-testid="approve-plan"
                  disabled={busy}
                  onClick={() => {
                    if (!window.confirm("Approve rencana ini? AI Employee akan direkrut, tugas awal dibuat, dan misi berstatus Berjalan.")) return;
                    void run(async () => {
                      const result = await api.plans.approve(proposed.id, note);
                      setNote("");
                      return `Rencana di-approve: ${result.hired.length} AI Employee direkrut, ${result.tasks_created} tugas dibuat. Jalankan misi lalu pantau hasilnya di Production Monitor.`;
                    });
                  }}
                >
                  Approve rencana
                </Button>
                <Button disabled={busy} onClick={() => setEditing(true)}>
                  Ubah rencana
                </Button>
                <Button
                  variant="danger"
                  disabled={busy}
                  onClick={() =>
                    void run(async () => {
                      await api.plans.reject(proposed.id, note);
                      setNote("");
                      return "Rencana ditolak. Misi kembali ke Draft (bila sebelumnya menunggu approval).";
                    })
                  }
                >
                  Tolak
                </Button>
              </div>
            </div>
          )}
          {plans.length > 1 && (
            <details className="text-xs text-slate-500">
              <summary className="cursor-pointer">Riwayat rencana ({plans.length})</summary>
              <ul className="mt-1 space-y-0.5">
                {plans.map((p) => (
                  <li key={p.id}>
                    v{p.version} · {PLAN_STATUS_LABELS[p.status]} · {formatDateTime(p.created_at)}
                  </li>
                ))}
              </ul>
            </details>
          )}
        </div>
      )}
    </Card>
  );
}
