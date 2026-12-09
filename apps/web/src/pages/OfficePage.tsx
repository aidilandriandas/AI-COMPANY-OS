import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Avatar } from "../components/company/Avatar";
import { EmployeeDetailPanel } from "../components/company/EmployeeDetailPanel";
import { EMPLOYEE_STATUS_LABELS, EmployeeStatusBadge } from "../components/company/labels";
import { Alert, Button, Card, formatDateTime } from "../components/ui";
import { useAutoRefresh } from "../hooks/useAutoRefresh";
import { ActivityFeed, ProviderLabel, RealtimeBadge, RunStatusBadge, StepProgress } from "../components/orchestration/RunParts";
import { HandoffLayer, type Handoff } from "../office/HandoffLayer";
import { MeetingRoom } from "../office/MeetingRoom";
import { OfficeEditor } from "../office/OfficeEditor";
import { OfficeMap, bubbleText } from "../office/OfficeMap";
import { ReplayPanel } from "../office/ReplayPanel";
import { StandupPanel } from "../office/StandupPanel";
import { api, ApiError } from "../services/api";
import { useRealtime } from "../services/realtime";
import { useAuthStore } from "../stores/authStore";
import { useKillSwitchStore } from "../stores/killSwitchStore";
import { useMissionStore } from "../stores/missionStore";
import type { EmployeeStatus, OfficeEvent, OfficeView } from "../types/api";

const ONLINE_POLL_MS = 60_000; // cadangan saat real-time online
const FEED_LIMIT = 60;
const PREFS_KEY = "aicos.office.prefs";

interface OfficePrefs {
  fps: number;
  lowPower: boolean | null; // null = ikuti OFFICE_LOW_POWER_MODE dari server
}

function loadPrefs(): OfficePrefs {
  try {
    const raw = JSON.parse(localStorage.getItem(PREFS_KEY) ?? "{}") as Partial<OfficePrefs>;
    return { fps: typeof raw.fps === "number" ? raw.fps : 30, lowPower: typeof raw.lowPower === "boolean" ? raw.lowPower : null };
  } catch {
    return { fps: 30, lowPower: null };
  }
}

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

type OfficeTab = "map" | "list" | "meeting" | "standup" | "editor" | "replay";

const TABS: { key: OfficeTab; label: string; manage?: boolean }[] = [
  { key: "map", label: "Peta Kantor" },
  { key: "list", label: "Daftar" },
  { key: "meeting", label: "Ruang Rapat" },
  { key: "standup", label: "Daily Standup" },
  { key: "editor", label: "Office Editor", manage: true },
  { key: "replay", label: "Replay" },
];

export function OfficePage() {
  const selectedId = useMissionStore((s) => s.selectedId);
  const [view, setView] = useState<OfficeTab>("map");
  const canManage = useAuthStore((s) => s.can("missions:manage"));
  const [office, setOffice] = useState<OfficeView | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [panel, setPanel] = useState<string | null>(null);
  const [events, setEvents] = useState<OfficeEvent[]>([]);
  const [handoffs, setHandoffs] = useState<Handoff[]>([]);
  const [prefs, setPrefs] = useState<OfficePrefs>(loadPrefs);
  const mapRef = useRef<HTMLDivElement>(null);
  const reloadTimer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);

  const load = useCallback(() => {
    api
      .office(selectedId)
      .then((data) => {
        setOffice(data);
        setError(null);
      })
      .catch((err) => setError(err instanceof ApiError ? err.message : "Gagal memuat AI Office."));
  }, [selectedId]);

  const loadEvents = useCallback(() => {
    api
      .events({ mission_id: selectedId, limit: 40 })
      .then(setEvents)
      .catch(() => undefined);
  }, [selectedId]);

  useEffect(() => {
    loadEvents();
  }, [loadEvents]);

  /** Event datang beruntun saat agent bekerja: muat ulang snapshot sekali per 400 ms. */
  const scheduleReload = useCallback(() => {
    clearTimeout(reloadTimer.current);
    reloadTimer.current = setTimeout(load, 400);
  }, [load]);
  useEffect(() => () => clearTimeout(reloadTimer.current), []);

  const onEvent = useCallback(
    (event: OfficeEvent) => {
      if (selectedId && event.mission_id && event.mission_id !== selectedId) return;
      setEvents((list) => (list.some((e) => e.id === event.id) ? list : [event, ...list].slice(0, FEED_LIMIT)));
      if (event.type === "task.handoff") {
        const from = String(event.data.from_employee_id ?? "");
        const to = String(event.data.to_employee_id ?? "");
        if (from && to) setHandoffs((h) => [...h.slice(-20), { id: event.id, fromId: from, toId: to, label: event.message.replace(/^Handoff:\s*/, "") }]);
      }
      scheduleReload();
    },
    [selectedId, scheduleReload],
  );

  const realtime = useRealtime({
    path: office?.enabled && office.realtime ? office.realtime_path : null,
    onEvent,
    onReconnect: () => {
      load();
      loadEvents();
    },
  });

  // Polling hanya cadangan: cepat saat offline, jarang saat real-time online.
  useAutoRefresh(load, realtime.status === "online" ? ONLINE_POLL_MS : (office?.poll_seconds ?? 10) * 1000);

  const lowPower = prefs.lowPower ?? office?.low_power ?? false;
  const fps = Math.min(prefs.fps, office?.max_fps ?? 30);
  function updatePrefs(next: Partial<OfficePrefs>) {
    setPrefs((p) => {
      const merged = { ...p, ...next };
      localStorage.setItem(PREFS_KEY, JSON.stringify(merged));
      return merged;
    });
  }

  const everyone = useMemo(
    () => office?.floors.flatMap((f) => f.rooms.flatMap((r) => r.employees.map((e) => ({ ...e, floor: f.name, room: r.name })))) ?? [],
    [office],
  );
  const counts = everyone.reduce<Partial<Record<EmployeeStatus, number>>>((acc, e) => ({ ...acc, [e.status]: (acc[e.status] ?? 0) + 1 }), {});

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex gap-1" role="tablist" aria-label="Tampilan kantor">
            {TABS.filter((t) => !t.manage || canManage).map((t) => (
              <button
                key={t.key}
                type="button"
                role="tab"
                aria-selected={view === t.key}
                onClick={() => setView(t.key)}
                data-testid={`office-tab-${t.key}`}
                className={`rounded-lg px-3 py-1.5 text-sm ${view === t.key ? "bg-indigo-500/20 text-indigo-200" : "text-slate-400 hover:bg-slate-800"}`}
              >
                {t.label}
              </button>
            ))}
          </div>
          {office?.enabled && <RealtimeBadge status={realtime.status} attempts={realtime.attempts} pollSeconds={office.poll_seconds} />}
        </div>
        <div className="flex flex-wrap items-center gap-3 text-xs text-slate-400">
          <label className="flex items-center gap-1.5">
            <input type="checkbox" checked={lowPower} onChange={(e) => updatePrefs({ lowPower: e.target.checked })} />
            Low Power (tanpa animasi)
          </label>
          <label className="flex items-center gap-1.5">
            FPS
            <select
              aria-label="Batas FPS animasi"
              value={fps}
              disabled={lowPower}
              onChange={(e) => updatePrefs({ fps: Number(e.target.value) })}
              className="rounded border border-slate-700 bg-slate-950 px-1 py-0.5"
            >
              {[30, 15].filter((n) => n <= (office?.max_fps ?? 30)).map((n) => (
                <option key={n} value={n}>
                  {n}
                </option>
              ))}
            </select>
          </label>
          <Link to="/production" className="text-indigo-300 hover:underline">
            Production Monitor →
          </Link>
          <OfficeKillSwitch />
        </div>
      </div>

      {error && <Alert>{error}</Alert>}
      {office && !office.enabled && <Alert tone="info">AI Office dinonaktifkan (OFFICE_ENABLED=false). Gunakan Employee Center.</Alert>}

      {office?.enabled && view === "meeting" && <MeetingRoom employees={everyone} missionId={selectedId} canManage={canManage} />}
      {office?.enabled && view === "standup" && <StandupPanel missionId={selectedId} canManage={canManage} />}
      {office?.enabled && view === "editor" && canManage && <OfficeEditor floors={office.floors} onSaved={load} />}
      {office?.enabled && view === "replay" && <ReplayPanel employees={everyone} missionId={selectedId} />}

      {office?.enabled && (view === "map" || view === "list") && (
        <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_320px]">
          <div className="min-w-0 space-y-2">
            <p className="text-xs text-slate-500" data-testid="office-meta">
              {everyone.length} AI Employee ·{" "}
              {Object.entries(counts)
                .map(([s, n]) => `${n} ${EMPLOYEE_STATUS_LABELS[s as EmployeeStatus].toLowerCase()}`)
                .join(", ")}{" "}
              · status dari backend · snapshot {formatDateTime(office.generated_at)}
            </p>
            {view === "map" ? (
              <div className="relative" ref={mapRef}>
                <OfficeMap floors={office.floors} onSelect={setPanel} animate={!lowPower} />
                <HandoffLayer containerRef={mapRef} handoffs={handoffs} maxFps={fps} enabled={!lowPower} />
              </div>
            ) : (
              <Card title="Daftar AI Employee">
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-sm" data-testid="office-list">
                    <thead className="text-xs text-slate-500">
                      <tr>
                        <th className="py-1 pr-2 font-normal">Nama</th>
                        <th className="py-1 pr-2 font-normal">Lantai / Ruangan</th>
                        <th className="py-1 pr-2 font-normal">Status</th>
                        <th className="py-1 pr-2 font-normal">Sedang dikerjakan</th>
                        <th className="py-1 pr-2 font-normal">Provider</th>
                        <th className="py-1 font-normal">Terbuka</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-800/70">
                      {everyone.map((e) => (
                        <tr key={e.id} className="cursor-pointer hover:bg-slate-800/40" onClick={() => setPanel(e.id)}>
                          <td className="py-1.5 pr-2">
                            <span className="flex items-center gap-2">
                              <Avatar code={e.code} status={e.status} executive={!!e.executive_role} size={28} avatar={e.avatar} />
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
                            <span className="flex flex-col gap-1">
                              <EmployeeStatusBadge status={e.status} />
                              {e.run_status && <RunStatusBadge status={e.run_status} />}
                            </span>
                          </td>
                          <td className="py-1.5 pr-2 text-slate-300">
                            {bubbleText(e) ?? e.current_task ?? "—"}
                            {e.step_total > 0 && <StepProgress index={e.step_index} total={e.step_total} />}
                          </td>
                          <td className="py-1.5 pr-2">
                            <ProviderLabel provider={e.provider} model={e.model} mock={e.provider_mock} />
                          </td>
                          <td className="py-1.5 text-slate-400">{e.open_tasks}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </Card>
            )}
          </div>
          <aside className="space-y-2" aria-label="Activity Feed">
            <Card title="Activity Feed">
              <div className="max-h-[70vh] overflow-y-auto pr-1">
                <ActivityFeed events={events} emptyText="Belum ada aktivitas. Jalankan misi dari Production Monitor." />
              </div>
            </Card>
          </aside>
        </div>
      )}
      {panel && <EmployeeDetailPanel employeeId={panel} onClose={() => setPanel(null)} onChanged={load} liveEvents={events} />}
    </div>
  );
}
