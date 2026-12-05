import { useCallback, useEffect, useState } from "react";
import { Alert, Button, Card, formatDateTime } from "../components/ui";
import { api } from "../services/api";
import type { AuditLogPage as Page } from "../types/api";

const PAGE_SIZE = 25;
const OUTCOME_STYLE = {
  success: "text-emerald-300",
  failure: "text-amber-300",
  denied: "text-rose-300",
} as const;
const OUTCOME_LABEL = { success: "Sukses", failure: "Gagal", denied: "Ditolak" } as const;

export function AuditLogPage() {
  const [filters, setFilters] = useState({ action: "", outcome: "", actor: "" });
  const [applied, setApplied] = useState(filters);
  const [offset, setOffset] = useState(0);
  const [page, setPage] = useState<Page | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [expanded, setExpanded] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setPage(await api.auditLogs({ ...applied, limit: PAGE_SIZE, offset }));
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Gagal memuat audit log.");
    }
  }, [applied, offset]);

  useEffect(() => {
    void load();
  }, [load]);

  const total = page?.total ?? 0;

  return (
    <div className="space-y-4">
      {error && <Alert>{error}</Alert>}
      <Card>
        <form
          className="flex flex-wrap items-end gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            setOffset(0);
            setApplied(filters);
          }}
        >
          <label className="text-sm">
            <span className="mb-1 block text-slate-400">Aksi (awalan)</span>
            <input
              value={filters.action}
              onChange={(e) => setFilters({ ...filters, action: e.target.value })}
              placeholder="mis. auth.login"
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5"
            />
          </label>
          <label className="text-sm">
            <span className="mb-1 block text-slate-400">Hasil</span>
            <select
              value={filters.outcome}
              onChange={(e) => setFilters({ ...filters, outcome: e.target.value })}
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5"
            >
              <option value="">Semua</option>
              <option value="success">Sukses</option>
              <option value="failure">Gagal</option>
              <option value="denied">Ditolak</option>
            </select>
          </label>
          <label className="text-sm">
            <span className="mb-1 block text-slate-400">Aktor</span>
            <input
              value={filters.actor}
              onChange={(e) => setFilters({ ...filters, actor: e.target.value })}
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5"
            />
          </label>
          <Button type="submit" variant="primary">
            Terapkan
          </Button>
          <Button onClick={() => void load()}>Muat ulang</Button>
        </form>
      </Card>

      <Card title={`${total} entri`}>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm" data-testid="audit-table">
            <thead className="text-xs uppercase text-slate-500">
              <tr>
                <th className="py-2 pr-4">Waktu</th>
                <th className="py-2 pr-4">Aktor</th>
                <th className="py-2 pr-4">Aksi</th>
                <th className="py-2 pr-4">Hasil</th>
                <th className="py-2 pr-4">IP</th>
                <th className="py-2">Detail</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800">
              {page?.items.map((entry) => (
                <tr key={entry.id} className="align-top">
                  <td className="whitespace-nowrap py-2 pr-4 text-slate-400">{formatDateTime(entry.created_at)}</td>
                  <td className="py-2 pr-4">
                    <div className="text-slate-200">{entry.actor_label || "—"}</div>
                    <div className="text-xs text-slate-500">{entry.actor_type}</div>
                  </td>
                  <td className="py-2 pr-4 font-mono text-xs text-slate-300">{entry.action}</td>
                  <td className={`py-2 pr-4 ${OUTCOME_STYLE[entry.outcome]}`}>{OUTCOME_LABEL[entry.outcome]}</td>
                  <td className="py-2 pr-4 text-slate-500">{entry.ip_address ?? "—"}</td>
                  <td className="py-2">
                    {Object.keys(entry.details).length > 0 ? (
                      <button
                        type="button"
                        className="text-xs text-indigo-300 hover:underline"
                        onClick={() => setExpanded(expanded === entry.id ? null : entry.id)}
                      >
                        {expanded === entry.id ? "Sembunyikan" : "Lihat"}
                      </button>
                    ) : (
                      <span className="text-slate-600">—</span>
                    )}
                    {expanded === entry.id && (
                      <pre className="mt-1 max-w-md overflow-x-auto rounded bg-slate-950 p-2 text-[11px] text-slate-400">
                        {JSON.stringify(entry.details, null, 2)}
                      </pre>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="mt-3 flex items-center justify-between text-xs text-slate-500">
          <span>
            {total === 0 ? "Tidak ada entri" : `${offset + 1}–${Math.min(offset + PAGE_SIZE, total)} dari ${total}`}
          </span>
          <div className="flex gap-2">
            <Button disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}>
              Sebelumnya
            </Button>
            <Button disabled={offset + PAGE_SIZE >= total} onClick={() => setOffset(offset + PAGE_SIZE)}>
              Berikutnya
            </Button>
          </div>
        </div>
      </Card>
    </div>
  );
}
