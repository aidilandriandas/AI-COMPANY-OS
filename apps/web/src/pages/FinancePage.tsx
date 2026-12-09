import { useCallback, useEffect, useState } from "react";
import { BreakdownBars, DailyBarChart, LimitMeter, type BreakdownItem } from "../components/charts/Charts";
import { Alert, Button, Card, formatDateTime } from "../components/ui";
import { useAutoRefresh } from "../hooks/useAutoRefresh";
import { api, ApiError } from "../services/api";
import { useAuthStore } from "../stores/authStore";
import { useMissionStore } from "../stores/missionStore";
import type { CostBreakdownRow, CostRecordRow, EmployeeBudget, FinancePeriod, FinanceReport } from "../types/api";

type Metric = "cost" | "tokens";

const PERIODS: Record<FinancePeriod, string> = { daily: "Hari ini", monthly: "Bulan ini", all: "Semua" };

const KIND_LABELS: Record<string, string> = {
  llm: "LLM",
  embedding: "Embedding",
  tts: "Suara (TTS)",
  image: "Gambar",
  video: "Video",
  render: "Render",
  search: "Pencarian",
  deploy: "Deploy",
  publish: "Publikasi",
  other: "Lainnya",
};

export function formatUsd(value: number): string {
  if (value === 0) return "$0";
  if (Math.abs(value) < 0.01) return `$${value.toFixed(4)}`;
  return `$${value.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

export function formatTokens(value: number): string {
  if (value >= 1_000_000) return `${(value / 1_000_000).toFixed(1)} jt`;
  if (value >= 10_000) return `${(value / 1000).toFixed(0)} rb`;
  return value.toLocaleString("id-ID");
}

function errorText(err: unknown, fallback: string): string {
  return err instanceof ApiError ? err.message : fallback;
}

function toItems(rows: CostBreakdownRow[], metric: Metric, labels?: Record<string, string>): BreakdownItem[] {
  return rows.map((r) => ({
    key: r.key,
    label: labels?.[r.label] ?? r.label,
    value: metric === "cost" ? r.cost : r.tokens,
    mock: r.mock,
    hint: `${r.calls} panggilan · ${formatTokens(r.tokens)} token · ${formatUsd(r.cost)}`,
  }));
}

/** Input angka opsional: kosong = tanpa batas. */
function parseLimit(text: string): number | null | "invalid" {
  const trimmed = text.trim().replace(",", ".");
  if (!trimmed) return null;
  const value = Number(trimmed);
  if (!Number.isFinite(value) || value < 0) return "invalid";
  return value;
}

function LimitInput({ label, value, onChange, testId }: { label: string; value: string; onChange: (v: string) => void; testId: string }) {
  return (
    <label className="block space-y-1 text-xs text-slate-400">
      <span>{label}</span>
      <input
        className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2 py-1.5 text-sm text-slate-100 outline-none focus:border-indigo-400"
        inputMode="decimal"
        placeholder="tanpa batas"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        data-testid={testId}
      />
    </label>
  );
}

const str = (v: number | null | undefined) => (v === null || v === undefined ? "" : String(v));

function LimitsForm({
  title,
  fields,
  initial,
  onSave,
  testId,
}: {
  title: string;
  fields: { key: string; label: string }[];
  initial: Record<string, number | null>;
  onSave: (values: Record<string, number | null>) => Promise<void>;
  testId: string;
}) {
  const [values, setValues] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ tone: "error" | "success"; text: string } | null>(null);
  const initialKey = JSON.stringify(initial);
  useEffect(() => {
    const parsed = JSON.parse(initialKey) as Record<string, number | null>;
    setValues(Object.fromEntries(Object.entries(parsed).map(([k, v]) => [k, str(v)])));
  }, [initialKey]);

  async function save() {
    const parsed: Record<string, number | null> = {};
    for (const f of fields) {
      const v = parseLimit(values[f.key] ?? "");
      if (v === "invalid") {
        setMessage({ tone: "error", text: `${f.label}: masukkan angka ≥ 0 atau kosongkan.` });
        return;
      }
      parsed[f.key] = v;
    }
    setBusy(true);
    setMessage(null);
    try {
      await onSave(parsed);
      setMessage({ tone: "success", text: "Batas anggaran disimpan (tercatat di Audit Log)." });
    } catch (err) {
      setMessage({ tone: "error", text: errorText(err, "Gagal menyimpan batas.") });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-2" data-testid={testId}>
      <div className="text-sm font-medium text-slate-200">{title}</div>
      <div className="grid gap-2 sm:grid-cols-3">
        {fields.map((f) => (
          <LimitInput
            key={f.key}
            label={f.label}
            value={values[f.key] ?? ""}
            onChange={(v) => setValues((s) => ({ ...s, [f.key]: v }))}
            testId={`${testId}-${f.key}`}
          />
        ))}
      </div>
      <div className="flex items-center gap-2">
        <Button variant="primary" onClick={() => void save()} disabled={busy} data-testid={`${testId}-save`}>
          {busy ? "Menyimpan…" : "Simpan batas"}
        </Button>
      </div>
      {message && <Alert tone={message.tone}>{message.text}</Alert>}
    </div>
  );
}

function EmployeeRow({ row, canManage, onSaved }: { row: EmployeeBudget; canManage: boolean; onSaved: () => void }) {
  const [editing, setEditing] = useState(false);
  return (
    <>
      <tr className="border-t border-slate-800 text-slate-200" data-testid="employee-budget-row">
        <td className="px-2 py-1.5">
          <div>{row.name}</div>
          <div className="text-[11px] text-slate-500">
            {row.title} · {row.provider}
            {row.mock && <span className="ml-1 rounded border border-amber-500/60 px-1 text-[10px] text-amber-300">MOCK</span>}
          </div>
        </td>
        <td className="px-2 py-1.5 text-right tabular-nums">
          {formatUsd(row.spent_today)} / {row.budget_daily === null ? "∞" : formatUsd(row.budget_daily)}
        </td>
        <td className="px-2 py-1.5 text-right tabular-nums">
          {formatUsd(row.spent_month)} / {row.budget_monthly === null ? "∞" : formatUsd(row.budget_monthly)}
        </td>
        <td className="px-2 py-1.5 text-right">
          {canManage && (
            <button className="text-xs text-indigo-300 hover:underline" onClick={() => setEditing((v) => !v)} aria-label={`Ubah batas ${row.name}`}>
              {editing ? "Tutup" : "Ubah"}
            </button>
          )}
        </td>
      </tr>
      {editing && (
        <tr className="border-t border-slate-800">
          <td colSpan={4} className="px-2 py-2">
            <LimitsForm
              title={`Batas ${row.name}`}
              testId="employee-limits"
              fields={[
                { key: "daily", label: "Harian (USD)" },
                { key: "monthly", label: "Bulanan (USD)" },
              ]}
              initial={{ daily: row.budget_daily, monthly: row.budget_monthly }}
              onSave={async (v) => {
                await api.finance.setEmployee(row.id, { daily: v.daily, monthly: v.monthly });
                onSaved();
              }}
            />
          </td>
        </tr>
      )}
    </>
  );
}

function RecordsTable({ records }: { records: CostRecordRow[] }) {
  if (records.length === 0) return <p className="text-xs text-slate-500">Belum ada catatan pemakaian.</p>;
  return (
    <div className="max-h-96 overflow-auto rounded border border-slate-800">
      <table className="w-full text-xs" data-testid="cost-records">
        <thead className="sticky top-0 bg-slate-900 text-slate-400">
          <tr>
            <th className="px-2 py-1 text-left font-normal">Waktu</th>
            <th className="px-2 py-1 text-left font-normal">Jenis</th>
            <th className="px-2 py-1 text-left font-normal">Provider / model</th>
            <th className="px-2 py-1 text-left font-normal">Untuk</th>
            <th className="px-2 py-1 text-right font-normal">Pemakaian</th>
            <th className="px-2 py-1 text-right font-normal">Biaya</th>
          </tr>
        </thead>
        <tbody>
          {records.map((r) => (
            <tr key={r.id} className="border-t border-slate-800 text-slate-200" data-testid="cost-record">
              <td className="whitespace-nowrap px-2 py-1">{formatDateTime(r.created_at)}</td>
              <td className="px-2 py-1">{KIND_LABELS[r.kind] ?? r.kind}</td>
              <td className="px-2 py-1">
                {r.provider}
                {r.model ? ` / ${r.model}` : ""}
                {r.is_mock && <span className="ml-1 rounded border border-amber-500/60 px-1 text-[10px] text-amber-300">MOCK</span>}
              </td>
              <td className="px-2 py-1">
                {r.employee || "—"}
                {r.purpose ? <span className="text-slate-500"> · {r.purpose}</span> : null}
              </td>
              <td className="whitespace-nowrap px-2 py-1 text-right tabular-nums">
                {r.input_tokens + r.output_tokens > 0
                  ? `${formatTokens(r.input_tokens + r.output_tokens)} token`
                  : `${r.units.toLocaleString("id-ID")} ${r.unit_label}`}
              </td>
              <td className="px-2 py-1 text-right tabular-nums">{formatUsd(r.cost)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function FinancePage() {
  const { missions, selectedId } = useMissionStore();
  const canManage = useAuthStore((s) => s.can("budget:manage"));
  const [period, setPeriod] = useState<FinancePeriod>("monthly");
  const [metric, setMetric] = useState<Metric>("tokens");
  const [report, setReport] = useState<FinanceReport | null>(null);
  const [records, setRecords] = useState<CostRecordRow[]>([]);
  const [employees, setEmployees] = useState<EmployeeBudget[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [showAll, setShowAll] = useState(false);
  const [query, setQuery] = useState("");
  const mission = missions.find((m) => m.id === selectedId) ?? null;

  const load = useCallback(async () => {
    try {
      const [rep, recs, emps] = await Promise.all([
        api.finance.report(period, selectedId),
        api.finance.records(selectedId, 50),
        api.finance.employees(selectedId),
      ]);
      setReport(rep);
      setRecords(recs);
      setEmployees(emps);
      setError(null);
    } catch (err) {
      setError(errorText(err, "Gagal memuat laporan biaya."));
    }
  }, [period, selectedId]);

  useEffect(() => {
    void load();
  }, [load]);
  useAutoRefresh(load, 30_000);

  // Yang punya pemakaian atau batas tampil lebih dulu; sisanya disembunyikan sampai diminta.
  const ranked = [...employees]
    .filter((e) => !query.trim() || `${e.name} ${e.title}`.toLowerCase().includes(query.trim().toLowerCase()))
    .sort((a, b) => {
      const weight = (e: EmployeeBudget) => (e.budget_daily !== null || e.budget_monthly !== null ? 1 : 0);
      return b.spent_month - a.spent_month || weight(b) - weight(a) || a.name.localeCompare(b.name);
    });
  const visibleEmployees = showAll ? ranked : ranked.slice(0, 10);
  const fmt = metric === "cost" ? formatUsd : formatTokens;
  const metricLabel = metric === "cost" ? "Biaya (USD)" : "Token";

  return (
    <div className="space-y-4" data-testid="finance-page">
      <div className="flex flex-wrap items-center gap-2">
        <div className="flex rounded-lg border border-slate-700 p-0.5" role="group" aria-label="Periode">
          {(Object.keys(PERIODS) as FinancePeriod[]).map((p) => (
            <button
              key={p}
              className={`rounded-md px-3 py-1 text-sm ${period === p ? "bg-indigo-500/20 text-indigo-200" : "text-slate-400 hover:text-slate-200"}`}
              aria-pressed={period === p}
              onClick={() => setPeriod(p)}
            >
              {PERIODS[p]}
            </button>
          ))}
        </div>
        <div className="flex rounded-lg border border-slate-700 p-0.5" role="group" aria-label="Ukuran">
          {(["tokens", "cost"] as Metric[]).map((m) => (
            <button
              key={m}
              className={`rounded-md px-3 py-1 text-sm ${metric === m ? "bg-indigo-500/20 text-indigo-200" : "text-slate-400 hover:text-slate-200"}`}
              aria-pressed={metric === m}
              onClick={() => setMetric(m)}
              data-testid={`metric-${m}`}
            >
              {m === "cost" ? "Biaya" : "Token"}
            </button>
          ))}
        </div>
        <span className="text-xs text-slate-500">{mission ? `Misi: ${mission.name}` : "Semua misi"}</span>
      </div>

      {error && <Alert>{error}</Alert>}
      {report && (
        <>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4" data-testid="finance-totals">
            <Stat label="Total biaya" value={formatUsd(report.total_cost)} sub={PERIODS[report.period]} testId="total-cost" />
            <Stat label="Panggilan tercatat" value={report.calls.toLocaleString("id-ID")} sub={`${report.mock_calls} MOCK / lokal`} testId="total-calls" />
            <Stat label="Token input" value={formatTokens(report.input_tokens)} sub="perkiraan untuk MOCK" />
            <Stat label="Token output" value={formatTokens(report.output_tokens)} sub="perkiraan untuk MOCK" />
          </div>
          <Alert tone="info">
            <span data-testid="finance-note">{report.note}</span> Panggilan berbayar ditahan otomatis sebelum batas terlampaui — tidak ada panggilan
            API berbayar diam-diam.
          </Alert>

          <Card title={`Pemakaian harian — ${metricLabel}`}>
            <DailyBarChart
              data={report.series.map((d) => ({ day: d.day, value: metric === "cost" ? d.cost : d.tokens }))}
              label={metricLabel}
              format={fmt}
            />
          </Card>

          <div className="grid gap-4 lg:grid-cols-2">
            <Card title="Batas anggaran aktif">
              {report.limits.length === 0 ? (
                <p className="text-xs text-slate-500" data-testid="no-limits">
                  Belum ada batas anggaran. Semua pemakaian saat ini MOCK/lokal (gratis); tetapkan batas sebelum memakai provider berbayar.
                </p>
              ) : (
                <div className="space-y-3" data-testid="limit-list">
                  {report.limits.map((l) => (
                    <LimitMeter key={`${l.scope}-${l.label}-${l.period}`} label={l.label} spent={l.spent} limit={l.limit} format={formatUsd} />
                  ))}
                </div>
              )}
            </Card>
            <Card title="Ubah batas">
              {canManage ? (
                <div className="space-y-5">
                  <LimitsForm
                    title="Batas global perusahaan"
                    testId="global-limits"
                    fields={[
                      { key: "daily", label: "Harian (USD)" },
                      { key: "monthly", label: "Bulanan (USD)" },
                      { key: "output", label: "Per output (USD)" },
                    ]}
                    initial={report.global_limits}
                    onSave={async (v) => {
                      await api.finance.setGlobal({ daily: v.daily, monthly: v.monthly, output: v.output });
                      await load();
                    }}
                  />
                  {mission && (
                    <LimitsForm
                      title={`Batas misi: ${mission.name}`}
                      testId="mission-limits"
                      fields={[
                        { key: "daily", label: "Harian (USD)" },
                        { key: "monthly", label: "Bulanan (USD)" },
                        { key: "total", label: "Total misi (USD)" },
                      ]}
                      initial={{ daily: mission.budget_daily, monthly: mission.budget_monthly, total: mission.budget_total }}
                      onSave={async (v) => {
                        await api.finance.setMission(mission.id, { daily: v.daily, monthly: v.monthly, total: v.total });
                        await Promise.all([load(), useMissionStore.getState().load()]);
                      }}
                    />
                  )}
                  {!mission && <p className="text-xs text-slate-500">Pilih satu misi di Mission Switcher untuk mengubah batas misi.</p>}
                </div>
              ) : (
                <p className="text-xs text-slate-500">Hanya peran dengan izin budget:manage (Manager) yang dapat mengubah batas.</p>
              )}
            </Card>
          </div>

          <div className="grid gap-4 lg:grid-cols-2">
            <Card title={`Per misi — ${metricLabel}`}>
              <BreakdownBars items={toItems(report.by_mission, metric)} format={fmt} testId="by-mission" />
            </Card>
            <Card title={`Per AI Employee — ${metricLabel}`}>
              <BreakdownBars items={toItems(report.by_employee, metric).slice(0, 12)} format={fmt} testId="by-employee" />
            </Card>
            <Card title={`Per jenis pemakaian — ${metricLabel}`}>
              <BreakdownBars items={toItems(report.by_kind, metric, KIND_LABELS)} format={fmt} testId="by-kind" />
            </Card>
            <Card title={`Per provider — ${metricLabel}`}>
              <BreakdownBars items={toItems(report.by_provider, metric)} format={fmt} testId="by-provider" />
            </Card>
          </div>
          <Card title={`Per output (video / situs) — ${metricLabel}`}>
            <BreakdownBars
              items={toItems(report.by_output, metric).slice(0, 12)}
              format={fmt}
              testId="by-output"
              empty="Belum ada biaya yang terkait ke output tertentu."
            />
          </Card>
        </>
      )}

      <Card title="Batas per AI Employee">
        {employees.length === 0 ? (
          <p className="text-xs text-slate-500">Belum ada AI Employee.</p>
        ) : (
          <div className="space-y-2 overflow-x-auto">
            <input
              className="w-full max-w-xs rounded-lg border border-slate-700 bg-slate-950 px-2 py-1.5 text-sm text-slate-100 outline-none focus:border-indigo-400"
              placeholder="Cari AI Employee…"
              aria-label="Cari AI Employee"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
            <table className="w-full text-sm" data-testid="employee-budgets">
              <thead className="text-xs text-slate-400">
                <tr>
                  <th className="px-2 py-1 text-left font-normal">AI Employee</th>
                  <th className="px-2 py-1 text-right font-normal">Hari ini / batas</th>
                  <th className="px-2 py-1 text-right font-normal">Bulan ini / batas</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {visibleEmployees.map((e) => (
                  <EmployeeRow key={e.id} row={e} canManage={canManage} onSaved={() => void load()} />
                ))}
              </tbody>
            </table>
            {ranked.length > 10 && (
              <button className="text-xs text-indigo-300 hover:underline" onClick={() => setShowAll((v) => !v)} data-testid="employees-toggle">
                {showAll ? "Tampilkan 10 teratas" : `Tampilkan semua (${ranked.length})`}
              </button>
            )}
          </div>
        )}
      </Card>

      <Card title="Catatan pemakaian terbaru">
        <RecordsTable records={records} />
      </Card>
    </div>
  );
}

function Stat({ label, value, sub, testId }: { label: string; value: string; sub?: string; testId?: string }) {
  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-4">
      <div className="text-xs text-slate-400">{label}</div>
      <div className="mt-1 text-2xl font-semibold tabular-nums text-slate-100" data-testid={testId}>
        {value}
      </div>
      {sub && <div className="text-xs text-slate-500">{sub}</div>}
    </div>
  );
}
