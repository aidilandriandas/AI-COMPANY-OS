import { useEffect, useMemo, useState } from "react";
import { api } from "../../services/api";
import type { BrainGraph, BrainGraphNode } from "../../types/api";
import { Alert } from "../ui";
import { TYPE_LABELS } from "./labels";

/**
 * Graph View: catatan = titik, wikilink = garis. Warna = kelompok tipe (maks. 3 warna kategori + abu-abu
 * "Lainnya", sesuai batas palet untuk grafik sebar), dengan legenda, tooltip, dan tampilan tabel.
 */
export const GROUPS = [
  { key: "work", label: "Misi & tugas", color: "#338ced", types: ["mission", "task"] },
  { key: "knowledge", label: "Pengetahuan & aturan", color: "#e76624", types: ["knowledge", "learning", "decision", "playbook", "company", "policy"] },
  { key: "agent", label: "Agent", color: "#00a888", types: ["agent"] },
  { key: "other", label: "Lainnya", color: "#64748b", types: [] as string[] },
] as const;

export function groupOf(type: string) {
  return GROUPS.find((g) => (g.types as readonly string[]).includes(type)) ?? GROUPS[3];
}

interface Positioned extends BrainGraphNode {
  x: number;
  y: number;
}

/** Tata letak force-directed sederhana dan deterministik (posisi awal melingkar, bukan acak). */
export function layout(graph: BrainGraph, width: number, height: number, iterations = 160): Positioned[] {
  const n = graph.nodes.length;
  const index = new Map(graph.nodes.map((node, i) => [node.id, i]));
  const xs = graph.nodes.map((_, i) => width / 2 + (Math.min(width, height) / 2.4) * Math.cos((2 * Math.PI * i) / Math.max(1, n)));
  const ys = graph.nodes.map((_, i) => height / 2 + (Math.min(width, height) / 2.4) * Math.sin((2 * Math.PI * i) / Math.max(1, n)));
  const edges = graph.edges.map((e) => [index.get(e.source)!, index.get(e.target)!] as const).filter(([a, b]) => a !== undefined && b !== undefined);
  const k = Math.sqrt((width * height) / Math.max(1, n)) * 0.45;
  for (let it = 0; it < iterations; it++) {
    const temp = (1 - it / iterations) * k * 0.6;
    const dx = new Float64Array(n);
    const dy = new Float64Array(n);
    for (let i = 0; i < n; i++) {
      for (let j = i + 1; j < n; j++) {
        let ddx = xs[i] - xs[j];
        let ddy = ys[i] - ys[j];
        let dist = Math.hypot(ddx, ddy);
        if (dist < 0.01) {
          ddx = 0.01 * (i - j);
          ddy = 0.01;
          dist = 0.02;
        }
        const force = (k * k) / dist;
        dx[i] += (ddx / dist) * force;
        dy[i] += (ddy / dist) * force;
        dx[j] -= (ddx / dist) * force;
        dy[j] -= (ddy / dist) * force;
      }
    }
    for (const [a, b] of edges) {
      const ddx = xs[a] - xs[b];
      const ddy = ys[a] - ys[b];
      const dist = Math.max(0.01, Math.hypot(ddx, ddy));
      const force = (dist * dist) / k;
      dx[a] -= (ddx / dist) * force;
      dy[a] -= (ddy / dist) * force;
      dx[b] += (ddx / dist) * force;
      dy[b] += (ddy / dist) * force;
    }
    for (let i = 0; i < n; i++) {
      // tarikan lemah ke tengah agar komponen terpisah tidak terlempar keluar
      dx[i] += (width / 2 - xs[i]) * 0.035 * k;
      dy[i] += (height / 2 - ys[i]) * 0.035 * k;
      const len = Math.max(0.01, Math.hypot(dx[i], dy[i]));
      xs[i] = Math.min(width - 12, Math.max(12, xs[i] + (dx[i] / len) * Math.min(len, temp)));
      ys[i] = Math.min(height - 12, Math.max(12, ys[i] + (dy[i] / len) * Math.min(len, temp)));
    }
  }
  return graph.nodes.map((node, i) => ({ ...node, x: xs[i], y: ys[i] }));
}

export function GraphPanel({ mission, onOpenNote }: { mission?: string; onOpenNote: (path: string) => void }) {
  const [graph, setGraph] = useState<BrainGraph | null>(null);
  const [type, setType] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [hover, setHover] = useState<string | null>(null);
  const [asTable, setAsTable] = useState(false);
  const [showIsolated, setShowIsolated] = useState(false);
  const width = 900;
  const height = 560;

  useEffect(() => {
    let alive = true;
    api.brain
      .graph({ mission: mission || undefined, type: type || undefined, limit: 250 })
      .then((g) => alive && (setGraph(g), setError(null)))
      .catch((e: unknown) => alive && setError(e instanceof Error ? e.message : String(e)));
    return () => {
      alive = false;
    };
  }, [mission, type]);

  const visible = useMemo<BrainGraph | null>(() => {
    if (!graph) return null;
    return showIsolated ? graph : { ...graph, nodes: graph.nodes.filter((n) => n.degree > 0) };
  }, [graph, showIsolated]);
  const isolated = graph ? graph.nodes.filter((n) => n.degree === 0).length : 0;
  const nodes = useMemo(() => (visible ? layout(visible, width, height) : []), [visible]);
  const byId = useMemo(() => new Map(nodes.map((n) => [n.id, n])), [nodes]);
  const neighbours = useMemo(() => {
    const set = new Set<string>();
    if (!hover || !graph) return set;
    for (const e of graph.edges) {
      if (e.source === hover) set.add(e.target);
      else if (e.target === hover) set.add(e.source);
    }
    return set;
  }, [hover, graph]);
  const hovered = hover ? byId.get(hover) : undefined;
  // label langsung hanya untuk 8 catatan paling terhubung (sisanya lewat tooltip / tabel)
  const labelled = useMemo(() => new Set([...nodes].sort((a, b) => b.degree - a.degree).slice(0, 8).map((n) => n.id)), [nodes]);

  return (
    <div className="space-y-3" data-testid="graph-panel">
      <div className="flex flex-wrap items-center gap-3 text-xs text-slate-400">
        <select value={type} onChange={(e) => setType(e.target.value)} aria-label="Filter tipe graph" className="rounded-lg border border-slate-700 bg-slate-950 px-2 py-1 text-xs text-slate-200">
          <option value="">Semua tipe</option>
          {Object.entries(TYPE_LABELS).map(([k, v]) => (
            <option key={k} value={k}>
              {v}
            </option>
          ))}
        </select>
        <ul className="flex flex-wrap gap-3" aria-label="Legenda" data-testid="graph-legend">
          {GROUPS.map((g) => (
            <li key={g.key} className="flex items-center gap-1.5">
              <span className="inline-block h-2.5 w-2.5 rounded-full" style={{ background: g.color }} />
              {g.label}
            </li>
          ))}
        </ul>
        {graph && (
          <span data-testid="graph-count">
            {graph.nodes.length} catatan · {graph.edges.length} tautan{graph.truncated ? ` (dari ${graph.total_notes}; dibatasi yang paling terhubung)` : ""}
          </span>
        )}
        {isolated > 0 && (
          <label className="flex items-center gap-1">
            <input type="checkbox" checked={showIsolated} onChange={(e) => setShowIsolated(e.target.checked)} data-testid="graph-isolated" />
            tampilkan {isolated} catatan tanpa tautan
          </label>
        )}
        <button className="ml-auto text-indigo-300 hover:underline" onClick={() => setAsTable((v) => !v)} data-testid="graph-toggle">
          {asTable ? "Tampilkan graph" : "Tampilkan tabel"}
        </button>
      </div>
      {error && <Alert>{error}</Alert>}
      {graph && graph.nodes.length === 0 && <p className="text-sm text-slate-500">Tidak ada catatan untuk filter ini.</p>}
      {graph && graph.nodes.length > 0 && asTable && (
        <div className="max-h-[560px] overflow-auto rounded border border-slate-800">
          <table className="w-full text-xs" data-testid="graph-table">
            <thead className="sticky top-0 bg-slate-900 text-slate-400">
              <tr>
                <th className="px-2 py-1 text-left font-normal">Catatan</th>
                <th className="px-2 py-1 text-left font-normal">Tipe</th>
                <th className="px-2 py-1 text-right font-normal">Tautan</th>
              </tr>
            </thead>
            <tbody>
              {[...graph.nodes].sort((a, b) => b.degree - a.degree).map((n) => (
                <tr key={n.id} className="border-t border-slate-800 text-slate-200">
                  <td className="px-2 py-1">
                    <button className="text-left hover:underline" onClick={() => onOpenNote(n.id)}>
                      {n.title}
                    </button>
                  </td>
                  <td className="px-2 py-1">{TYPE_LABELS[n.type] ?? n.type}</td>
                  <td className="px-2 py-1 text-right tabular-nums">{n.degree}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {graph && graph.nodes.length > 0 && !asTable && (
        <div className="relative rounded-lg border border-slate-800 bg-slate-950/60">
          <svg viewBox={`0 0 ${width} ${height}`} className="w-full" role="img" aria-label="Graph catatan Brain">
            {graph.edges.map((e) => {
              const a = byId.get(e.source);
              const b = byId.get(e.target);
              if (!a || !b) return null;
              const active = hover !== null && (e.source === hover || e.target === hover);
              return (
                <line key={`${e.source}->${e.target}`} x1={a.x} y1={a.y} x2={b.x} y2={b.y} stroke={active ? "#cbd5e1" : "#334155"} strokeWidth={active ? 1.5 : 0.75} />
              );
            })}
            {nodes.map((n) => {
              const r = 4 + Math.min(8, Math.sqrt(n.degree) * 1.6);
              const dim = hover !== null && hover !== n.id && !neighbours.has(n.id);
              return (
                <g
                  key={n.id}
                  onMouseEnter={() => setHover(n.id)}
                  onMouseLeave={() => setHover(null)}
                  onClick={() => onOpenNote(n.id)}
                  className="cursor-pointer"
                  data-testid="graph-node"
                  role="button"
                  aria-label={n.title}
                >
                  <circle cx={n.x} cy={n.y} r={r + 6} fill="transparent" />
                  <circle cx={n.x} cy={n.y} r={r} fill={groupOf(n.type).color} stroke="#0b1120" strokeWidth={2} opacity={dim ? 0.25 : n.archived ? 0.45 : 1} />
                  {n.pinned && <circle cx={n.x} cy={n.y} r={r + 3} fill="none" stroke="#e2e8f0" strokeWidth={1} />}
                  {(labelled.has(n.id) || hover === n.id) && (
                    <text x={n.x + r + 4} y={n.y + 3} fontSize="10" fill="#cbd5e1" opacity={dim ? 0.3 : 1} pointerEvents="none">
                      {n.title.length > 28 ? `${n.title.slice(0, 27)}…` : n.title}
                    </text>
                  )}
                </g>
              );
            })}
          </svg>
          {hovered && (
            <div
              className="pointer-events-none absolute z-10 rounded border border-slate-700 bg-slate-950 px-2 py-1 text-xs text-slate-200 shadow"
              style={{ left: `${Math.min(80, (hovered.x / width) * 100)}%`, top: `${Math.min(90, (hovered.y / height) * 100 + 3)}%` }}
              role="tooltip"
            >
              <div className="font-medium">{hovered.title}</div>
              <div className="text-slate-400">
                {TYPE_LABELS[hovered.type] ?? hovered.type} · {hovered.degree} tautan
                {hovered.pinned ? " · pinned" : ""}
                {hovered.locked ? " · terkunci" : ""}
                {hovered.archived ? " · arsip" : ""}
              </div>
              <div className="font-mono text-[10px] text-slate-500">{hovered.id}</div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
