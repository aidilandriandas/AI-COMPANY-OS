import { useEffect, useState } from "react";
import { api } from "../../services/api";
import { useMissionStore } from "../../stores/missionStore";
import type { Employee, MindSnapshot } from "../../types/api";
import { Alert, formatDateTime } from "../ui";

const PURPOSE_LABELS: Record<string, string> = {
  task_run: "Mengerjakan tugas",
  mission_plan: "Menyusun Mission Plan",
  reply: "Membalas Manager",
  preview: "Pratinjau",
};

/** Agent Mind View: konteks persis yang dibaca AI Employee (Context Inspector) beserta pemakaian token. */
export function MindPanel({ onOpenNote }: { onOpenNote: (path: string) => void }) {
  const selectedMission = useMissionStore((s) => s.selectedId);
  const [employees, setEmployees] = useState<Employee[]>([]);
  const [agent, setAgent] = useState("");
  const [snapshots, setSnapshots] = useState<MindSnapshot[] | null>(null);
  const [detail, setDetail] = useState<MindSnapshot | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.employees
      .list({ mission_id: selectedMission, include_executive: true })
      .then((list) => {
        setEmployees(list);
        setAgent((current) => current || list[0]?.code || "");
      })
      .catch((e: unknown) => setError(e instanceof Error ? e.message : String(e)));
  }, [selectedMission]);

  useEffect(() => {
    if (!agent) return;
    setDetail(null);
    api.brain
      .mind(agent)
      .then((list) => {
        setSnapshots(list);
        setError(null);
      })
      .catch((e: unknown) => setError(e instanceof Error ? e.message : String(e)));
  }, [agent]);

  async function open(id: string) {
    try {
      setDetail(await api.brain.mindSnapshot(id));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }

  return (
    <div className="space-y-3" data-testid="mind-panel">
      <label className="flex items-center gap-2 text-xs text-slate-400">
        AI Employee
        <select
          value={agent}
          onChange={(e) => setAgent(e.target.value)}
          aria-label="Pilih AI Employee"
          className="rounded-lg border border-slate-700 bg-slate-950 px-2 py-1 text-xs text-slate-200"
        >
          {employees.map((e) => (
            <option key={e.id} value={e.code}>
              {e.name} — {e.title}
            </option>
          ))}
        </select>
      </label>
      {error && <Alert>{error}</Alert>}
      {snapshots && snapshots.length === 0 && (
        <p className="text-sm text-slate-500">Belum ada konteks tercatat untuk agent ini. Konteks dicatat setiap kali agent bekerja.</p>
      )}
      <div className="grid gap-3 xl:grid-cols-[280px_1fr]">
        {snapshots && snapshots.length > 0 && (
          <ul className="max-h-[520px] space-y-1 overflow-auto" data-testid="mind-list">
            {snapshots.map((s) => (
              <li key={s.id}>
                <button
                  className={`w-full rounded-lg border px-2 py-1.5 text-left text-xs ${detail?.id === s.id ? "border-indigo-400 bg-indigo-500/10" : "border-slate-800 hover:bg-slate-800/50"}`}
                  onClick={() => void open(s.id)}
                  data-testid="mind-item"
                >
                  <div className="text-slate-200">{PURPOSE_LABELS[s.purpose] ?? s.purpose}</div>
                  <div className="text-slate-500">
                    {formatDateTime(s.created_at)} · {s.token_estimate.toLocaleString("id-ID")} / {s.token_budget.toLocaleString("id-ID")} token
                  </div>
                </button>
              </li>
            ))}
          </ul>
        )}
        {detail && (
          <div className="min-w-0 space-y-3" data-testid="mind-detail">
            <div className="text-xs text-slate-400">
              {detail.provider ?? "—"} / {detail.model ?? "—"}
              {detail.provider?.startsWith("mock") && <span className="ml-1 rounded border border-amber-500/60 px-1 text-[10px] text-amber-300">MOCK</span>}
              {detail.mission && <> · misi {detail.mission}</>}
            </div>
            <div className="space-y-1">
              <div className="flex justify-between text-xs text-slate-400">
                <span>Token konteks</span>
                <span className="tabular-nums" data-testid="mind-tokens">
                  {detail.token_estimate.toLocaleString("id-ID")} dari {detail.token_budget.toLocaleString("id-ID")} (
                  {Math.round((detail.token_estimate / Math.max(1, detail.token_budget)) * 100)}%)
                </span>
              </div>
              <div className="h-2 rounded bg-slate-800/60">
                <div className="h-2 rounded-r bg-[#338ced]" style={{ width: `${Math.min(100, (detail.token_estimate / Math.max(1, detail.token_budget)) * 100)}%` }} />
              </div>
            </div>
            <ul className="space-y-2">
              {detail.sections.map((sec) => (
                <li key={sec.key} className="rounded-lg border border-slate-800 p-2 text-xs">
                  <div className="flex justify-between text-slate-200">
                    <span>{sec.title}</span>
                    <span className="tabular-nums text-slate-400">{sec.tokens} token</span>
                  </div>
                  <ul className="mt-1 space-y-0.5">
                    {sec.items.map((item) => (
                      <li key={item.path} className="text-slate-400">
                        <button className="text-indigo-300 hover:underline" onClick={() => onOpenNote(item.path)}>
                          {item.title}
                        </button>{" "}
                        · {item.reason}
                        {item.trust !== "verified" && <span className="text-amber-300"> · belum terverifikasi</span>}
                      </li>
                    ))}
                  </ul>
                </li>
              ))}
            </ul>
            <details>
              <summary className="cursor-pointer text-xs text-slate-400">Teks konteks lengkap</summary>
              <pre className="mt-2 max-h-80 overflow-auto whitespace-pre-wrap rounded border border-slate-800 bg-slate-950 p-2 text-[11px] text-slate-300">{detail.content}</pre>
            </details>
          </div>
        )}
      </div>
    </div>
  );
}
