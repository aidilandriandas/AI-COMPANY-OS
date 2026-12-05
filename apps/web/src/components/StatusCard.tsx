import type { ComponentHealth, ComponentState } from "../types/api";

const STATE_STYLE: Record<ComponentState, { label: string; dot: string; badge: string }> = {
  ok: { label: "OK", dot: "bg-emerald-400", badge: "bg-emerald-500/10 text-emerald-300 ring-emerald-500/30" },
  mock: { label: "MOCK", dot: "bg-sky-400", badge: "bg-sky-500/10 text-sky-300 ring-sky-500/30" },
  degraded: { label: "PERINGATAN", dot: "bg-amber-400", badge: "bg-amber-500/10 text-amber-300 ring-amber-500/30" },
  down: { label: "MATI", dot: "bg-rose-500", badge: "bg-rose-500/10 text-rose-300 ring-rose-500/30" },
};

interface StatusCardProps {
  id: string;
  title: string;
  component: ComponentHealth | undefined;
  extra?: string;
}

export function StatusCard({ id, title, component, extra }: StatusCardProps) {
  const style = component ? STATE_STYLE[component.status] : null;
  return (
    <section
      data-testid={`status-${id}`}
      className="rounded-xl border border-slate-800 bg-slate-900/50 p-4"
      aria-label={title}
    >
      <div className="flex items-center justify-between gap-2">
        <h3 className="text-sm font-medium text-slate-300">{title}</h3>
        {style ? (
          <span
            data-testid={`status-${id}-badge`}
            className={`inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-[11px] font-semibold ring-1 ${style.badge}`}
          >
            <span className={`h-1.5 w-1.5 rounded-full ${style.dot}`} />
            {style.label}
          </span>
        ) : (
          <span className="rounded-full px-2 py-0.5 text-[11px] text-slate-500 ring-1 ring-slate-700">
            TIDAK DIKETAHUI
          </span>
        )}
      </div>
      <p className="mt-3 text-sm text-slate-400">{component?.message ?? "Belum ada data dari backend."}</p>
      <div className="mt-2 flex flex-wrap gap-x-3 text-xs text-slate-500">
        {component?.latency_ms != null && <span>{component.latency_ms} ms</span>}
        {extra && <span>{extra}</span>}
      </div>
    </section>
  );
}
