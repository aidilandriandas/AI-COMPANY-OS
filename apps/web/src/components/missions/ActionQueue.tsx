import { useCallback, useEffect, useState } from "react";
import { Link, useInRouterContext } from "react-router-dom";
import { api, ApiError } from "../../services/api";
import { useAuthStore } from "../../stores/authStore";
import type { ActionRequestRecord } from "../../types/api";
import { Alert, Button, formatDateTime } from "../ui";

/**
 * Antrean tindakan R2/R4/R5 yang menunggu keputusan Manager (dari Policy Engine).
 * R3 (publikasi) hanya bisa di-approve lewat Approval Center + Review Package.
 */
export function ActionQueue({ missionId, refreshKey = 0 }: { missionId: string | null; refreshKey?: number }) {
  const canDecide = useAuthStore((s) => s.can("approval:decide"));
  const inRouter = useInRouterContext();
  const [items, setItems] = useState<ActionRequestRecord[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setItems(await api.actionRequests.list({ status: "pending", mission_id: missionId }));
      setError(null);
    } catch (err) {
      setItems(null);
      setError(err instanceof Error ? err.message : "Gagal memuat antrean.");
    }
  }, [missionId]);

  useEffect(() => {
    void load();
  }, [load, refreshKey]);

  async function decide(item: ActionRequestRecord, decision: "approve" | "reject") {
    setBusy(item.id);
    try {
      await api.actionRequests.decide(item.id, decision, notes[item.id] ?? "");
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Keputusan gagal disimpan.");
    } finally {
      setBusy(null);
      await load();
    }
  }

  return (
    <section className="rounded-xl border border-slate-800 bg-slate-900/50 p-4" aria-label="Menunggu keputusan Manager">
      <h3 className="text-sm font-medium text-slate-300">Menunggu Keputusan Manager</h3>
      <p className="mt-0.5 text-xs text-slate-500">
        Tindakan berisiko yang ditahan Policy Engine. Review konten sebelum upload ada di Approval Center.
      </p>
      {error && (
        <div className="mt-3">
          <Alert>{error}</Alert>
        </div>
      )}
      {items && items.length === 0 && (
        <p data-testid="action-queue-empty" className="mt-3 text-sm text-slate-500">
          Tidak ada tindakan yang menunggu keputusan.
        </p>
      )}
      <ul className="mt-3 space-y-3">
        {items?.map((item) => (
          <li key={item.id} data-testid="action-request" className="rounded-lg border border-slate-800 p-3 text-sm">
            <div className="flex flex-wrap items-center gap-2">
              <span className="rounded bg-amber-500/15 px-1.5 py-0.5 text-[11px] font-semibold text-amber-300">
                {item.risk_level}
              </span>
              <span className="font-medium text-slate-200">{item.action_type}</span>
              <span className="text-xs text-slate-500">
                {item.mission_name ?? "Global"} · oleh {item.requested_by_label} ({item.requested_by_type}) ·{" "}
                {formatDateTime(item.created_at)}
              </span>
            </div>
            {item.summary && <p className="mt-1 text-slate-300">{item.summary}</p>}
            <p className="mt-1 text-xs text-slate-500">{item.policy_reason}</p>
            {canDecide &&
              (item.risk_level === "R3" ? (
                <div className="mt-2 space-y-1 text-xs">
                  <p className="text-amber-300">
                    Publikasi (R3) tidak di-approve di sini. Setiap video disetujui sendiri-sendiri di Approval Center lewat
                    Review Package-nya, lalu upload dijadwalkan di Publishing Center.
                  </p>
                  <p className="text-slate-400">
                    Permintaan ini berasal dari tugas umum rencana misi. Menolaknya aman: hanya tugas umum ini yang dibatalkan,
                    video dan approval di Approval Center tidak terpengaruh.
                  </p>
                  {inRouter && (
                    <Link to="/approvals" className="inline-block text-sky-300 hover:underline">
                      Buka Approval Center →
                    </Link>
                  )}
                </div>
              ) : (
                <div className="mt-2 flex flex-wrap items-center gap-2">
                  <input
                    aria-label="Catatan keputusan"
                    placeholder="Catatan (opsional)"
                    value={notes[item.id] ?? ""}
                    onChange={(e) => setNotes({ ...notes, [item.id]: e.target.value })}
                    className="min-w-48 flex-1 rounded-lg border border-slate-700 bg-slate-950 px-2 py-1 text-sm"
                  />
                  <Button variant="primary" disabled={busy === item.id} onClick={() => void decide(item, "approve")}>
                    Approve
                  </Button>
                  <Button variant="danger" disabled={busy === item.id} onClick={() => void decide(item, "reject")}>
                    Tolak
                  </Button>
                </div>
              ))}
            {canDecide && item.risk_level === "R3" && (
              <div className="mt-2">
                <Button variant="danger" disabled={busy === item.id} onClick={() => void decide(item, "reject")}>
                  Tolak
                </Button>
              </div>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}
