import { type FormEvent, useState } from "react";
import { api } from "../../services/api";
import type { BrainContext, BrainContextRequest } from "../../types/api";
import { Alert, Button } from "../ui";

export function ContextPanel({ onOpenNote }: { onOpenNote: (p: string) => void }) {
  const [form, setForm] = useState<BrainContextRequest>({ agent: "", mission: "", task_path: "", query: "" });
  const [result, setResult] = useState<BrainContext | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const body: BrainContextRequest = {};
      for (const [k, v] of Object.entries(form)) if (v !== "" && v !== undefined) (body as Record<string, unknown>)[k] = v;
      setResult(await api.brain.context(body));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  const input = (key: keyof BrainContextRequest, label: string, placeholder: string) => (
    <label className="block text-sm">
      <span className="mb-1 block text-slate-400">{label}</span>
      <input
        value={String(form[key] ?? "")}
        placeholder={placeholder}
        onChange={(e) => setForm({ ...form, [key]: key === "max_tokens" ? Number(e.target.value) || undefined : e.target.value })}
        className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 outline-none focus:border-indigo-400"
      />
    </label>
  );

  return (
    <div className="space-y-4">
      <p className="text-sm text-slate-400">
        Pratinjau konteks yang akan dikirim Context Builder ke model AI (provider apa pun). Tidak ada panggilan AI yang dilakukan.
      </p>
      <form onSubmit={(e) => void submit(e)} className="grid gap-3 md:grid-cols-3">
        {input("agent", "Agent", "scriptwriter-01")}
        {input("mission", "Misi (slug)", "content-factory")}
        {input("task_path", "Catatan tugas", "01-missions/content-factory/tasks/video-1.md")}
        {input("query", "Topik / pertanyaan", "piramida")}
        {input("max_tokens", "Token budget (kosong = BRAIN_CONTEXT_MAX_TOKENS)", "8000")}
        <div className="flex items-end">
          <Button type="submit" variant="primary" disabled={busy}>
            {busy ? "Menyusun…" : "Susun konteks"}
          </Button>
        </div>
      </form>
      {error && <Alert>{error}</Alert>}
      {result && (
        <div className="grid gap-4 xl:grid-cols-[320px_1fr]">
          <div className="space-y-3 text-sm">
            <p className="text-slate-300">
              ≈ {result.token_estimate.toLocaleString("id-ID")} / {result.token_budget.toLocaleString("id-ID")} token
            </p>
            <p className="text-xs text-slate-500">{result.token_estimate_note}</p>
            {result.sections.map((s) => (
              <div key={s.key}>
                <h4 className="text-xs font-medium uppercase tracking-wide text-slate-500">
                  {s.title} · {s.tokens} token
                </h4>
                <ul className="mt-1 space-y-0.5">
                  {s.items.map((item) => (
                    <li key={item.path} className="flex items-center gap-2">
                      <button type="button" className="wikilink truncate" onClick={() => onOpenNote(item.path)} title={item.path}>
                        {item.title}
                      </button>
                      <span className="text-xs text-slate-500">{item.tokens}t</span>
                      {item.truncated && <span className="text-xs text-amber-300">dipotong</span>}
                      {item.trust !== "verified" && <span className="text-xs text-amber-300">data</span>}
                    </li>
                  ))}
                </ul>
              </div>
            ))}
            {result.omitted.length > 0 && (
              <div>
                <h4 className="text-xs font-medium uppercase tracking-wide text-slate-500">Tidak dimasukkan</h4>
                <ul className="mt-1 space-y-0.5 text-xs text-slate-500">
                  {result.omitted.map((o) => (
                    <li key={o.path}>
                      {o.path} — {o.reason}
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
          <pre className="max-h-[36rem] overflow-auto whitespace-pre-wrap rounded-lg border border-slate-800 bg-slate-950 p-3 text-xs leading-5 text-slate-300">
            {result.content}
          </pre>
        </div>
      )}
    </div>
  );
}
