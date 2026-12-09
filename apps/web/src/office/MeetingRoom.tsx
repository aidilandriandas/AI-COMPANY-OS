import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Avatar } from "../components/company/Avatar";
import { Alert, Button, Card, formatDateTime } from "../components/ui";
import { api, ApiError } from "../services/api";
import type { Meeting, MeetingConfig, MeetingDecision, OfficeEmployee } from "../types/api";

const POLL_MS = 2000;

const STATUS_LABEL: Record<Meeting["status"], string> = {
  running: "Berlangsung",
  completed: "Selesai",
  failed: "Gagal",
  cancelled: "Dibatalkan",
};

const STATUS_TONE: Record<Meeting["status"], string> = {
  running: "border-sky-500/40 bg-sky-500/10 text-sky-200",
  completed: "border-emerald-500/40 bg-emerald-500/10 text-emerald-200",
  failed: "border-rose-500/40 bg-rose-500/10 text-rose-200",
  cancelled: "border-slate-600 bg-slate-800 text-slate-300",
};

function MeetingBadge({ status }: { status: Meeting["status"] }) {
  return (
    <span className={`rounded-md border px-1.5 py-0.5 text-xs ${STATUS_TONE[status]}`} data-testid="meeting-status">
      {STATUS_LABEL[status]}
    </span>
  );
}

function DecisionRow({ decision }: { decision: MeetingDecision }) {
  const risky = decision.status !== "recorded";
  return (
    <li className="flex flex-wrap items-start gap-2 text-sm" data-testid="meeting-decision">
      <span
        className={`rounded border px-1.5 py-0.5 font-mono text-xs ${risky ? "border-amber-500/50 text-amber-200" : "border-slate-600 text-slate-300"}`}
      >
        {decision.risk_level}
      </span>
      <span className="min-w-0 flex-1 text-slate-200">{decision.text}</span>
      {decision.status === "waiting_approval" && (
        <Link to="/approvals" className="text-xs text-amber-300 hover:underline">
          Menunggu approval Manager →
        </Link>
      )}
      {decision.status === "blocked" && <span className="text-xs text-rose-300">Diblokir Policy Engine</span>}
      {decision.status === "recorded" && <span className="text-xs text-slate-500">Dicatat</span>}
    </li>
  );
}

function MeetingDetail({ meeting, canManage, onCancel }: { meeting: Meeting; canManage: boolean; onCancel: () => void }) {
  const rounds = useMemo(() => {
    const groups = new Map<number, NonNullable<Meeting["turns"]>>();
    for (const turn of meeting.turns ?? []) groups.set(turn.round, [...(groups.get(turn.round) ?? []), turn]);
    return [...groups.entries()].sort((a, b) => a[0] - b[0]);
  }, [meeting.turns]);
  const byId = new Map(meeting.participants.map((p) => [p.id, p]));
  return (
    <div className="space-y-3" data-testid="meeting-detail">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="text-base font-medium text-slate-100">{meeting.agenda}</h3>
        <MeetingBadge status={meeting.status} />
        {meeting.status === "running" && canManage && (
          <Button variant="danger" onClick={onCancel}>
            Batalkan rapat
          </Button>
        )}
      </div>
      <p className="text-xs text-slate-400">
        Dipanggil {meeting.called_by_label} · ronde {meeting.rounds_done}/{meeting.max_rounds} · {meeting.tokens} token
        {meeting.participants.some((p) => p.mock) && (
          <>
            {" "}
            ·{" "}
            <span className="rounded border border-amber-500/60 px-1 font-semibold text-amber-300" data-testid="meeting-mock">
              MOCK
            </span>{" "}
            teks tiruan dari provider MOCK
          </>
        )}
      </p>
      {meeting.last_error && <Alert tone={meeting.status === "failed" ? "error" : "info"}>{meeting.last_error}</Alert>}
      <div className="flex flex-wrap gap-2">
        {meeting.participants.map((p) => (
          <span key={p.id} className="flex items-center gap-1.5 rounded-lg border border-slate-800 px-2 py-1 text-xs text-slate-300">
            <Avatar code={p.code} status="meeting" size={22} />
            {p.name}
            <span className="text-slate-500">{p.title}</span>
          </span>
        ))}
      </div>
      <ol className="space-y-3" data-testid="meeting-transcript">
        {rounds.map(([round, turns]) => (
          <li key={round}>
            <p className="mb-1 text-xs font-medium text-slate-500">{round > meeting.max_rounds ? "Ringkasan moderator" : `Ronde ${round}`}</p>
            <ul className="space-y-1.5">
              {turns.map((t, i) => {
                const who = t.employee_id ? byId.get(t.employee_id) : undefined;
                return (
                  <li key={`${round}-${i}`} className="flex gap-2 text-sm" data-testid="meeting-turn">
                    <Avatar code={who?.code ?? t.speaker} status="meeting" size={26} />
                    <div className="min-w-0">
                      <p className="text-xs text-slate-400">
                        {t.speaker} · {t.provider}/{t.model}
                      </p>
                      <p className="whitespace-pre-line text-slate-200">{t.text}</p>
                    </div>
                  </li>
                );
              })}
            </ul>
          </li>
        ))}
        {meeting.status === "running" && <li className="text-sm text-slate-500">Menunggu giliran berikutnya…</li>}
      </ol>
      {meeting.status === "completed" && (
        <div className="space-y-2 border-t border-slate-800 pt-3">
          <h4 className="text-sm font-medium text-slate-200">Keputusan</h4>
          {meeting.decisions.length === 0 ? (
            <p className="text-sm text-slate-500">Tidak ada keputusan.</p>
          ) : (
            <ul className="space-y-1.5">
              {meeting.decisions.map((d, i) => (
                <DecisionRow key={i} decision={d} />
              ))}
            </ul>
          )}
          <p className="text-xs text-slate-500">Keputusan R3–R5 tidak dijalankan otomatis — diajukan ke Approval Center.</p>
          <div className="flex flex-wrap gap-3 text-sm">
            {meeting.minutes_path && (
              <Link to={`/brain?path=${encodeURIComponent(meeting.minutes_path)}`} className="text-indigo-300 hover:underline" data-testid="minutes-link">
                Notulen di Brain →
              </Link>
            )}
            {meeting.decisions_path && (
              <Link to={`/brain?path=${encodeURIComponent(meeting.decisions_path)}`} className="text-indigo-300 hover:underline">
                Catatan keputusan →
              </Link>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

/** Meeting Room: Manager memanggil AI Employee, agent bicara bergiliran, notulen & keputusan masuk Brain. */
export function MeetingRoom({
  employees,
  missionId,
  canManage,
}: {
  employees: OfficeEmployee[];
  missionId: string | null;
  canManage: boolean;
}) {
  const [config, setConfig] = useState<MeetingConfig | null>(null);
  const [meetings, setMeetings] = useState<Meeting[]>([]);
  const [active, setActive] = useState<Meeting | null>(null);
  const [agenda, setAgenda] = useState("");
  const [picked, setPicked] = useState<string[]>([]);
  const [rounds, setRounds] = useState(2);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      setMeetings(await api.officeV3.meetings(missionId));
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Gagal memuat rapat.");
    }
  }, [missionId]);

  useEffect(() => {
    void load();
    api.officeV3
      .meetingConfig()
      .then((c) => {
        setConfig(c);
        setRounds((r) => Math.min(r, c.max_rounds));
      })
      .catch(() => undefined);
  }, [load]);

  // Rapat yang berlangsung dipantau sampai selesai.
  useEffect(() => {
    if (!active || active.status !== "running") return;
    const timer = setInterval(() => {
      api.officeV3
        .meeting(active.id)
        .then((m) => {
          setActive(m);
          if (m.status !== "running") void load();
        })
        .catch(() => undefined);
    }, POLL_MS);
    return () => clearInterval(timer);
  }, [active, load]);

  const candidates = employees.filter((e) => e.status !== "disabled" && (missionId ? e.mission_id === missionId || e.executive_role : true));
  const max = config?.max_participants ?? 8;
  const min = config?.min_participants ?? 2;

  function toggle(id: string) {
    setPicked((list) => (list.includes(id) ? list.filter((x) => x !== id) : list.length >= max ? list : [...list, id]));
  }

  async function start() {
    setBusy(true);
    try {
      const meeting = await api.officeV3.startMeeting({ agenda: agenda.trim(), participant_ids: picked, mission_id: missionId, max_rounds: rounds });
      setActive(meeting);
      setAgenda("");
      setPicked([]);
      setError(null);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Gagal memulai rapat.");
    } finally {
      setBusy(false);
    }
  }

  async function open(id: string) {
    try {
      setActive(await api.officeV3.meeting(id));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Gagal membuka rapat.");
    }
  }

  async function cancel() {
    if (!active || !window.confirm("Batalkan rapat ini? Giliran yang belum berjalan tidak dijalankan.")) return;
    try {
      setActive(await api.officeV3.cancelMeeting(active.id));
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Gagal membatalkan rapat.");
    }
  }

  return (
    <div className="grid gap-4 xl:grid-cols-[360px_minmax(0,1fr)]" data-testid="meeting-room">
      <div className="space-y-4">
        {canManage && (
          <Card title="Panggil rapat">
            <div className="space-y-3">
              <label className="block text-sm">
                <span className="text-slate-400">Agenda</span>
                <textarea
                  aria-label="Agenda rapat"
                  value={agenda}
                  onChange={(e) => setAgenda(e.target.value)}
                  rows={2}
                  maxLength={1000}
                  className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-2 py-1.5 text-sm"
                  placeholder="Misal: Rencana konten minggu depan"
                />
              </label>
              <fieldset>
                <legend className="text-sm text-slate-400">
                  Peserta ({picked.length}/{max}, minimal {min}) — yang pertama dipilih menjadi moderator
                </legend>
                <div className="mt-1 max-h-56 space-y-1 overflow-y-auto pr-1" data-testid="meeting-candidates">
                  {candidates.length === 0 && <p className="text-sm text-slate-500">Belum ada AI Employee aktif.</p>}
                  {candidates.map((e) => (
                    <label key={e.id} className="flex items-center gap-2 text-sm text-slate-300">
                      <input
                        type="checkbox"
                        checked={picked.includes(e.id)}
                        disabled={e.status === "meeting" || (!picked.includes(e.id) && picked.length >= max)}
                        onChange={() => toggle(e.id)}
                        aria-label={`Undang ${e.name}`}
                      />
                      <Avatar code={e.code} status={e.status} executive={!!e.executive_role} size={22} avatar={e.avatar} />
                      <span className="min-w-0 truncate">
                        {e.name} <span className="text-slate-500">· {e.title}</span>
                      </span>
                      {picked[0] === e.id && <span className="text-xs text-indigo-300">moderator</span>}
                      {e.status === "meeting" && <span className="text-xs text-slate-500">sedang rapat</span>}
                    </label>
                  ))}
                </div>
              </fieldset>
              <label className="flex items-center gap-2 text-sm text-slate-400">
                Ronde
                <select
                  aria-label="Jumlah ronde"
                  value={rounds}
                  onChange={(e) => setRounds(Number(e.target.value))}
                  className="rounded border border-slate-700 bg-slate-950 px-1 py-0.5"
                >
                  {Array.from({ length: config?.max_rounds ?? 6 }, (_, i) => i + 1).map((n) => (
                    <option key={n} value={n}>
                      {n}
                    </option>
                  ))}
                </select>
                <span className="text-xs text-slate-500">maks {config?.max_rounds ?? "…"} (OFFICE_MEETING_MAX_ROUNDS)</span>
              </label>
              <Button variant="primary" disabled={busy || agenda.trim().length < 5 || picked.length < min} onClick={() => void start()}>
                Mulai rapat
              </Button>
              <p className="text-xs text-slate-500">Budget Engine dicek sebelum setiap giliran; Kill Switch menghentikan rapat.</p>
            </div>
          </Card>
        )}
        <Card title="Riwayat rapat">
          {meetings.length === 0 ? (
            <p className="text-sm text-slate-500" data-testid="meeting-empty">
              Belum ada rapat.
            </p>
          ) : (
            <ul className="divide-y divide-slate-800/70" data-testid="meeting-list">
              {meetings.map((m) => (
                <li key={m.id}>
                  <button
                    type="button"
                    onClick={() => void open(m.id)}
                    className={`w-full py-2 text-left text-sm hover:bg-slate-800/40 ${active?.id === m.id ? "text-indigo-200" : "text-slate-200"}`}
                    data-testid="meeting-item"
                  >
                    <span className="flex items-center justify-between gap-2">
                      <span className="truncate">{m.agenda}</span>
                      <MeetingBadge status={m.status} />
                    </span>
                    <span className="text-xs text-slate-500">
                      {m.participants.length} peserta · {formatDateTime(m.created_at)}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
      <Card title="Ruang rapat">
        {error && <Alert>{error}</Alert>}
        {active ? (
          <MeetingDetail meeting={active} canManage={canManage} onCancel={() => void cancel()} />
        ) : (
          <p className="text-sm text-slate-500">Pilih rapat dari riwayat{canManage ? " atau panggil rapat baru" : ""}.</p>
        )}
      </Card>
    </div>
  );
}
