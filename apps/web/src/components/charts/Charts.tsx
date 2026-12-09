import { useState } from "react";

/**
 * Grafik SVG ringan tanpa pustaka chart. Satu seri = satu warna (biru, slot kategori 1 mode gelap);
 * teks memakai warna teks (slate), bukan warna seri. Setiap grafik punya tooltip hover dan tampilan tabel.
 */
export const SERIES_1 = "#338ced";

export interface DailyPoint {
  day: string;
  value: number;
}

function niceMax(value: number): number {
  if (value <= 0) return 1;
  const exp = 10 ** Math.floor(Math.log10(value));
  for (const step of [1, 2, 2.5, 5, 10]) {
    if (value <= step * exp) return step * exp;
  }
  return 10 * exp;
}

/** Path bar vertikal dengan ujung data membulat 4px dan dasar rata di baseline. */
function barPath(x: number, y: number, w: number, h: number): string {
  const r = Math.min(4, w / 2, h);
  return `M${x},${y + h}V${y + r}Q${x},${y} ${x + r},${y}H${x + w - r}Q${x + w},${y} ${x + w},${y + r}V${y + h}Z`;
}

function shortDay(iso: string): string {
  const [, m, d] = iso.split("-");
  return `${Number(d)}/${Number(m)}`;
}

export function DailyBarChart({
  data,
  label,
  format,
  testId = "daily-chart",
  range = "30 hari terakhir",
}: {
  data: DailyPoint[];
  label: string;
  format: (value: number) => string;
  testId?: string;
  range?: string;
}) {
  const [hover, setHover] = useState<number | null>(null);
  const [asTable, setAsTable] = useState(false);
  const width = 720;
  const height = 200;
  const pad = { top: 12, right: 8, bottom: 24, left: 56 };
  const plotW = width - pad.left - pad.right;
  const plotH = height - pad.top - pad.bottom;
  const max = niceMax(Math.max(0, ...data.map((d) => d.value)));
  const slot = data.length ? plotW / data.length : plotW;
  const barW = Math.max(1, slot - 2); // jarak 2px antar bar
  const ticks = [0, max / 2, max];
  const empty = data.every((d) => d.value === 0);
  const point = hover !== null ? data[hover] : null;

  return (
    <div className="space-y-2" data-testid={testId}>
      <div className="flex items-center justify-between text-xs text-slate-400">
        <span>{label} — {range}</span>
        <button className="text-indigo-300 hover:underline" onClick={() => setAsTable((v) => !v)} data-testid={`${testId}-toggle`}>
          {asTable ? "Tampilkan grafik" : "Tampilkan tabel"}
        </button>
      </div>
      {asTable ? (
        <div className="max-h-56 overflow-y-auto rounded border border-slate-800">
          <table className="w-full text-xs" data-testid={`${testId}-table`}>
            <thead className="sticky top-0 bg-slate-900 text-slate-400">
              <tr>
                <th className="px-2 py-1 text-left font-normal">Tanggal</th>
                <th className="px-2 py-1 text-right font-normal">{label}</th>
              </tr>
            </thead>
            <tbody>
              {data.map((d) => (
                <tr key={d.day} className="border-t border-slate-800 text-slate-200">
                  <td className="px-2 py-1">{d.day}</td>
                  <td className="px-2 py-1 text-right tabular-nums">{format(d.value)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="relative">
          <svg viewBox={`0 0 ${width} ${height}`} className="w-full" role="img" aria-label={`${label} per hari, ${range}`}>
            {ticks.map((t) => {
              const y = pad.top + plotH - (t / max) * plotH;
              return (
                <g key={t}>
                  <line x1={pad.left} x2={width - pad.right} y1={y} y2={y} stroke="#334155" strokeWidth={t === 0 ? 1 : 0.5} strokeDasharray={t === 0 ? undefined : "3 3"} />
                  <text x={pad.left - 6} y={y + 3} textAnchor="end" fontSize="10" fill="#94a3b8">
                    {format(t)}
                  </text>
                </g>
              );
            })}
            {data.map((d, i) => {
              const h = (d.value / max) * plotH;
              const x = pad.left + i * slot + 1;
              const y = pad.top + plotH - h;
              return (
                <g key={d.day}>
                  {h > 0 && <path d={barPath(x, y, barW, h)} fill={SERIES_1} opacity={hover === null || hover === i ? 1 : 0.55} />}
                  {(data.length - 1 - i) % Math.max(1, Math.ceil(data.length / 5)) === 0 && (
                    <text x={x + barW / 2} y={height - 8} textAnchor="middle" fontSize="10" fill="#94a3b8">
                      {shortDay(d.day)}
                    </text>
                  )}
                  <rect
                    x={pad.left + i * slot}
                    y={pad.top}
                    width={slot}
                    height={plotH}
                    fill="transparent"
                    onMouseEnter={() => setHover(i)}
                    onMouseLeave={() => setHover(null)}
                    data-testid={`${testId}-bar`}
                  />
                </g>
              );
            })}
          </svg>
          {empty && <p className="pointer-events-none absolute inset-0 flex items-center justify-center text-xs text-slate-500">Belum ada pemakaian tercatat.</p>}
          {point && hover !== null && (
            <div
              className="pointer-events-none absolute top-0 z-10 -translate-x-1/2 whitespace-nowrap rounded border border-slate-700 bg-slate-950 px-2 py-1 text-xs text-slate-200 shadow"
              style={{ left: `${Math.min(92, Math.max(8, ((pad.left + hover * slot + slot / 2) / width) * 100))}%` }}
              role="tooltip"
            >
              <div className="text-slate-400">{point.day}</div>
              <div className="tabular-nums">{format(point.value)}</div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

export interface BreakdownItem {
  key: string;
  label: string;
  value: number;
  mock?: boolean;
  hint?: string;
}

/** Bar horizontal terurut (satu seri, tanpa legenda) dengan nilai berlabel langsung. */
export function BreakdownBars({
  items,
  format,
  empty = "Belum ada data.",
  testId,
}: {
  items: BreakdownItem[];
  format: (value: number) => string;
  empty?: string;
  testId?: string;
}) {
  const max = Math.max(0, ...items.map((i) => i.value));
  if (items.length === 0) return <p className="text-xs text-slate-500" data-testid={testId}>{empty}</p>;
  return (
    <ul className="space-y-2" data-testid={testId}>
      {items.map((item) => (
        <li key={item.key || item.label} className="space-y-1" title={item.hint ?? `${item.label}: ${format(item.value)}`}>
          <div className="flex items-baseline justify-between gap-2 text-xs">
            <span className="truncate text-slate-200">
              {item.label}
              {item.mock && <span className="ml-1 rounded border border-amber-500/60 px-1 text-[10px] text-amber-300">MOCK</span>}
            </span>
            <span className="shrink-0 tabular-nums text-slate-400">{format(item.value)}</span>
          </div>
          <div className="h-2 w-full rounded bg-slate-800/60">
            {item.value > 0 && max > 0 && (
              <div className="h-2 rounded-r" style={{ width: `${Math.max(1, (item.value / max) * 100)}%`, background: SERIES_1 }} />
            )}
          </div>
        </li>
      ))}
    </ul>
  );
}

/** Meter pemakaian batas anggaran. Status warna dipasangkan dengan teks (bukan warna saja). */
export function LimitMeter({ label, spent, limit, format }: { label: string; spent: number; limit: number; format: (v: number) => string }) {
  const ratio = limit > 0 ? spent / limit : spent > 0 ? 1 : 0;
  const pct = Math.min(100, ratio * 100);
  const state = ratio >= 1 ? { text: "Habis", color: "#dc3c3d" } : ratio >= 0.8 ? { text: "Hampir habis", color: "#fbb315" } : { text: "Aman", color: SERIES_1 };
  return (
    <div className="space-y-1" data-testid="limit-meter">
      <div className="flex items-baseline justify-between gap-2 text-xs">
        <span className="text-slate-200">{label}</span>
        <span className="tabular-nums text-slate-400">
          {format(spent)} / {format(limit)} · <span data-testid="limit-state">{state.text}</span>
        </span>
      </div>
      <div className="h-2 w-full rounded bg-slate-800/60" role="meter" aria-valuemin={0} aria-valuemax={limit} aria-valuenow={spent} aria-label={label}>
        {pct > 0 && <div className="h-2 rounded-r" style={{ width: `${Math.max(1, pct)}%`, background: state.color }} />}
      </div>
    </div>
  );
}
