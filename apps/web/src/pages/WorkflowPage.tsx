import { useCallback, useEffect, useState } from "react";
import { RISK_LEVELS, RiskBadge } from "../components/company/labels";
import { Alert, Button, Card } from "../components/ui";
import { api, ApiError } from "../services/api";
import { useAuthStore } from "../stores/authStore";
import { useMissionStore } from "../stores/missionStore";
import type { RiskLevel, WorkflowStageDef, WorkflowView } from "../types/api";

const OPTIONAL_STEPS = ["work", "review"];

function riskIndex(level: string): number {
  return RISK_LEVELS.indexOf(level as RiskLevel);
}

/**
 * Workflow Studio: ubah tahap, agent per tahap, langkah eksekusi, dan retry untuk misi terpilih.
 * Aturan keselamatan ditegakkan backend (risiko tidak bisa diturunkan, tahap R3+ tidak bisa dihapus);
 * UI menampilkan batas yang sama agar jelas sebelum menyimpan.
 */
export function WorkflowPage() {
  const canManage = useAuthStore((s) => s.can("missions:manage"));
  const selectedId = useMissionStore((s) => s.selectedId);
  const [view, setView] = useState<WorkflowView | null>(null);
  const [stages, setStages] = useState<WorkflowStageDef[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    if (!selectedId) return;
    api.workflow
      .get(selectedId)
      .then((v) => {
        setView(v);
        setStages(v.stages.map((s) => ({ ...s, roles: [...s.roles], steps: [...s.steps] })));
        setError(null);
      })
      .catch((err) => setError(err instanceof ApiError ? err.message : "Gagal memuat workflow."));
  }, [selectedId]);

  useEffect(() => {
    setView(null);
    setNotice(null);
    load();
  }, [load]);

  if (!selectedId) {
    return <Alert tone="info">Pilih misi (pemilih misi di atas) untuk melihat dan mengubah workflow-nya.</Alert>;
  }

  const floors = Object.fromEntries((view?.defaults ?? []).map((s) => [s.key, s.risk_level])) as Record<string, RiskLevel>;
  const editable = canManage && view !== null && !["completed", "archived"].includes(view.mission_status);
  const dirty = view !== null && JSON.stringify(view.stages) !== JSON.stringify(stages);

  function update(index: number, patch: Partial<WorkflowStageDef>) {
    setStages((list) => list.map((s, i) => (i === index ? { ...s, ...patch } : s)));
    setNotice(null);
  }

  function move(index: number, delta: number) {
    setStages((list) => {
      const next = [...list];
      const [item] = next.splice(index, 1);
      next.splice(index + delta, 0, item);
      return next;
    });
  }

  function addStage() {
    const base = `tahap-${stages.length + 1}`;
    setStages((list) => [
      ...list,
      { key: list.some((s) => s.key === base) ? `${base}-${Date.now() % 1000}` : base, name: "Tahap baru", roles: [], risk_level: "R1", note: "", max_attempts: 3, steps: ["context", "work", "review", "handoff"] },
    ]);
  }

  function toggleStep(index: number, key: string, on: boolean) {
    const stage = stages[index];
    const middle = OPTIONAL_STEPS.filter((k) => (k === key ? on : stage.steps.includes(k)));
    update(index, { steps: ["context", ...middle, "handoff"] });
  }

  async function save() {
    if (!view || !selectedId) return;
    setBusy(true);
    try {
      const saved = await api.workflow.save(selectedId, stages, view.version);
      setView(saved);
      setStages(saved.stages.map((s) => ({ ...s, roles: [...s.roles], steps: [...s.steps] })));
      setNotice(`Workflow disimpan (versi ${saved.version}). Berlaku untuk run berikutnya; dicatat di Brain dan audit log.`);
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Gagal menyimpan workflow.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-4">
      {error && <Alert>{error}</Alert>}
      {notice && <Alert tone="success">{notice}</Alert>}
      {view && (
        <>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-sm text-slate-400" data-testid="workflow-meta">
              {view.mission_name} · versi {view.version} · {stages.length} tahap
              {view.version === 0 && " · belum ada Mission Plan yang di-approve"}
            </p>
            {editable && (
              <div className="flex gap-2">
                <Button onClick={addStage}>+ Tahap</Button>
                <Button disabled={!dirty || busy} onClick={load}>
                  Batalkan perubahan
                </Button>
                <Button variant="primary" disabled={!dirty || busy} onClick={() => void save()}>
                  Simpan workflow
                </Button>
              </div>
            )}
          </div>
          <p className="text-xs text-slate-500">
            Setiap tugas dijalankan sebagai graph LangGraph: <b>baca Brain → kerjakan → cek mandiri → handoff note</b>, dengan checkpoint PostgreSQL per langkah. Tahap
            berikutnya dimulai otomatis setelah semua tugas tahap sebelumnya selesai. Tahap berisiko R3+ dan batas risiko dari Mission Plan tidak dapat dilemahkan.
          </p>
          <ol className="space-y-3" data-testid="workflow-stages">
            {stages.map((stage, i) => {
              const locked = view.locked[stage.key];
              const floor = floors[stage.key];
              return (
                <li key={`${stage.key}-${i}`} data-testid="workflow-stage">
                  <Card>
                    <div className="grid gap-3 text-sm lg:grid-cols-[1fr_1fr]">
                      <div className="space-y-2">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-xs text-slate-300">{i + 1}</span>
                          {editable ? (
                            <input
                              aria-label={`Nama tahap ${i + 1}`}
                              value={stage.name}
                              onChange={(e) => update(i, { name: e.target.value })}
                              className="min-w-0 flex-1 rounded-lg border border-slate-700 bg-slate-950 px-2 py-1"
                            />
                          ) : (
                            <span className="font-medium text-slate-200">{stage.name}</span>
                          )}
                          <RiskBadge level={stage.risk_level} />
                          {locked && <span className="rounded border border-amber-500/40 px-1.5 py-0.5 text-[10px] text-amber-300">wajib</span>}
                        </div>
                        <p className="font-mono text-[11px] text-slate-500">{stage.key}</p>
                        <label className="flex items-center gap-2 text-xs text-slate-400">
                          Risiko
                          <select
                            aria-label={`Risiko tahap ${stage.name}`}
                            value={stage.risk_level}
                            disabled={!editable}
                            onChange={(e) => update(i, { risk_level: e.target.value as RiskLevel })}
                            className="rounded border border-slate-700 bg-slate-950 px-1 py-0.5"
                          >
                            {RISK_LEVELS.map((r) => (
                              <option key={r} value={r} disabled={floor !== undefined && riskIndex(r) < riskIndex(floor)}>
                                {r}
                                {floor !== undefined && riskIndex(r) < riskIndex(floor) ? " (di bawah batas)" : ""}
                              </option>
                            ))}
                          </select>
                          Maks. percobaan
                          <input
                            type="number"
                            aria-label={`Maksimal percobaan ${stage.name}`}
                            min={1}
                            max={view.max_attempts_limit}
                            value={stage.max_attempts}
                            disabled={!editable}
                            onChange={(e) => update(i, { max_attempts: Number(e.target.value) })}
                            className="w-14 rounded border border-slate-700 bg-slate-950 px-1 py-0.5"
                          />
                        </label>
                        <div className="text-xs text-slate-400">
                          Langkah:{" "}
                          {view.step_library.map((step) => {
                            const fixed = !OPTIONAL_STEPS.includes(step.key);
                            return (
                              <label key={step.key} className="mr-2 inline-flex items-center gap-1">
                                <input
                                  type="checkbox"
                                  aria-label={`Langkah ${step.name} di ${stage.name}`}
                                  checked={stage.steps.includes(step.key)}
                                  disabled={!editable || fixed}
                                  onChange={(e) => toggleStep(i, step.key, e.target.checked)}
                                />
                                {step.name}
                              </label>
                            );
                          })}
                        </div>
                        {editable ? (
                          <input
                            aria-label={`Catatan tahap ${stage.name}`}
                            placeholder="Catatan (opsional)"
                            value={stage.note}
                            onChange={(e) => update(i, { note: e.target.value })}
                            className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2 py-1 text-xs"
                          />
                        ) : (
                          stage.note && <p className="text-xs text-slate-400">{stage.note}</p>
                        )}
                      </div>
                      <div className="space-y-2">
                        <p className="text-xs text-slate-500">Agent di tahap ini {stage.roles.length === 0 && "(tanpa agent — keputusan Manager)"}</p>
                        <div className="flex flex-wrap gap-1.5">
                          {view.roles.map((role) => (
                            <label key={role} className={`inline-flex items-center gap-1 rounded border px-1.5 py-0.5 text-xs ${stage.roles.includes(role) ? "border-indigo-500/50 text-indigo-200" : "border-slate-800 text-slate-500"}`}>
                              <input
                                type="checkbox"
                                aria-label={`Peran ${role} di ${stage.name}`}
                                checked={stage.roles.includes(role)}
                                disabled={!editable}
                                onChange={(e) => update(i, { roles: e.target.checked ? [...stage.roles, role] : stage.roles.filter((r) => r !== role) })}
                              />
                              {role}
                            </label>
                          ))}
                          {view.roles.length === 0 && <span className="text-xs text-slate-500">Belum ada AI Employee di misi ini.</span>}
                        </div>
                        {editable && (
                          <div className="flex gap-1.5 pt-1">
                            <Button disabled={i === 0} onClick={() => move(i, -1)} aria-label={`Naikkan ${stage.name}`}>
                              ↑
                            </Button>
                            <Button disabled={i === stages.length - 1} onClick={() => move(i, 1)} aria-label={`Turunkan ${stage.name}`}>
                              ↓
                            </Button>
                            <Button
                              variant="danger"
                              disabled={!!locked}
                              title={locked ? "Tahap wajib (R3+) tidak dapat dihapus" : undefined}
                              onClick={() => setStages((list) => list.filter((_, j) => j !== i))}
                              aria-label={`Hapus tahap ${stage.name}`}
                            >
                              Hapus
                            </Button>
                          </div>
                        )}
                      </div>
                    </div>
                  </Card>
                </li>
              );
            })}
          </ol>
        </>
      )}
    </div>
  );
}
