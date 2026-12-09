import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Alert, Button, Card } from "../components/ui";
import { api, ApiError } from "../services/api";
import type { StandupView } from "../types/api";

/** Daily Standup: disusun dari data runtime (tugas & task run), bukan dari LLM. */
export function StandupPanel({ missionId, canManage }: { missionId: string | null; canManage: boolean }) {
  const [view, setView] = useState<StandupView | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      setView(await api.officeV3.standup(missionId));
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Gagal memuat standup.");
    }
  }, [missionId]);

  useEffect(() => {
    void load();
  }, [load]);

  async function run() {
    setBusy(true);
    try {
      const result = await api.officeV3.runStandup(missionId);
      setNotice(result.reports.length ? `Standup ${result.day} disusun untuk ${result.reports.length} AI Employee.` : "Tidak ada AI Employee aktif di misi berjalan.");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Gagal menjalankan standup.");
    } finally {
      setBusy(false);
    }
  }

  const brainPath = view?.reports.find((r) => r.brain_path)?.brain_path;
  return (
    <Card
      title={`Daily Standup${view ? ` — ${view.day}` : ""}`}
      actions={
        canManage && (
          <Button onClick={() => void run()} disabled={busy}>
            Susun standup sekarang
          </Button>
        )
      }
    >
      <div className="space-y-3" data-testid="standup-panel">
        <p className="text-xs text-slate-500" data-testid="standup-note">
          Disusun dari data runtime (tugas selesai, tugas terbuka, run gagal/menunggu) — bukan teks LLM.{" "}
          {view?.enabled ? "Otomatis tiap hari (OFFICE_DAILY_STANDUP=true)." : "Otomatis harian nonaktif (OFFICE_DAILY_STANDUP=false); jalankan manual."}
        </p>
        {error && <Alert>{error}</Alert>}
        {notice && <Alert tone="success">{notice}</Alert>}
        {brainPath && (
          <Link to={`/brain?path=${encodeURIComponent(brainPath)}`} className="text-sm text-indigo-300 hover:underline">
            Catatan standup di Brain →
          </Link>
        )}
        {view && view.reports.length === 0 ? (
          <p className="text-sm text-slate-500" data-testid="standup-empty">
            Belum ada standup hari ini.
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm" data-testid="standup-table">
              <thead className="text-xs text-slate-500">
                <tr>
                  <th className="py-1 pr-3 font-normal">AI Employee</th>
                  <th className="py-1 pr-3 font-normal">Kemarin</th>
                  <th className="py-1 pr-3 font-normal">Hari ini</th>
                  <th className="py-1 font-normal">Hambatan</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70 align-top">
                {view?.reports.map((r) => (
                  <tr key={r.employee_id} data-testid="standup-row">
                    <td className="py-1.5 pr-3 text-slate-200">
                      {r.name}
                      <span className="block text-xs text-slate-500">{r.title}</span>
                    </td>
                    <td className="py-1.5 pr-3 text-slate-300">{r.yesterday}</td>
                    <td className="py-1.5 pr-3 text-slate-300">{r.today}</td>
                    <td className={`py-1.5 ${r.blockers === "Tidak ada." ? "text-slate-500" : "text-amber-200"}`}>{r.blockers}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </Card>
  );
}
