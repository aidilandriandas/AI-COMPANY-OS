import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { CURRENT_PHASE } from "../App";
import { Alert, Card } from "../components/ui";
import { api, ApiError } from "../services/api";
import { useMissionStore } from "../stores/missionStore";
import type { ConnectionState, IntegrationConnection, IntegrationsOverview } from "../types/api";

export const STATE_LABEL: Record<ConnectionState, string> = {
  connected: "Terhubung",
  configured: "Dikonfigurasi",
  mock: "MOCK",
  local: "Lokal",
  manual: "Manual",
  available: "Tersedia",
  missing: "Tidak ditemukan",
  not_configured: "Belum dikonfigurasi",
  not_implemented: "Belum didukung",
};

const STATE_TONE: Record<ConnectionState, string> = {
  connected: "border-emerald-500/50 text-emerald-200",
  configured: "border-emerald-500/50 text-emerald-200",
  local: "border-sky-500/50 text-sky-200",
  available: "border-sky-500/50 text-sky-200",
  mock: "border-amber-500/60 bg-amber-500/10 font-semibold text-amber-300",
  manual: "border-slate-500 text-slate-300",
  missing: "border-rose-500/50 text-rose-200",
  not_configured: "border-slate-600 text-slate-400",
  not_implemented: "border-slate-600 text-slate-400",
};

const CATEGORIES: { key: IntegrationConnection["category"]; title: string }[] = [
  { key: "ai", title: "Provider AI" },
  { key: "publishing", title: "Publishing & deploy" },
  { key: "system", title: "Tool sistem" },
];

const RISK_TONE: Record<string, string> = {
  R0: "text-slate-300",
  R1: "text-slate-300",
  R2: "text-sky-200",
  R3: "text-amber-200",
  R4: "text-rose-200",
  R5: "text-rose-200",
};

/** Integrations & Tools: status koneksi nyata, registry tool, dan siapa memegang tool di misi terpilih. */
export function IntegrationsPage() {
  const missionId = useMissionStore((s) => s.selectedId);
  const [data, setData] = useState<IntegrationsOverview | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setData(await api.integrations(missionId));
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Gagal memuat integrasi.");
    }
  }, [missionId]);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <div className="space-y-4">
      {error && <Alert>{error}</Alert>}
      <p className="text-xs text-slate-500" data-testid="integrations-note">
        Halaman ini hanya melaporkan keadaan nyata. Koneksi diatur di tempat aslinya: provider AI di .env backend (rahasia tidak pernah dikirim ke
        browser), akun platform lewat OAuth resmi di Publishing Center, tool AI Employee di Employee Center.
      </p>
      <div className="grid gap-4 xl:grid-cols-3">
        {CATEGORIES.map((cat) => (
          <Card key={cat.key} title={cat.title}>
            <ul className="divide-y divide-slate-800/70" data-testid={`connections-${cat.key}`}>
              {data?.connections
                .filter((c) => c.category === cat.key)
                .map((c) => (
                  <li key={c.key} className="py-2 text-sm" data-testid="connection">
                    <div className="flex items-start justify-between gap-2">
                      <span className="text-slate-200">{c.name}</span>
                      <span className={`shrink-0 rounded border px-1.5 py-0.5 text-xs ${STATE_TONE[c.state]}`} data-testid="connection-state">
                        {STATE_LABEL[c.state]}
                      </span>
                    </div>
                    <p className="text-xs text-slate-400">{c.detail}</p>
                    <p className="text-xs text-slate-500">
                      Atur: {c.configure}
                      {c.link && (
                        <>
                          {" · "}
                          <Link to={c.link} className="text-indigo-300 hover:underline">
                            buka →
                          </Link>
                        </>
                      )}
                    </p>
                  </li>
                ))}
            </ul>
          </Card>
        ))}
      </div>
      <Card title={missionId ? "Tool registry — misi terpilih + Executive" : "Tool registry — semua misi"}>
        <p className="mb-2 text-xs text-slate-500">
          Tool dipasang per AI Employee di Employee Center. Memasang tool bukan izin: setiap pemanggilan tetap lewat Policy Engine sesuai tingkat risikonya.
        </p>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm" data-testid="tools-table">
            <thead className="text-xs text-slate-500">
              <tr>
                <th className="py-1 pr-3 font-normal">Tool</th>
                <th className="py-1 pr-3 font-normal">Risiko</th>
                <th className="py-1 pr-3 font-normal">Tersedia sejak</th>
                <th className="py-1 font-normal">Dipasang ke</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70 align-top">
              {data?.tools.map((t) => (
                <tr key={t.key} data-testid="tool-row">
                  <td className="py-1.5 pr-3">
                    <span className="text-slate-200">{t.name}</span> <span className="font-mono text-xs text-slate-500">{t.key}</span>
                    <span className="block text-xs text-slate-400">{t.description}</span>
                  </td>
                  <td className={`py-1.5 pr-3 font-mono text-xs ${RISK_TONE[t.risk_level] ?? "text-slate-300"}`}>{t.risk_level}</td>
                  <td className="py-1.5 pr-3 text-slate-400">
                    Phase {t.available_phase}
                    {t.available_phase > CURRENT_PHASE && (
                      <span className="block text-xs text-amber-300" data-testid="tool-declared-only">
                        Dideklarasikan saja — belum dieksekusi
                      </span>
                    )}
                  </td>
                  <td className="py-1.5">
                    {t.employees === 0 ? (
                      <span className="text-slate-500">—</span>
                    ) : (
                      <>
                        <button
                          type="button"
                          className="text-indigo-300 hover:underline"
                          aria-expanded={open === t.key}
                          onClick={() => setOpen((k) => (k === t.key ? null : t.key))}
                        >
                          {t.employees} AI Employee
                        </button>
                        {open === t.key && (
                          <ul className="mt-1 space-y-0.5 text-xs text-slate-400" data-testid="tool-holders">
                            {t.holders.map((h) => (
                              <li key={h.id}>
                                {h.name} · {h.title} · {h.mission}
                              </li>
                            ))}
                            {t.employees > t.holders.length && <li>… dan {t.employees - t.holders.length} lainnya</li>}
                          </ul>
                        )}
                      </>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <Link to="/employees" className="mt-2 inline-block text-sm text-indigo-300 hover:underline">
          Atur tool per AI Employee di Employee Center →
        </Link>
      </Card>
    </div>
  );
}
