import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { MissionPlanPanel } from "../components/company/MissionPlanPanel";
import { TaskBoard } from "../components/company/TaskBoard";
import { ActionQueue } from "../components/missions/ActionQueue";
import { KpiProgress, formatNumber } from "../components/missions/Charts";
import { MissionForm } from "../components/missions/MissionForm";
import { PolicyTable } from "../components/missions/PolicyTable";
import { KillSwitchBadge, StatusBadge } from "../components/missions/StatusBadge";
import { Alert, Button, Card, formatDateTime } from "../components/ui";
import { api, ApiError } from "../services/api";
import { useAuthStore } from "../stores/authStore";
import { useMissionStore } from "../stores/missionStore";
import type { Mission, MissionAction, MissionTemplate } from "../types/api";

const ACTION_LABELS: Record<MissionAction, string> = {
  start: "Jalankan",
  pause: "Jeda",
  complete: "Tandai Selesai",
  archive: "Arsipkan",
};

const CONFIRM: Partial<Record<MissionAction, string>> = {
  complete: "Tandai misi ini selesai?",
  archive: "Arsipkan misi ini? Misi yang diarsipkan tidak dapat diubah lagi.",
};

function money(value: number | null, currency: string) {
  return value === null ? "tanpa batas" : `${formatNumber(value)} ${currency}`;
}

function MissionKillSwitch({ mission, onChange }: { mission: Mission; onChange: (m: Mission) => void }) {
  const canToggle = useAuthStore((s) => s.can("kill_switch:toggle"));
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function toggle(active: boolean) {
    if (!active && !window.confirm("Matikan Kill Switch misi ini? Tindakan R2–R5 akan diizinkan lagi sesuai policy.")) return;
    setBusy(true);
    try {
      onChange(await api.missions.killSwitch(mission.id, active, reason));
      setReason("");
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Gagal mengubah Kill Switch.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div data-testid="mission-kill-switch" className="space-y-2 text-sm">
      {mission.kill_switch ? (
        <p className="text-rose-300">
          AKTIF — tindakan R2–R5 misi ini dihentikan.{mission.kill_switch_reason && ` Alasan: ${mission.kill_switch_reason}`}
        </p>
      ) : (
        <p className="text-slate-400">OFF — tindakan mengikuti Policy Engine.</p>
      )}
      {canToggle && mission.status !== "archived" && (
        <div className="flex flex-wrap gap-2">
          {!mission.kill_switch && (
            <input
              aria-label="Alasan Kill Switch misi"
              placeholder="Alasan (wajib)"
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              className="min-w-48 flex-1 rounded-lg border border-slate-700 bg-slate-950 px-2 py-1"
            />
          )}
          {mission.kill_switch ? (
            <Button disabled={busy} onClick={() => void toggle(false)}>
              Matikan Kill Switch misi
            </Button>
          ) : (
            <Button variant="danger" disabled={busy || !reason.trim()} onClick={() => void toggle(true)}>
              Aktifkan Kill Switch misi
            </Button>
          )}
        </div>
      )}
      {error && <Alert>{error}</Alert>}
    </div>
  );
}

function MissionDetail({ mission, onChange }: { mission: Mission; onChange: (m: Mission) => void }) {
  const can = useAuthStore((s) => s.can);
  const canManage = can("missions:manage");
  const [editing, setEditing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [queueKey, setQueueKey] = useState(0);

  async function act(action: MissionAction) {
    if (CONFIRM[action] && !window.confirm(CONFIRM[action])) return;
    setBusy(true);
    try {
      onChange(await api.missions.changeStatus(mission.id, action));
      setError(null);
      setQueueKey((k) => k + 1);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Gagal mengubah status.");
    } finally {
      setBusy(false);
    }
  }

  if (editing) {
    return (
      <Card title={`Ubah misi: ${mission.name}`}>
        <MissionForm
          initial={mission}
          submitLabel="Simpan perubahan"
          onCancel={() => setEditing(false)}
          onSubmit={async (input) => {
            onChange(await api.missions.update(mission.id, input));
            setEditing(false);
          }}
        />
      </Card>
    );
  }

  return (
    <div className="space-y-4" data-testid="mission-detail">
      <Card>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="text-lg font-semibold text-slate-100">{mission.name}</h2>
            <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-slate-500">
              <StatusBadge status={mission.status} />
              {mission.kill_switch && <KillSwitchBadge />}
              <span>{mission.template_name ?? "Tanpa template"}</span>
              <span>· slug {mission.slug}</span>
            </div>
          </div>
          {canManage && (
            <div className="flex flex-wrap gap-2">
              {mission.allowed_actions.map((action) => (
                <Button
                  key={action}
                  data-testid={`mission-action-${action}`}
                  variant={action === "start" ? "primary" : action === "archive" ? "danger" : "default"}
                  disabled={busy}
                  onClick={() => void act(action)}
                >
                  {action === "start" && mission.status === "paused" ? "Lanjutkan" : ACTION_LABELS[action]}
                </Button>
              ))}
              {mission.status !== "archived" && (
                <Button disabled={busy} onClick={() => setEditing(true)}>
                  Ubah
                </Button>
              )}
            </div>
          )}
        </div>
        {error && (
          <div className="mt-3">
            <Alert>{error}</Alert>
          </div>
        )}
        <p className="mt-3 whitespace-pre-wrap text-sm text-slate-300">{mission.goal}</p>
        {mission.status === "running" && (
          <p className="mt-2 text-xs text-slate-500">
            Status “Berjalan” menandai misi aktif. Hasil tiap tugas ada di <b>Production Monitor</b> (klik nama tugas) dan catatan
            Brain misi ini. Video sungguhan hanya dibuat oleh misi template <b>Content Factory</b> lewat Content &amp; Assets ›
            Buat video baru.
          </p>
        )}
        <dl className="mt-3 grid grid-cols-2 gap-y-1 text-sm sm:grid-cols-4">
          <dt className="text-slate-500">Dibuat</dt>
          <dd className="text-slate-300">{formatDateTime(mission.created_at)}</dd>
          <dt className="text-slate-500">Mulai</dt>
          <dd className="text-slate-300">{formatDateTime(mission.started_at)}</dd>
          <dt className="text-slate-500">Catatan Brain</dt>
          <dd className="col-span-3 sm:col-span-3">
            <Link className="text-indigo-300 hover:underline" to={`/brain?path=${encodeURIComponent(mission.brain_path)}`}>
              {mission.brain_path}
            </Link>
          </dd>
        </dl>
      </Card>

      <MissionPlanPanel
        mission={mission}
        onMissionChange={(m) => {
          onChange(m);
          setQueueKey((k) => k + 1);
        }}
      />

      <TaskBoard mission={mission} refreshKey={queueKey} />

      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="KPI">
          {mission.kpis.length === 0 ? (
            <p className="text-sm text-slate-500">Belum ada KPI.</p>
          ) : (
            <div className="divide-y divide-slate-800/70">
              {mission.kpis.map((kpi) => (
                <KpiProgress key={kpi.id} kpi={kpi} />
              ))}
            </div>
          )}
        </Card>
        <Card title="Anggaran">
          <dl className="grid grid-cols-2 gap-y-1 text-sm">
            <dt className="text-slate-500">Harian</dt>
            <dd className="text-right text-slate-300">{money(mission.budget_daily, mission.currency)}</dd>
            <dt className="text-slate-500">Bulanan</dt>
            <dd className="text-right text-slate-300">{money(mission.budget_monthly, mission.currency)}</dd>
            <dt className="text-slate-500">Total</dt>
            <dd className="text-right text-slate-300">{money(mission.budget_total, mission.currency)}</dd>
          </dl>
          <p className="mt-2 text-xs text-slate-500">Pemakaian biaya dicatat mulai Phase 10 (Budget Engine).</p>
        </Card>
      </div>

      <Card title="Kill Switch misi">
        <MissionKillSwitch mission={mission} onChange={onChange} />
      </Card>

      {can("settings:read") && (
        <Card title="Policy otonomi misi">
          <PolicyTable missionId={mission.id} readOnly={mission.status === "archived"} />
        </Card>
      )}

      <ActionQueue missionId={mission.id} refreshKey={queueKey} />
    </div>
  );
}

export function MissionsPage() {
  const canManage = useAuthStore((s) => s.can("missions:manage"));
  const { missions, selectedId, select, upsert, load, loaded, error } = useMissionStore();
  const [templates, setTemplates] = useState<MissionTemplate[] | null>(null);
  const [creating, setCreating] = useState(false);
  const [showArchived, setShowArchived] = useState(false);
  const [archived, setArchived] = useState<Mission[]>([]);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    void load();
    api.missions
      .templates()
      .then(setTemplates)
      .catch(() => setTemplates([]));
  }, [load]);

  useEffect(() => {
    if (!showArchived) return;
    api.missions
      .list(true)
      .then((all) => setArchived(all.filter((m) => m.status === "archived")))
      .catch(() => setArchived([]));
  }, [showArchived, missions]);

  const archivedSelected = archived.find((m) => m.id === selectedId);
  const selected = missions.find((m) => m.id === selectedId) ?? archivedSelected ?? null;

  function onChange(mission: Mission) {
    upsert(mission);
    if (mission.status === "archived") {
      setArchived((list) => [mission, ...list.filter((m) => m.id !== mission.id)]);
      setNotice(`Misi “${mission.name}” diarsipkan.`);
    }
  }

  return (
    <div className="grid gap-4 xl:grid-cols-[320px_1fr]">
      <aside className="space-y-3">
        {canManage && (
          <Button variant="primary" className="w-full" data-testid="new-mission" onClick={() => setCreating(true)}>
            + Misi Baru
          </Button>
        )}
        {error && <Alert>{error}</Alert>}
        {loaded && missions.length === 0 && <p className="text-sm text-slate-500">Belum ada misi aktif.</p>}
        <ul className="space-y-2" aria-label="Daftar misi">
          {[...missions, ...(showArchived ? archived : [])].map((m) => (
            <li key={m.id}>
              <button
                type="button"
                data-testid="mission-item"
                aria-current={m.id === selectedId}
                onClick={() => {
                  setCreating(false);
                  setNotice(null);
                  select(m.id);
                }}
                className={`w-full rounded-lg border p-3 text-left ${
                  m.id === selectedId ? "border-indigo-400 bg-indigo-500/10" : "border-slate-800 hover:bg-slate-800/50"
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="truncate text-sm font-medium text-slate-200">{m.name}</span>
                  <StatusBadge status={m.status} />
                </div>
                <div className="mt-1 flex items-center gap-2 text-xs text-slate-500">
                  <span>{m.template_name ?? "Tanpa template"}</span>
                  {m.pending_requests > 0 && <span className="text-amber-300">· {m.pending_requests} menunggu</span>}
                  {m.kill_switch && <KillSwitchBadge />}
                </div>
              </button>
            </li>
          ))}
        </ul>
        <label className="flex items-center gap-2 text-xs text-slate-400">
          <input type="checkbox" checked={showArchived} onChange={(e) => setShowArchived(e.target.checked)} />
          Tampilkan misi yang diarsipkan
        </label>
      </aside>

      <section className="min-w-0 space-y-3">
        {notice && <Alert tone="success">{notice}</Alert>}
        {creating ? (
          <Card title="Misi Baru">
            {templates === null ? (
              <p className="text-sm text-slate-500">Memuat template…</p>
            ) : (
              <MissionForm
                templates={templates}
                submitLabel="Buat misi"
                onCancel={() => setCreating(false)}
                onSubmit={async (input, templateKey) => {
                  const mission = await api.missions.create({ ...input, template_key: templateKey });
                  upsert(mission);
                  select(mission.id);
                  setCreating(false);
                  setNotice(
                    mission.brain_note === "existing"
                      ? `Misi dibuat. Catatan Brain ${mission.brain_path} sudah ada sebelumnya dan tidak ditimpa.`
                      : `Misi dibuat sebagai Draft. Catatan Brain: ${mission.brain_path}`,
                  );
                }}
              />
            )}
          </Card>
        ) : selected ? (
          <MissionDetail key={selected.id} mission={selected} onChange={onChange} />
        ) : (
          <Card>
            <p className="text-sm text-slate-400">
              Pilih misi dari daftar atau Mission Switcher di atas{canManage ? ", atau buat misi baru" : ""}.
            </p>
          </Card>
        )}
      </section>
    </div>
  );
}
