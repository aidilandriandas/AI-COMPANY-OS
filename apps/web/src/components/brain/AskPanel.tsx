import { useState, type FormEvent } from "react";
import { api } from "../../services/api";
import type { BrainAnswer } from "../../types/api";
import { Alert, Button } from "../ui";
import { Markdown } from "./Markdown";

/** Ask the Brain: jawaban ekstraktif (MOCK) dengan sitasi ke catatan sumber. */
export function AskPanel({ mission, onOpenNote }: { mission?: string; onOpenNote: (path: string) => void }) {
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState<BrainAnswer | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (question.trim().length < 3) {
      setError("Tulis pertanyaan minimal 3 karakter.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      setAnswer(await api.brain.ask(question.trim(), mission));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-3" data-testid="ask-panel">
      <form className="flex gap-2" onSubmit={(e) => void submit(e)}>
        <input
          className="flex-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 outline-none focus:border-indigo-400"
          placeholder="Tanya Brain, mis. Apa aturan sebelum upload video?"
          aria-label="Pertanyaan untuk Brain"
          value={question}
          maxLength={500}
          onChange={(e) => setQuestion(e.target.value)}
        />
        <Button variant="primary" type="submit" disabled={busy} data-testid="ask-submit">
          {busy ? "Mencari…" : "Tanya"}
        </Button>
      </form>
      {mission && <p className="text-xs text-slate-500">Dibatasi ke misi: {mission}</p>}
      {error && <Alert>{error}</Alert>}
      {answer && (
        <div className="space-y-3 rounded-lg border border-slate-800 p-3" data-testid="ask-answer">
          <div className="flex items-center gap-2 text-xs">
            <span className="rounded border border-amber-500/60 bg-amber-500/10 px-1.5 font-semibold text-amber-300">MOCK</span>
            <span className="text-slate-400">{answer.note}</span>
          </div>
          <Markdown body={answer.answer} links={[]} onOpenNote={onOpenNote} />
          {answer.citations.length > 0 && (
            <ol className="space-y-1 border-t border-slate-800 pt-2 text-xs" data-testid="ask-citations">
              {answer.citations.map((c) => (
                <li key={c.n} className="text-slate-300">
                  <span className="text-slate-500">[{c.n}]</span>{" "}
                  <button className="text-indigo-300 hover:underline" onClick={() => onOpenNote(c.path)}>
                    {c.title}
                  </button>{" "}
                  <span className="font-mono text-slate-500">{c.path}</span>
                  {c.trust !== "verified" && <span className="ml-1 text-amber-300">(belum terverifikasi)</span>}
                </li>
              ))}
            </ol>
          )}
        </div>
      )}
    </div>
  );
}
