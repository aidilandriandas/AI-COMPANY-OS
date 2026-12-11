import { useCallback, useEffect, useState } from "react";
import { MODE_LABELS, PolicyTable } from "../components/missions/PolicyTable";
import { AIProvidersCard } from "../components/settings/AIProviders";
import { Alert, Button, Card, formatDateTime } from "../components/ui";
import { api, ApiError } from "../services/api";
import { useAuthStore } from "../stores/authStore";
import { useKillSwitchStore } from "../stores/killSwitchStore";
import { useMissionStore } from "../stores/missionStore";
import type { EditableSetting, PolicyDecision, ReadOnlySetting, RiskLevel, SettingsView } from "../types/api";

const OUTCOME_LABELS = {
  allowed: "Diizinkan otomatis",
  requires_approval: "Butuh approval Manager",
  blocked: "Diblokir",
};

function GlobalKillSwitch() {
  const canToggle = useAuthStore((s) => s.can("kill_switch:toggle"));
  const { state, error: loadError, refresh, set } = useKillSwitchStore();
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  async function toggle(active: boolean) {
    if (active && !window.confirm("Aktifkan Kill Switch global? Semua tindakan R2–R5 di semua misi langsung dihentikan.")) return;
    if (!active && !window.confirm("Matikan Kill Switch global? Tindakan R2–R5 akan berjalan lagi sesuai policy.")) return;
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
    <Card title="Kill Switch Global">
      {loadError && <Alert>Status Kill Switch tidak diketahui: {loadError}</Alert>}
      {state && (
        <div className="space-y-3 text-sm" data-testid="global-kill-switch">
          <p className={state.active ? "font-medium text-rose-300" : "text-slate-300"} data-testid="kill-switch-state">
            {state.active ? "AKTIF" : "OFF"} — Kill Switch menghentikan {state.stopped_levels.join(", ")} (belanja API,
            publikasi, komunikasi eksternal, tindakan kritis) di semua misi dan membatalkan permintaan yang masih menunggu.
          </p>
          {state.active && (
            <p className="text-xs text-slate-400">
              {state.reason && <>Alasan: {state.reason}. </>}
              {state.changed_at && (
                <>
                  Oleh {state.changed_by ?? "?"} pada {formatDateTime(state.changed_at)}.
                </>
              )}
            </p>
          )}
          {state.env_forced && (
            <Alert tone="info">Dikunci ON oleh KILL_SWITCH=true di .env — ubah .env lalu restart backend untuk mematikannya.</Alert>
          )}
          {canToggle ? (
            <div className="flex flex-wrap gap-2">
              {!state.active && (
                <input
                  aria-label="Alasan Kill Switch"
                  placeholder="Alasan (wajib)"
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                  className="min-w-64 flex-1 rounded-lg border border-slate-700 bg-slate-950 px-2 py-1"
                />
              )}
              {state.active ? (
                <Button disabled={busy || state.env_forced} onClick={() => void toggle(false)} data-testid="kill-switch-off">
                  Matikan Kill Switch
                </Button>
              ) : (
                <Button
                  variant="danger"
                  disabled={busy || !reason.trim()}
                  onClick={() => void toggle(true)}
                  data-testid="kill-switch-on"
                >
                  Aktifkan Kill Switch
                </Button>
              )}
            </div>
          ) : (
            <p className="text-xs text-slate-500">Hanya Manager yang dapat mengubah Kill Switch.</p>
          )}
          {error && <Alert>{error}</Alert>}
        </div>
      )}
    </Card>
  );
}

function PolicySimulator() {
  const missions = useMissionStore((s) => s.missions);
  const [level, setLevel] = useState<RiskLevel>("R2");
  const [missionId, setMissionId] = useState("");
  const [result, setResult] = useState<PolicyDecision | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function run() {
    try {
      setResult(await api.policy.evaluate(level, missionId || null));
      setError(null);
    } catch (err) {
      setResult(null);
      setError(err instanceof Error ? err.message : "Simulasi gagal.");
    }
  }

  return (
    <Card title="Simulasi Policy">
      <p className="mb-2 text-xs text-slate-500">
        Cek keputusan Policy Engine untuk sebuah tindakan tanpa menjalankan atau mencatatnya.
      </p>
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <select
          aria-label="Tingkat risiko"
          value={level}
          onChange={(e) => setLevel(e.target.value as RiskLevel)}
          className="rounded-lg border border-slate-700 bg-slate-950 px-2 py-1"
        >
          {(["R0", "R1", "R2", "R3", "R4", "R5"] as RiskLevel[]).map((l) => (
            <option key={l}>{l}</option>
          ))}
        </select>
        <select
          aria-label="Misi simulasi"
          value={missionId}
          onChange={(e) => setMissionId(e.target.value)}
          className="rounded-lg border border-slate-700 bg-slate-950 px-2 py-1"
        >
          <option value="">Tanpa misi (global)</option>
          {missions.map((m) => (
            <option key={m.id} value={m.id}>
              {m.name}
            </option>
          ))}
        </select>
        <Button onClick={() => void run()} data-testid="simulate">
          Simulasikan
        </Button>
      </div>
      {error && (
        <div className="mt-2">
          <Alert>{error}</Alert>
        </div>
      )}
      {result && (
        <div className="mt-3 text-sm" data-testid="simulation-result">
          <div className="font-medium text-slate-200">
            {result.risk_level}: {OUTCOME_LABELS[result.outcome]}{" "}
            <span className="text-xs font-normal text-slate-500">(mode {MODE_LABELS[result.effective_mode]})</span>
          </div>
          <ul className="mt-1 list-disc pl-5 text-xs text-slate-400">
            {result.reasons.map((r) => (
              <li key={r}>{r}</li>
            ))}
          </ul>
        </div>
      )}
    </Card>
  );
}

function formatValue(value: unknown): string {
  if (value === true) return "true";
  if (value === false) return "false";
  if (value === null || value === undefined || value === "") return "—";
  return String(value);
}

function ReadOnlyList({ items }: { items: ReadOnlySetting[] }) {
  return (
    <dl className="divide-y divide-slate-800/70 text-sm">
      {items.map((item) => (
        <div key={item.key} className="flex flex-wrap items-start justify-between gap-3 py-2" data-testid={`setting-${item.key}`}>
          <dt>
            <div className="text-slate-300">
              {item.label}
              {item.locked && <span className="ml-2 rounded bg-slate-800 px-1.5 py-0.5 text-[10px] text-slate-400">terkunci</span>}
            </div>
            {item.note && <div className="text-xs text-slate-500">{item.note}</div>}
          </dt>
          <dd className="max-w-full break-all font-mono text-xs text-slate-200">{formatValue(item.value)}</dd>
        </div>
      ))}
    </dl>
  );
}

function EditableSettings({ view, onSaved }: { view: SettingsView; onSaved: (v: SettingsView) => void }) {
  const [draft, setDraft] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const valueOf = (item: EditableSetting) => draft[item.key] ?? (item.value === null ? "" : String(item.value));
  const changed = view.editable.filter((item) => draft[item.key] !== undefined && valueOf(item) !== (item.value === null ? "" : String(item.value)));

  async function save() {
    const values: Record<string, number | null> = {};
    for (const item of changed) {
      const raw = valueOf(item).trim().replace(",", ".");
      values[item.key] = raw === "" ? null : Number(raw);
    }
    setBusy(true);
    try {
      onSaved(await api.settings.update(values));
      setDraft({});
      setError(null);
      setNotice("Pengaturan disimpan.");
    } catch (err) {
      setNotice(null);
      setError(err instanceof ApiError ? err.message : "Gagal menyimpan.");
    } finally {
      setBusy(false);
    }
  }

  async function reset(item: EditableSetting) {
    setBusy(true);
    try {
      onSaved(await api.settings.update({}, [item.key]));
      setDraft((d) => {
        const { [item.key]: _removed, ...rest } = d;
        return rest;
      });
      setNotice(`${item.label} kembali ke nilai .env.`);
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Gagal mereset.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card title="Operasional & Anggaran">
      <div className="space-y-3">
        {view.editable.map((item) => (
          <div key={item.key} className="flex flex-wrap items-end justify-between gap-3" data-testid={`setting-${item.key}`}>
            <label className="min-w-0 flex-1 text-sm">
              <span className="block text-slate-300">{item.label}</span>
              <span className="block text-xs text-slate-500">
                {item.description} Sumber: {item.source === "database" ? `dashboard (nilai .env: ${formatValue(item.env_value)})` : ".env"}.
              </span>
              <input
                aria-label={item.label}
                inputMode="decimal"
                disabled={!item.can_edit || busy}
                value={valueOf(item)}
                placeholder={item.nullable ? "tanpa batas" : ""}
                onChange={(e) => setDraft({ ...draft, [item.key]: e.target.value })}
                className="mt-1 w-40 rounded-lg border border-slate-700 bg-slate-950 px-2 py-1 text-slate-100 disabled:opacity-60"
              />
              <span className="ml-2 text-xs text-slate-500">
                {item.minimum}–{item.maximum.toLocaleString("id-ID")}
              </span>
            </label>
            {item.can_edit && item.source === "database" && (
              <Button disabled={busy} onClick={() => void reset(item)}>
                Kembali ke .env
              </Button>
            )}
          </div>
        ))}
      </div>
      {error && (
        <div className="mt-3">
          <Alert>{error}</Alert>
        </div>
      )}
      {notice && (
        <div className="mt-3">
          <Alert tone="success">{notice}</Alert>
        </div>
      )}
      {view.editable.some((i) => i.can_edit) ? (
        <Button className="mt-3" variant="primary" disabled={busy || changed.length === 0} onClick={() => void save()} data-testid="save-settings">
          Simpan
        </Button>
      ) : (
        <p className="mt-3 text-xs text-slate-500">Anda hanya dapat melihat pengaturan ini.</p>
      )}
    </Card>
  );
}

export function SettingsPage() {
  const [view, setView] = useState<SettingsView | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(async () => {
    try {
      setView(await api.settings.get());
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Gagal memuat pengaturan.");
    }
  }, []);
  useEffect(() => {
    void load();
  }, [load]);

  return (
    <div className="space-y-4">
      {error && <Alert>{error}</Alert>}
      <GlobalKillSwitch />
      <AIProvidersCard />
      <Card title="Policy Engine — kebijakan global R0–R5">
        <p className="mb-3 text-xs text-slate-500">
          Override per misi diatur di Mission Center. AI Employee (termasuk AI CEO) tidak dapat mengubah policy atau
          memberi approval.
        </p>
        <PolicyTable missionId={null} />
      </Card>
      <PolicySimulator />
      {view && (
        <>
          <EditableSettings view={view} onSaved={setView} />
          <div className="grid gap-4 lg:grid-cols-2">
            <Card title="Aturan keamanan terkunci">
              <ReadOnlyList items={view.locked} />
            </Card>
            <Card title="Provider">
              <ReadOnlyList items={view.providers} />
              <p className="mt-2 text-xs text-slate-500">
                Kredensial provider hanya disimpan di backend (.env atau terenkripsi lewat kartu Provider AI) dan tidak
                pernah dikirim ke dashboard.
              </p>
            </Card>
          </div>
          <Card title="Lingkungan (diatur di .env, perlu restart)">
            <ReadOnlyList items={view.environment} />
          </Card>
        </>
      )}
    </div>
  );
}
