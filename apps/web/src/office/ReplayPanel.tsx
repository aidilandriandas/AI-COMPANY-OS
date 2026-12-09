import { useCallback, useEffect, useMemo, useState } from "react";
import { Avatar } from "../components/company/Avatar";
import { Alert, Button, Card, formatDateTime } from "../components/ui";
import { api, ApiError } from "../services/api";
import type { OfficeEmployee, OfficeEvent, ReplayView } from "../types/api";

const RANGES = [1, 6, 24, 72, 168];
const SPEEDS = [1, 4, 16];

/** Keadaan kantor pada posisi `cursor`: event terakhir tiap AI Employee sampai titik itu. */
export function stateAt(events: OfficeEvent[], cursor: number): Map<string, OfficeEvent> {
  const state = new Map<string, OfficeEvent>();
  for (let i = 0; i <= cursor && i < events.length; i += 1) {
    const e = events[i];
    if (e.employee_id) state.set(e.employee_id, e);
  }
  return state;
}

/** Replay / time-lapse: memutar ulang event kantor yang tercatat (bukan simulasi). */
export function ReplayPanel({ employees, missionId }: { employees: OfficeEmployee[]; missionId: string | null }) {
  const [hours, setHours] = useState(24);
  const [data, setData] = useState<ReplayView | null>(null);
  const [cursor, setCursor] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(4);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const view = await api.officeV3.replay(hours, missionId);
      setData(view);
      setCursor(0);
      setPlaying(false);
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Gagal memuat replay.");
    }
  }, [hours, missionId]);

  useEffect(() => {
    void load();
  }, [load]);

  const events = useMemo(() => data?.events ?? [], [data]);
  const last = Math.max(0, events.length - 1);

  useEffect(() => {
    if (!playing) return;
    const timer = setInterval(() => {
      setCursor((c) => {
        if (c >= last) {
          setPlaying(false);
          return c;
        }
        return c + 1;
      });
    }, 1000 / speed);
    return () => clearInterval(timer);
  }, [playing, speed, last]);

  const state = useMemo(() => stateAt(events, cursor), [events, cursor]);
  const people = new Map(employees.map((e) => [e.id, e]));
  const current = events[cursor];
  const recent = events.slice(Math.max(0, cursor - 9), cursor + 1).reverse();

  return (
    <Card
      title="Replay / Time-lapse"
      actions={
        <select
          aria-label="Rentang replay"
          value={hours}
          onChange={(e) => setHours(Number(e.target.value))}
          className="rounded border border-slate-700 bg-slate-950 px-2 py-1 text-sm"
        >
          {RANGES.map((h) => (
            <option key={h} value={h}>
              {h < 24 ? `${h} jam terakhir` : `${h / 24} hari terakhir`}
            </option>
          ))}
        </select>
      }
    >
      <div className="space-y-3" data-testid="replay-panel">
        <p className="text-xs text-slate-500">
          Diputar dari event log nyata (office_events), bukan simulasi.
          {data && ` ${data.total} event${data.truncated ? ` — ditampilkan ${events.length} pertama` : ""}.`}
        </p>
        {error && <Alert>{error}</Alert>}
        {data && events.length === 0 ? (
          <p className="text-sm text-slate-500" data-testid="replay-empty">
            Tidak ada event pada rentang ini.
          </p>
        ) : (
          <>
            <div className="flex flex-wrap items-center gap-2">
              <Button onClick={() => (cursor >= last ? (setCursor(0), setPlaying(true)) : setPlaying((p) => !p))} disabled={events.length === 0}>
                {playing ? "Jeda" : cursor >= last && events.length > 0 ? "Putar ulang" : "Putar"}
              </Button>
              <label className="flex items-center gap-1 text-xs text-slate-400">
                Kecepatan
                <select
                  aria-label="Kecepatan replay"
                  value={speed}
                  onChange={(e) => setSpeed(Number(e.target.value))}
                  className="rounded border border-slate-700 bg-slate-950 px-1 py-0.5"
                >
                  {SPEEDS.map((s) => (
                    <option key={s} value={s}>
                      {s} event/detik
                    </option>
                  ))}
                </select>
              </label>
              <span className="text-xs text-slate-400" data-testid="replay-clock">
                {current ? formatDateTime(current.created_at) : "—"} · event {events.length ? cursor + 1 : 0}/{events.length}
              </span>
            </div>
            <input
              type="range"
              aria-label="Posisi replay"
              min={0}
              max={last}
              value={cursor}
              onChange={(e) => {
                setPlaying(false);
                setCursor(Number(e.target.value));
              }}
              className="w-full accent-indigo-400"
              data-testid="replay-scrubber"
            />
            <div className="grid gap-4 lg:grid-cols-2">
              <section aria-label="Keadaan AI Employee">
                <h4 className="mb-1 text-sm font-medium text-slate-200">Keadaan AI Employee pada titik ini</h4>
                {state.size === 0 ? (
                  <p className="text-sm text-slate-500">Belum ada AI Employee yang beraktivitas.</p>
                ) : (
                  <ul className="space-y-1.5" data-testid="replay-state">
                    {[...state.entries()].map(([id, e]) => {
                      const who = people.get(id);
                      return (
                        <li key={id} className="flex items-start gap-2 text-sm">
                          <Avatar code={who?.code ?? id} status={who?.status ?? "idle"} executive={!!who?.executive_role} size={24} avatar={who?.avatar} />
                          <span className="min-w-0">
                            <span className="text-slate-200">{who?.name ?? e.actor_label}</span>{" "}
                            <span className="font-mono text-xs text-slate-500">{e.type}</span>
                            <span className="block truncate text-xs text-slate-400">{e.message}</span>
                          </span>
                        </li>
                      );
                    })}
                  </ul>
                )}
              </section>
              <section aria-label="Event terakhir">
                <h4 className="mb-1 text-sm font-medium text-slate-200">Event sampai titik ini</h4>
                <ol className="space-y-1 text-sm" data-testid="replay-events">
                  {recent.map((e, i) => (
                    <li key={e.id} className={i === 0 ? "text-slate-100" : "text-slate-400"} data-testid="replay-event">
                      <span className="font-mono text-xs text-slate-500">{new Date(e.created_at).toLocaleTimeString("id-ID")}</span>{" "}
                      {e.level !== "info" && <span className={e.level === "error" ? "text-rose-300" : "text-amber-300"}>[{e.level}] </span>}
                      {e.message}
                    </li>
                  ))}
                </ol>
              </section>
            </div>
          </>
        )}
      </div>
    </Card>
  );
}
