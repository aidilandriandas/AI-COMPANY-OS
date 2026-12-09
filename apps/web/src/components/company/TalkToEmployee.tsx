import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { api, ApiError } from "../../services/api";
import { useAuthStore } from "../../stores/authStore";
import type { Employee, EmployeeMessage } from "../../types/api";
import { Alert, Button, formatDateTime } from "../ui";

const STATUS_TEXT: Record<EmployeeMessage["status"], string> = {
  queued: "masuk inbox tugas",
  consumed: "sudah dibaca agent",
  escalated: "diajukan ke Approval Center",
  blocked: "diblokir Policy Engine",
  sent: "",
};

/**
 * Talk to Employee: instruksi Manager masuk ke inbox tugas agent, dicatat di Brain & audit log.
 * Perintah berisiko (upload, deploy, hapus, bayar) TIDAK dijalankan dari chat — backend mengajukannya
 * ke Policy Engine sehingga masuk Approval Center.
 */
export function TalkToEmployee({ employee }: { employee: Employee }) {
  const canSend = useAuthStore((s) => s.can("missions:manage"));
  const [messages, setMessages] = useState<EmployeeMessage[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const bottom = useRef<HTMLDivElement>(null);

  const load = useCallback(() => {
    api.messages
      .list(employee.id)
      .then(setMessages)
      .catch(() => undefined);
  }, [employee.id]);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    bottom.current?.scrollIntoView?.({ block: "nearest" });
  }, [messages.length]);

  async function send(e: FormEvent) {
    e.preventDefault();
    if (!text.trim()) return;
    setBusy(true);
    try {
      const { instruction, reply } = await api.messages.send(employee.id, text.trim());
      setMessages((m) => [...m, instruction, reply]);
      setText("");
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Pesan gagal dikirim.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section data-testid="talk-to-employee" className="rounded-lg border border-slate-800 p-2.5">
      <p className="mb-1 text-slate-500">Ngobrol dengan {employee.name}</p>
      <div className="max-h-64 space-y-1.5 overflow-y-auto pr-1" aria-live="polite">
        {messages.length === 0 && <p className="text-xs text-slate-500">Belum ada pesan.</p>}
        {messages.map((m) => (
          <div
            key={m.id}
            data-testid={m.kind === "instruction" ? "chat-instruction" : "chat-reply"}
            className={`rounded-lg px-2.5 py-1.5 text-xs ${m.kind === "instruction" ? "ml-6 bg-indigo-500/15 text-indigo-100" : "mr-6 bg-slate-800/70 text-slate-200"}`}
          >
            <p className="whitespace-pre-wrap">{m.body}</p>
            <p className="mt-0.5 text-[10px] text-slate-500">
              {m.sender_label} · {formatDateTime(m.created_at)}
              {STATUS_TEXT[m.status] && ` · ${STATUS_TEXT[m.status]}`}
              {m.kind === "instruction" && m.risk_level !== "R0" && ` · ${m.risk_level}`}
            </p>
          </div>
        ))}
        <div ref={bottom} />
      </div>
      {canSend ? (
        <form className="mt-2 flex gap-2" onSubmit={(e) => void send(e)}>
          <input
            aria-label={`Pesan untuk ${employee.name}`}
            placeholder="Instruksi untuk agent…"
            value={text}
            maxLength={2000}
            onChange={(e) => setText(e.target.value)}
            disabled={busy || employee.status === "disabled"}
            className="min-w-0 flex-1 rounded-lg border border-slate-700 bg-slate-950 px-2 py-1 text-sm"
          />
          <Button type="submit" variant="primary" disabled={busy || !text.trim() || employee.status === "disabled"}>
            Kirim
          </Button>
        </form>
      ) : (
        <p className="mt-2 text-xs text-slate-500">Hanya Manager yang dapat mengirim instruksi.</p>
      )}
      <p className="mt-1 text-[10px] text-slate-500">Instruksi seperti &quot;upload sekarang&quot; tetap masuk Approval Center — tidak dijalankan langsung.</p>
      {error && <Alert>{error}</Alert>}
    </section>
  );
}
