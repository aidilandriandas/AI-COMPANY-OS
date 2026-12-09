import { useEffect, useState } from "react";
import { api } from "../../services/api";
import type { TimelineEntry } from "../../types/api";
import { Alert, formatDateTime } from "../ui";

/** Timeline: riwayat perubahan seluruh vault dari Git (atau satu misi = Mission Memory). */
export function TimelinePanel({ mission, onOpenNote }: { mission?: string; onOpenNote: (path: string) => void }) {
  const [entries, setEntries] = useState<TimelineEntry[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.brain
      .timeline({ limit: 100, mission: mission || undefined })
      .then((list) => {
        setEntries(list);
        setError(null);
      })
      .catch((e: unknown) => setError(e instanceof Error ? e.message : String(e)));
  }, [mission]);

  return (
    <div className="space-y-2" data-testid="timeline-panel">
      <p className="text-xs text-slate-500">{mission ? `Perubahan memori misi ${mission}` : "Perubahan terbaru di seluruh Brain"} (dari riwayat Git vault).</p>
      {error && <Alert>{error}</Alert>}
      {entries && entries.length === 0 && <p className="text-sm text-slate-500">Belum ada riwayat (versioning Git nonaktif atau vault baru).</p>}
      <ol className="relative space-y-3 border-l border-slate-800 pl-4">
        {entries?.map((e) => (
          <li key={e.commit} className="text-sm" data-testid="timeline-entry">
            <span className="absolute -left-[5px] mt-1.5 h-2.5 w-2.5 rounded-full bg-slate-600" />
            <div className="text-xs text-slate-500">
              {formatDateTime(e.date)} · {e.author} · <span className="font-mono">{e.short}</span>
            </div>
            <div className="text-slate-200">{e.message.replace(/^brain: /, "")}</div>
            <div className="flex flex-wrap gap-x-2 text-xs">
              {e.files.slice(0, 5).map((f) => (
                <button key={f} className="font-mono text-indigo-300 hover:underline" onClick={() => onOpenNote(f)}>
                  {f}
                </button>
              ))}
              {e.file_count > 5 && <span className="text-slate-500">+{e.file_count - 5} file</span>}
            </div>
          </li>
        ))}
      </ol>
    </div>
  );
}
