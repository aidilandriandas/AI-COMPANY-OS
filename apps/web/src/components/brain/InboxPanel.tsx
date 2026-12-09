import { useCallback, useEffect, useState } from "react";
import { api } from "../../services/api";
import type { InboxItem } from "../../types/api";
import { Alert, Button } from "../ui";

/** Memory Inbox: usulan AI Employee untuk memori terlindungi. Diterapkan hanya setelah Manager menyetujui. */
export function InboxPanel({ canWrite, onOpenNote, onChanged }: { canWrite: boolean; onOpenNote: (path: string) => void; onChanged: () => void }) {
  const [items, setItems] = useState<InboxItem[] | null>(null);
  const [showAll, setShowAll] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setItems(await api.brain.inbox(showAll));
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }, [showAll]);

  useEffect(() => {
    void load();
  }, [load]);

  async function decide(item: InboxItem, approve: boolean) {
    let note = "";
    if (!approve) {
      note = window.prompt("Alasan menolak usulan (opsional):") ?? "";
    }
    setBusy(item.path);
    setNotice(null);
    try {
      const result = await api.brain.resolveInbox(item.path, approve, note);
      setNotice(approve ? `Usulan diterapkan ke ${result.applied_to}.` : "Usulan ditolak.");
      await load();
      onChanged();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="space-y-3" data-testid="inbox-panel">
      <div className="flex items-center justify-between text-xs text-slate-400">
        <span>Usulan perubahan memori dari AI Employee (aturan, policy, playbook, catatan terkunci).</span>
        <label className="flex items-center gap-1">
          <input type="checkbox" checked={showAll} onChange={(e) => setShowAll(e.target.checked)} /> tampilkan yang sudah diputuskan
        </label>
      </div>
      {notice && <Alert tone="success">{notice}</Alert>}
      {error && <Alert>{error}</Alert>}
      {items && items.length === 0 && <p className="text-sm text-slate-500" data-testid="inbox-empty">Tidak ada usulan yang menunggu.</p>}
      <ul className="space-y-2">
        {items?.map((item) => (
          <li key={item.path} className="rounded-lg border border-slate-800 p-3 text-sm" data-testid="inbox-item">
            <div className="flex flex-wrap items-center gap-2">
              <span className="rounded-full border border-slate-600 px-2 text-[11px] text-slate-300">{item.status}</span>
              <button className="text-indigo-300 hover:underline" onClick={() => onOpenNote(item.path)}>
                {item.title}
              </button>
            </div>
            <p className="mt-1 text-xs text-slate-400">
              Target: <span className="font-mono">{item.target ?? "—"}</span> · dari {item.agent ?? "agent"}
              {item.decided_by && <> · diputuskan {item.decided_by}</>}
            </p>
            {canWrite && item.status === "pending" && (
              <div className="mt-2 flex gap-2">
                <Button variant="primary" onClick={() => void decide(item, true)} disabled={busy === item.path} aria-label={`Setujui ${item.title}`}>
                  Setujui & terapkan
                </Button>
                <Button variant="danger" onClick={() => void decide(item, false)} disabled={busy === item.path} aria-label={`Tolak ${item.title}`}>
                  Tolak
                </Button>
              </div>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}
