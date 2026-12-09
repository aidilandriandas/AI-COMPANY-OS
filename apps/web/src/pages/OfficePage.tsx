import { useCallback, useState } from "react";
import { Avatar } from "../components/company/Avatar";
import { EmployeeDetailPanel } from "../components/company/EmployeeDetailPanel";
import { EMPLOYEE_STATUS_LABELS, EmployeeStatusBadge } from "../components/company/labels";
import { Alert, Button, Card, formatDateTime } from "../components/ui";
import { useAutoRefresh } from "../hooks/useAutoRefresh";
import { OfficeMap } from "../office/OfficeMap";
import { api, ApiError } from "../services/api";
import { useAuthStore } from "../stores/authStore";
import { useKillSwitchStore } from "../stores/killSwitchStore";
import { useMissionStore } from "../stores/missionStore";
import type { EmployeeStatus, OfficeView } from "../types/api";

const POLL_MS = 10_000;

function OfficeKillSwitch() {
  const canToggle = useAuthStore((s) => s.can("kill_switch:toggle"));
  const { state, set } = useKillSwitchStore();
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (!canToggle || !state) return null;

  async function toggle(active: boolean) {
    const question = active
      ? "Aktifkan Kill Switch GLOBAL? Semua tindakan R2–R5 di semua misi dihentikan dan permintaan yang menunggu dibatalkan."
      : "Matikan Kill Switch global? Tindakan R2–R5 akan kembali mengikuti Policy Engine.";
    if (!window.confirm(question)) return;
    setBusy(true);
    try {
      set(await api.killSwitch.set(active, reason));
      setReason("");
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Gagal mengubah Kill Switch.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-wrap items-center gap-2" data-testid="office-kill-switch">
      {state.active ? (
        !state.env_forced && (
          <Button disabled={busy} onClick={() => void toggle(false)}>
            Matikan Kill Switch
          </Button>
        )
      ) : (
        <>
          <input
            aria-label="Alasan Kill Switch"
            placeholder="Alasan Kill Switch"
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            className="w-48 rounded-lg border border-slate-700 bg-slate-950 px-2 py-1 text-sm"
          />
          <Button variant="danger" disabled={busy || !reason.trim()} onClick={() => void toggle(true)}>
            ■ Kill Switch
          </Button>
        </>
      )}
      {error && <Alert>{error}</Alert>}
    </div>
  );
}

export function OfficePage() {
  const selectedId = useMissionStore((s) => s.selectedId);
  const [view, setView] = useState<"map" | "list">("map");
  const [office, setOffice] = useState<OfficeView | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [panel, setPanel] = useState<string | null>(null);

  const load = useCallback(() => {
    api
      .office(selectedId)
      .then((data) => {
        setOffice(data);
        setError(null);
      })
      .catch((err) => setError(err instanceof ApiError ? err.message : "Gagal memuat AI Office."));
  }, [selectedId]);

  useAutoRefresh(load, POLL_MS);

  const everyone = office?.floors.flatMap((f) => f.rooms.flatMap((r) => r.employees.map((e) => ({ ...e, floor: f.name, room: r.name })))) ?? [];
  const counts = everyone.reduce<Partial<Record<EmployeeStatus, number>>>((acc, e) => ({ ...acc, [e.status]: (acc[e.status] ?? 0) + 1 }), {});

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex gap-1" role="tablist" aria-label="Tampilan kantor">
          {(["map", "list"] as const).map((v) => (
            <button
              key={v}
              type="button"
              role="tab"
              aria-selected={view === v}
              onClick={() => setView(v)}
              className={`rounded-lg px-3 py-1.5 text-sm ${view === v ? "bg-indigo-500/20 text-indigo-200" : "text-slate-400 hover:bg-slate-800"}`}
            >
              {v === "map" ? "Peta Kantor" : "Daftar"}
            </button>
          ))}
        </div>
        <OfficeKillSwitch />
      </div>

      {error && <Alert>{error}</Alert>}
      {office && !office.enabled && <Alert tone="info">AI Office dinonaktifkan (OFFICE_ENABLED=false). Gunakan Employee Center.</Alert>}

      {office?.enabled && (
        <>
          <p className="text-xs text-slate-500" data-testid="office-meta">
            {everyone.length} AI Employee ·{" "}
            {Object.entries(counts)
              .map(([s, n]) => `${n} ${EMPLOYEE_STATUS_LABELS[s as EmployeeStatus].toLowerCase()}`)
              .join(", ")}{" "}
            · status dari backend, diperbarui tiap {office.poll_seconds} detik (real-time Phase 6) · {formatDateTime(office.generated_at)}
          </p>
          {view === "map" ? (
            <OfficeMap floors={office.floors} onSelect={setPanel} />
          ) : (
            <Card title="Daftar AI Employee">
              <div className="overflow-x-auto">
                <table className="w-full text-left text-sm" data-testid="office-list">
                  <thead className="text-xs text-slate-500">
                    <tr>
                      <th className="py-1 pr-2 font-normal">Nama</th>
                      <th className="py-1 pr-2 font-normal">Lantai / Ruangan</th>
                      <th className="py-1 pr-2 font-normal">Status</th>
                      <th className="py-1 pr-2 font-normal">Tugas saat ini</th>
                      <th className="py-1 font-normal">Terbuka</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/70">
                    {everyone.map((e) => (
                      <tr key={e.id} className="cursor-pointer hover:bg-slate-800/40" onClick={() => setPanel(e.id)}>
                        <td className="py-1.5 pr-2">
                          <span className="flex items-center gap-2">
                            <Avatar code={e.code} status={e.status} executive={!!e.executive_role} size={28} />
                            <button type="button" className="text-left text-slate-200 hover:underline" onClick={() => setPanel(e.id)}>
                              {e.name}
                              <span className="block text-xs text-slate-500">{e.title}</span>
                            </button>
                          </span>
                        </td>
                        <td className="py-1.5 pr-2 text-slate-400">
                          {e.floor} / {e.room}
                        </td>
                        <td className="py-1.5 pr-2">
                          <EmployeeStatusBadge status={e.status} />
                        </td>
                        <td className="py-1.5 pr-2 text-slate-300">{e.current_task ?? "—"}</td>
                        <td className="py-1.5 text-slate-400">{e.open_tasks}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Card>
          )}
        </>
      )}
      {panel && <EmployeeDetailPanel employeeId={panel} onClose={() => setPanel(null)} onChanged={load} />}
    </div>
  );
}
