import { useCallback, useEffect, useMemo, useState } from "react";
import { Avatar } from "../components/company/Avatar";
import { EmployeeDetailPanel } from "../components/company/EmployeeDetailPanel";
import { EMPLOYEE_STATUS_LABELS, EXECUTIVE_LABELS, EmployeeStatusBadge, MockBadge, Pill } from "../components/company/labels";
import { TemplateLibrary } from "../components/company/TemplateLibrary";
import { Alert, Button, Card } from "../components/ui";
import { api, ApiError } from "../services/api";
import { useAuthStore } from "../stores/authStore";
import { useMissionStore } from "../stores/missionStore";
import type { AgentTemplate, Employee, EmployeeStatus } from "../types/api";

type Tab = "employees" | "templates";

function HireForm({ missionId, onHired }: { missionId: string; onHired: (e: Employee) => void }) {
  const [templates, setTemplates] = useState<AgentTemplate[]>([]);
  const [templateKey, setTemplateKey] = useState("");
  const [name, setName] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.agentTemplates
      .list()
      .then((list) => setTemplates(list.filter((t) => t.department !== "Executive")))
      .catch(() => setTemplates([]));
  }, []);

  async function hire() {
    setBusy(true);
    try {
      onHired(await api.employees.hire({ mission_id: missionId, template_key: templateKey, name: name.trim() || undefined }));
      setTemplateKey("");
      setName("");
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Gagal merekrut.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-2" data-testid="hire-form">
      <div className="flex flex-wrap gap-2">
        <select
          aria-label="Template agent"
          value={templateKey}
          onChange={(e) => setTemplateKey(e.target.value)}
          className="min-w-56 flex-1 rounded-lg border border-slate-700 bg-slate-950 px-2 py-1.5 text-sm text-slate-100"
        >
          <option value="">Pilih jabatan dari template…</option>
          {templates.map((t) => (
            <option key={t.key} value={t.key}>
              {t.department} · {t.title}
            </option>
          ))}
        </select>
        <input
          aria-label="Nama panggilan (opsional)"
          placeholder="Nama (opsional)"
          value={name}
          onChange={(e) => setName(e.target.value)}
          className="w-40 rounded-lg border border-slate-700 bg-slate-950 px-2 py-1.5 text-sm text-slate-100"
        />
        <Button variant="primary" disabled={busy || !templateKey} onClick={() => void hire()}>
          Rekrut
        </Button>
      </div>
      {error && <Alert>{error}</Alert>}
    </div>
  );
}

export function EmployeesPage() {
  const canManage = useAuthStore((s) => s.can("missions:manage"));
  const { missions, selectedId } = useMissionStore();
  const selectedMission = missions.find((m) => m.id === selectedId) ?? null;
  const [tab, setTab] = useState<Tab>("employees");
  const [employees, setEmployees] = useState<Employee[] | null>(null);
  const [statusFilter, setStatusFilter] = useState<EmployeeStatus | "">("");
  const [panel, setPanel] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setEmployees(await api.employees.list({ mission_id: selectedId }));
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Gagal memuat AI Employees.");
      setEmployees([]);
    }
  }, [selectedId]);

  useEffect(() => {
    void load();
  }, [load]);

  const visible = useMemo(() => (employees ?? []).filter((e) => !statusFilter || e.status === statusFilter), [employees, statusFilter]);
  const groups = useMemo(() => {
    const map = new Map<string, Employee[]>();
    for (const e of visible) {
      const key = e.executive_role ? "Executive Layer" : `${e.mission_name ?? "—"} · ${e.department_name ?? "Umum"}`;
      map.set(key, [...(map.get(key) ?? []), e]);
    }
    return [...map.entries()];
  }, [visible]);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2" role="tablist">
        {(["employees", "templates"] as Tab[]).map((t) => (
          <button
            key={t}
            role="tab"
            type="button"
            aria-selected={tab === t}
            onClick={() => setTab(t)}
            className={`rounded-lg px-3 py-1.5 text-sm ${tab === t ? "bg-indigo-500/20 text-indigo-200" : "text-slate-400 hover:bg-slate-800"}`}
          >
            {t === "employees" ? "AI Employees" : "Agent Template Library"}
          </button>
        ))}
      </div>

      {tab === "templates" ? (
        <TemplateLibrary />
      ) : (
        <>
          {error && <Alert>{error}</Alert>}
          {notice && <Alert tone="success">{notice}</Alert>}
          {canManage && selectedMission && selectedMission.status !== "completed" && (
            <Card title={`Rekrut AI Employee untuk “${selectedMission.name}”`}>
              <HireForm
                missionId={selectedMission.id}
                onHired={(e) => {
                  setNotice(`${e.name} (${e.title}) direkrut ke ${e.department_name}. Catatan Brain: ${e.brain_path}`);
                  void load();
                }}
              />
            </Card>
          )}
          {canManage && !selectedMission && (
            <p className="text-xs text-slate-500">Pilih misi di Mission Switcher untuk merekrut AI Employee ke misi tersebut.</p>
          )}
          <Card
            title={`AI Employees (${visible.length})`}
            actions={
              <select
                aria-label="Filter status"
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value as EmployeeStatus | "")}
                className="rounded-lg border border-slate-700 bg-slate-950 px-2 py-1 text-xs text-slate-200"
              >
                <option value="">Semua status</option>
                {Object.entries(EMPLOYEE_STATUS_LABELS).map(([k, v]) => (
                  <option key={k} value={k}>
                    {v}
                  </option>
                ))}
              </select>
            }
          >
            {employees === null ? (
              <p className="text-sm text-slate-500">Memuat…</p>
            ) : visible.length === 0 ? (
              <p className="text-sm text-slate-500">Belum ada AI Employee.</p>
            ) : (
              <div className="space-y-4" data-testid="employee-list">
                {groups.map(([group, list]) => (
                  <div key={group}>
                    <h4 className="mb-1 text-xs font-medium uppercase tracking-wide text-slate-500">{group}</h4>
                    <ul className="grid gap-2 md:grid-cols-2 xl:grid-cols-3">
                      {list.map((e) => (
                        <li key={e.id}>
                          <button
                            type="button"
                            data-testid="employee-card"
                            onClick={() => setPanel(e.id)}
                            className="flex w-full items-center gap-3 rounded-lg border border-slate-800 p-3 text-left hover:bg-slate-800/50"
                          >
                            <Avatar code={e.code} status={e.status} executive={!!e.executive_role} size={40} />
                            <span className="min-w-0 flex-1">
                              <span className="block truncate text-sm font-medium text-slate-200">{e.name}</span>
                              <span className="block truncate text-xs text-slate-400">{e.title}</span>
                              <span className="mt-1 flex flex-wrap items-center gap-1">
                                <EmployeeStatusBadge status={e.status} />
                                {e.executive_role && <Pill tone="border-amber-500/40 text-amber-300">{EXECUTIVE_LABELS[e.executive_role]}</Pill>}
                                {e.provider_state === "MOCK" && <MockBadge />}
                                {e.open_tasks > 0 && <span className="text-[11px] text-slate-400">{e.open_tasks} tugas</span>}
                              </span>
                            </span>
                          </button>
                        </li>
                      ))}
                    </ul>
                  </div>
                ))}
              </div>
            )}
          </Card>
        </>
      )}
      {panel && <EmployeeDetailPanel employeeId={panel} onClose={() => setPanel(null)} onChanged={() => void load()} />}
    </div>
  );
}
