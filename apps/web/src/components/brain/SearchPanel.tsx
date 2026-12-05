import { type FormEvent, useState } from "react";
import { api } from "../../services/api";
import type { BrainSearchMode, BrainSearchResult } from "../../types/api";
import { Alert, Button } from "../ui";
import { TypeBadge } from "./labels";

const MODES: { key: BrainSearchMode; label: string; hint: string }[] = [
  { key: "hybrid", label: "Gabungan", hint: "Keyword + semantik" },
  { key: "keyword", label: "Keyword", hint: "Full-text PostgreSQL" },
  { key: "semantic", label: "Semantik", hint: "Kemiripan embedding" },
];

/** Menampilkan potongan hasil dengan sorotan «…» dari backend tanpa HTML mentah. */
function Snippet({ text }: { text: string }) {
  const parts = text.split(/(«[^»]*»)/);
  return (
    <p className="text-sm text-slate-400">
      {parts.map((part, i) =>
        part.startsWith("«") && part.endsWith("»") ? (
          <mark key={i} className="rounded bg-amber-400/20 px-0.5 text-amber-200">
            {part.slice(1, -1)}
          </mark>
        ) : (
          <span key={i}>{part}</span>
        ),
      )}
    </p>
  );
}

export function SearchPanel({ onOpenNote, filters }: { onOpenNote: (path: string) => void; filters: { type?: string; mission?: string; tag?: string } }) {
  const [query, setQuery] = useState("");
  const [mode, setMode] = useState<BrainSearchMode>("hybrid");
  const [result, setResult] = useState<BrainSearchResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event?: FormEvent) {
    event?.preventDefault();
    if (!query.trim()) return;
    setBusy(true);
    setError(null);
    try {
      setResult(await api.brain.search(query.trim(), mode, filters));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-3">
      <form onSubmit={(e) => void submit(e)} className="flex flex-wrap gap-2">
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Apa yang diketahui perusahaan tentang…"
          aria-label="Cari di Brain"
          className="min-w-[16rem] flex-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 outline-none focus:border-indigo-400"
        />
        <select
          value={mode}
          onChange={(e) => setMode(e.target.value as BrainSearchMode)}
          aria-label="Mode pencarian"
          className="rounded-lg border border-slate-700 bg-slate-950 px-2 py-2 text-sm text-slate-200"
        >
          {MODES.map((m) => (
            <option key={m.key} value={m.key}>
              {m.label} — {m.hint}
            </option>
          ))}
        </select>
        <Button type="submit" variant="primary" disabled={busy || !query.trim()}>
          {busy ? "Mencari…" : "Cari"}
        </Button>
      </form>
      {error && <Alert>{error}</Alert>}
      {result && (
        <div className="space-y-2">
          <p className="text-xs text-slate-500">
            {result.results.length} hasil · mode {result.mode}
            {result.embedding_model && ` · embedding ${result.embedding_model}`}
            {result.embedding_is_mock && " (MOCK: kemiripan kata, bukan makna — provider embedding nyata menyusul)"}
          </p>
          {result.results.length === 0 && <p className="text-sm text-slate-500">Tidak ada catatan yang cocok.</p>}
          <ul className="space-y-2">
            {result.results.map((hit) => (
              <li key={hit.path}>
                <button
                  type="button"
                  onClick={() => onOpenNote(hit.path)}
                  className="w-full rounded-lg border border-slate-800 px-3 py-2 text-left hover:bg-slate-800/50"
                >
                  <div className="flex flex-wrap items-center gap-2">
                    <TypeBadge type={hit.note_type} />
                    <span className="font-medium text-slate-100">{hit.title}</span>
                    {hit.trust !== "verified" && <span className="text-[11px] text-amber-300">belum terverifikasi</span>}
                    <span className="ml-auto text-xs text-slate-500" title="Skor relevansi">
                      skor {hit.score.toFixed(3)}
                    </span>
                  </div>
                  <p className="font-mono text-[11px] text-slate-500">{hit.path}</p>
                  {hit.snippet && <Snippet text={hit.snippet} />}
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
