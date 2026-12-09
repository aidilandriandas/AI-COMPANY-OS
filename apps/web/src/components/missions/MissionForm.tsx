import { useState, type FormEvent } from "react";
import type { KpiInput, KpiPeriod, Mission, MissionInput, MissionTemplate } from "../../types/api";
import { Alert, Button, Field } from "../ui";

const PERIODS: { value: KpiPeriod; label: string }[] = [
  { value: "daily", label: "per hari" },
  { value: "weekly", label: "per minggu" },
  { value: "monthly", label: "per bulan" },
  { value: "total", label: "total" },
];

function toNumberOrNull(value: string): number | null {
  if (value.trim() === "") return null;
  const n = Number(value.replace(",", "."));
  return Number.isFinite(n) ? n : null;
}

interface Props {
  templates?: MissionTemplate[];
  initial?: Mission;
  submitLabel: string;
  onSubmit: (input: MissionInput, templateKey: string | null) => Promise<void>;
  onCancel: () => void;
}

/** Form buat/ubah misi. Template hanya mengisi nilai awal; semua bisa diubah Manager. */
export function MissionForm({ templates, initial, submitLabel, onSubmit, onCancel }: Props) {
  const [templateKey, setTemplateKey] = useState<string | null>(initial ? initial.template_key : null);
  const [name, setName] = useState(initial?.name ?? "");
  const [goal, setGoal] = useState(initial?.goal ?? "");
  const [kpis, setKpis] = useState<KpiInput[]>(
    initial?.kpis.map(({ name, target_value, unit, period }) => ({ name, target_value, unit, period: period as KpiPeriod })) ?? [],
  );
  const [budgets, setBudgets] = useState({
    daily: initial?.budget_daily?.toString() ?? "",
    monthly: initial?.budget_monthly?.toString() ?? "",
    total: initial?.budget_total?.toString() ?? "",
  });
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  function pickTemplate(template: MissionTemplate) {
    setTemplateKey(template.key);
    if (!name.trim() && template.key !== "blank") setName(template.name);
    if (!goal.trim()) setGoal(template.goal_template);
    if (kpis.length === 0) setKpis(template.default_kpis.map((k) => ({ ...k })));
  }

  function updateKpi(index: number, patch: Partial<KpiInput>) {
    setKpis(kpis.map((k, i) => (i === index ? { ...k, ...patch } : k)));
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (templates && !templateKey) {
      setError("Pilih template (atau Blank Mission).");
      return;
    }
    if (goal.includes("<") && goal.includes(">")) {
      setError("Ganti bagian <…> pada tujuan dengan isi yang sebenarnya.");
      return;
    }
    setSaving(true);
    setError(null);
    try {
      await onSubmit(
        {
          name,
          goal,
          kpis: kpis.filter((k) => k.name.trim() !== ""),
          budget_daily: toNumberOrNull(budgets.daily),
          budget_monthly: toNumberOrNull(budgets.monthly),
          budget_total: toNumberOrNull(budgets.total),
        },
        templateKey,
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Gagal menyimpan misi.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <form onSubmit={submit} className="space-y-4" aria-label="Form misi">
      {templates && (
        <fieldset>
          <legend className="mb-2 text-sm text-slate-400">Template</legend>
          <div className="grid gap-2 sm:grid-cols-2">
            {templates.map((t) => (
              <button
                type="button"
                key={t.key}
                data-testid={`template-${t.key}`}
                aria-pressed={templateKey === t.key}
                onClick={() => pickTemplate(t)}
                className={`rounded-lg border p-3 text-left text-sm ${
                  templateKey === t.key ? "border-indigo-400 bg-indigo-500/10" : "border-slate-700 hover:bg-slate-800/60"
                }`}
              >
                <div className="font-medium text-slate-200">{t.name}</div>
                <div className="mt-0.5 text-xs text-slate-400">{t.description}</div>
              </button>
            ))}
          </div>
          <p className="mt-2 text-xs text-slate-500">
            Mission Builder (AI CEO menyusun rencana, departemen &amp; agent) hadir di Phase 5. Sekarang misi dibuat
            langsung oleh Manager.
          </p>
        </fieldset>
      )}
      <Field label="Nama misi" value={name} onChange={(e) => setName(e.target.value)} required maxLength={128} />
      <label className="block text-sm">
        <span className="mb-1 block text-slate-400">Tujuan (bahasa natural)</span>
        <textarea
          value={goal}
          onChange={(e) => setGoal(e.target.value)}
          required
          maxLength={4000}
          rows={3}
          className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-slate-100 outline-none focus:border-indigo-400"
        />
      </label>

      <fieldset>
        <legend className="mb-2 text-sm text-slate-400">KPI / target terukur</legend>
        <div className="space-y-2">
          {kpis.map((kpi, index) => (
            <div key={index} className="flex flex-wrap items-center gap-2" data-testid="kpi-row">
              <input
                aria-label="Nama KPI"
                placeholder="Nama KPI"
                value={kpi.name}
                onChange={(e) => updateKpi(index, { name: e.target.value })}
                className="min-w-40 flex-1 rounded-lg border border-slate-700 bg-slate-950 px-2 py-1 text-sm"
              />
              <input
                aria-label="Target"
                type="number"
                min={0}
                step="any"
                value={kpi.target_value}
                onChange={(e) => updateKpi(index, { target_value: Number(e.target.value) })}
                className="w-24 rounded-lg border border-slate-700 bg-slate-950 px-2 py-1 text-sm"
              />
              <input
                aria-label="Satuan"
                placeholder="satuan"
                value={kpi.unit}
                onChange={(e) => updateKpi(index, { unit: e.target.value })}
                className="w-24 rounded-lg border border-slate-700 bg-slate-950 px-2 py-1 text-sm"
              />
              <select
                aria-label="Periode"
                value={kpi.period}
                onChange={(e) => updateKpi(index, { period: e.target.value as KpiPeriod })}
                className="rounded-lg border border-slate-700 bg-slate-950 px-2 py-1 text-sm"
              >
                {PERIODS.map((p) => (
                  <option key={p.value} value={p.value}>
                    {p.label}
                  </option>
                ))}
              </select>
              <Button variant="danger" onClick={() => setKpis(kpis.filter((_, i) => i !== index))} aria-label="Hapus KPI">
                ✕
              </Button>
            </div>
          ))}
        </div>
        <Button
          className="mt-2"
          onClick={() => setKpis([...kpis, { name: "", target_value: 1, unit: "", period: "total" }])}
          disabled={kpis.length >= 20}
        >
          + KPI
        </Button>
      </fieldset>

      <fieldset>
        <legend className="mb-2 text-sm text-slate-400">Anggaran (USD, kosong = tanpa batas)</legend>
        <div className="grid gap-2 sm:grid-cols-3">
          <Field label="Harian" inputMode="decimal" value={budgets.daily} onChange={(e) => setBudgets({ ...budgets, daily: e.target.value })} />
          <Field label="Bulanan" inputMode="decimal" value={budgets.monthly} onChange={(e) => setBudgets({ ...budgets, monthly: e.target.value })} />
          <Field label="Total" inputMode="decimal" value={budgets.total} onChange={(e) => setBudgets({ ...budgets, total: e.target.value })} />
        </div>
        <p className="mt-1 text-xs text-slate-500">Pencatatan biaya &amp; penghentian otomatis saat budget habis: Budget Engine (Phase 10).</p>
      </fieldset>

      {error && <Alert>{error}</Alert>}
      <div className="flex gap-2">
        <Button type="submit" variant="primary" disabled={saving}>
          {saving ? "Menyimpan…" : submitLabel}
        </Button>
        <Button onClick={onCancel} disabled={saving}>
          Batal
        </Button>
      </div>
    </form>
  );
}
