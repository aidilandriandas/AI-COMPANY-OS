import type { Metric } from "../types/api";

export function MetricCard({ metric }: { metric: Metric }) {
  return (
    <section
      data-testid={`metric-${metric.key}`}
      className="rounded-xl border border-slate-800 bg-slate-900/50 p-4"
      aria-label={metric.label}
    >
      <h3 className="text-sm font-medium text-slate-400">{metric.label}</h3>
      <div className="mt-2 text-3xl font-semibold tracking-tight">
        {metric.available && metric.value !== null ? metric.value : <span className="text-slate-600">—</span>}
      </div>
      {!metric.available && (
        <p className="mt-1 text-xs text-slate-500">
          Tersedia di Phase {metric.available_in_phase}
          <span className="sr-only">. {metric.note}</span>
        </p>
      )}
    </section>
  );
}
