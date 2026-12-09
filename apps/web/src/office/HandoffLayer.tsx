import { useEffect, useRef, useState, type RefObject } from "react";

export interface Handoff {
  id: string;
  fromId: string;
  toId: string;
  label: string;
}

interface Flight extends Handoff {
  from: { x: number; y: number };
  to: { x: number; y: number };
  start: number;
}

const DURATION_MS = 1600;

function center(container: HTMLElement, employeeId: string): { x: number; y: number } | null {
  const el = container.querySelector<SVGGElement>(`[data-employee-id="${CSS.escape(employeeId)}"]`);
  if (!el) return null;
  const box = el.getBoundingClientRect();
  const base = container.getBoundingClientRect();
  return { x: box.left - base.left + box.width / 2, y: box.top - base.top + box.height * 0.45 };
}

/**
 * Animasi handoff: berkas (ikon dokumen orisinal) berpindah dari meja pengirim ke meja penerima.
 * Loop requestAnimationFrame dibatasi `maxFps`, berhenti total saat tidak ada animasi atau tab tersembunyi.
 * Low Power: tidak ada animasi (handoff tetap tercatat di Activity Feed).
 */
export function HandoffLayer({ containerRef, handoffs, maxFps, enabled }: { containerRef: RefObject<HTMLElement | null>; handoffs: Handoff[]; maxFps: number; enabled: boolean }) {
  const [flights, setFlights] = useState<Flight[]>([]);
  const [now, setNow] = useState(() => performance.now());
  const seen = useRef(new Set<string>());

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;
    const fresh: Flight[] = [];
    for (const h of handoffs) {
      if (seen.current.has(h.id)) continue;
      seen.current.add(h.id);
      if (!enabled || document.hidden) continue;
      const from = center(container, h.fromId);
      const to = center(container, h.toId);
      if (from && to) fresh.push({ ...h, from, to, start: performance.now() });
    }
    if (fresh.length) setFlights((f) => [...f, ...fresh]);
  }, [handoffs, containerRef, enabled]);

  useEffect(() => {
    if (flights.length === 0) return;
    let frame = 0;
    let last = 0;
    const interval = 1000 / Math.max(5, Math.min(60, maxFps));
    const tick = (t: number) => {
      if (t - last >= interval) {
        last = t;
        setNow(t);
        setFlights((f) => f.filter((flight) => t - flight.start < DURATION_MS));
      }
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    const onVisibility = () => document.hidden && setFlights([]);
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      cancelAnimationFrame(frame);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [flights.length, maxFps]);

  if (flights.length === 0) return null;
  return (
    <div className="pointer-events-none absolute inset-0 z-10" aria-hidden data-testid="handoff-layer">
      {flights.map((f) => {
        const p = Math.min(1, Math.max(0, (now - f.start) / DURATION_MS));
        const ease = p < 0.5 ? 2 * p * p : 1 - (-2 * p + 2) ** 2 / 2;
        const x = f.from.x + (f.to.x - f.from.x) * ease;
        const y = f.from.y + (f.to.y - f.from.y) * ease - Math.sin(Math.PI * ease) * 40;
        return (
          <div key={f.id} className="absolute" style={{ transform: `translate(${x - 12}px, ${y - 14}px)` }} data-testid="handoff-flight">
            <svg width={24} height={28} viewBox="0 0 24 28">
              <path d="M2 2 H16 L22 8 V26 H2 Z" fill="#e0e7ff" stroke="#6366f1" strokeWidth={1.5} />
              <path d="M16 2 V8 H22" fill="#c7d2fe" stroke="#6366f1" strokeWidth={1.2} />
              <path d="M6 13 H18 M6 17 H18 M6 21 H14" stroke="#6366f1" strokeWidth={1.4} />
            </svg>
            <span className="mt-0.5 block max-w-[140px] truncate rounded bg-indigo-950/90 px-1 text-[10px] text-indigo-200">{f.label}</span>
          </div>
        );
      })}
    </div>
  );
}
