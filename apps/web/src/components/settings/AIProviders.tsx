import { useCallback, useEffect, useState } from "react";
import { api, ApiError } from "../../services/api";
import { useAuthStore } from "../../stores/authStore";
import type { AIProviderState, AIProvidersView, AIProviderTestResult, DetectedModel } from "../../types/api";
import { Alert, Button, Card, formatDateTime } from "../ui";

type Provider = "gemini" | "anthropic" | "ollama";

const INFO: Record<Provider, { title: string; hint: string }> = {
  gemini: {
    title: "Gemini (Google)",
    hint: "Buat API key di Google AI Studio. Berbayar per token sesuai harga yang Anda isi di bawah.",
  },
  anthropic: {
    title: "Claude (Anthropic)",
    hint: "Buat API key di Claude Console. Harga model Claude sudah ada di aplikasi.",
  },
  ollama: {
    title: "Ollama (model lokal)",
    hint: "Gratis, berjalan di komputer/server Anda. Tidak perlu API key.",
  },
};

const inputClass =
  "w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 outline-none focus:border-indigo-400";

function errorText(err: unknown, fallback: string): string {
  return err instanceof ApiError ? err.message : fallback;
}

function ModelList({ models, onPrice }: { models: DetectedModel[]; onPrice?: (id: string) => void }) {
  if (!models.length) return null;
  return (
    <ul className="max-h-48 space-y-1 overflow-auto rounded-lg border border-slate-800 p-2 text-xs" data-testid="detected-models">
      {models.map((m) => (
        <li key={m.id} className="flex items-center justify-between gap-2">
          <span className="font-mono text-slate-200">{m.id}</span>
          {m.priced === null && <span className="text-emerald-300">gratis</span>}
          {m.priced === true && <span className="text-emerald-300">harga ada</span>}
          {m.priced === false &&
            (onPrice ? (
              <button type="button" className="text-amber-300 underline" onClick={() => onPrice(m.id)}>
                isi harga
              </button>
            ) : (
              <span className="text-amber-300">belum ada harga</span>
            ))}
        </li>
      ))}
    </ul>
  );
}

function PriceEditor({
  state,
  canManage,
  prefill,
  onSaved,
}: {
  state: AIProviderState;
  canManage: boolean;
  prefill: string;
  onSaved: (view: AIProvidersView) => void;
}) {
  const fromSettings = new Set(state.prices_from_settings ?? []);
  const [model, setModel] = useState("");
  const [priceIn, setPriceIn] = useState("");
  const [priceOut, setPriceOut] = useState("");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (prefill) setModel(prefill);
  }, [prefill]);

  function settingsPrices(): Record<string, [number, number]> {
    const all = state.prices ?? {};
    return Object.fromEntries(Object.entries(all).filter(([m]) => fromSettings.has(m)));
  }

  async function save(next: Record<string, [number, number]>) {
    try {
      onSaved(await api.aiProviders.update("gemini", { gemini_prices: next }));
      setError(null);
      setModel("");
      setPriceIn("");
      setPriceOut("");
    } catch (err) {
      setError(errorText(err, "Gagal menyimpan harga."));
    }
  }

  const entries = Object.entries(state.prices ?? {});
  return (
    <div className="space-y-2">
      <p className="text-xs text-slate-400">
        Harga per <b>1 juta token</b> (USD), salin dari halaman harga resmi Google. Model tanpa harga ditolak agar biaya tidak
        tercatat 0 diam-diam. Paket gratis boleh diisi 0.
      </p>
      {entries.length > 0 && (
        <table className="w-full text-xs" data-testid="gemini-prices">
          <thead className="text-slate-500">
            <tr>
              <th className="text-left font-normal">Model</th>
              <th className="text-right font-normal">Input</th>
              <th className="text-right font-normal">Output</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {entries.map(([m, [pin, pout]]) => (
              <tr key={m}>
                <td className="font-mono text-slate-200">{m}</td>
                <td className="text-right">{pin}</td>
                <td className="text-right">{pout}</td>
                <td className="text-right">
                  {fromSettings.has(m) && canManage ? (
                    <button
                      type="button"
                      className="text-rose-300 underline"
                      onClick={() => {
                        const next = settingsPrices();
                        delete next[m];
                        void save(next);
                      }}
                    >
                      hapus
                    </button>
                  ) : (
                    !fromSettings.has(m) && <span className="text-slate-500">.env</span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {canManage && (
        <form
          className="space-y-2"
          onSubmit={(e) => {
            e.preventDefault();
            const pin = Number(priceIn);
            const pout = Number(priceOut);
            if (!model.trim() || priceIn === "" || priceOut === "" || Number.isNaN(pin) || Number.isNaN(pout)) {
              setError("Isi nama model, harga input, dan harga output.");
              return;
            }
            void save({ ...settingsPrices(), [model.trim()]: [pin, pout] });
          }}
        >
          <input className={inputClass} aria-label="Model harga" placeholder="nama model" value={model} onChange={(e) => setModel(e.target.value)} />
          <div className="grid grid-cols-[1fr_1fr_auto] gap-2">
            <input className={inputClass} aria-label="Harga input" placeholder="harga input" inputMode="decimal" value={priceIn} onChange={(e) => setPriceIn(e.target.value)} />
            <input className={inputClass} aria-label="Harga output" placeholder="harga output" inputMode="decimal" value={priceOut} onChange={(e) => setPriceOut(e.target.value)} />
            <Button type="submit">Simpan harga</Button>
          </div>
        </form>
      )}
      {error && <Alert>{error}</Alert>}
    </div>
  );
}

function ProviderPanel({
  provider,
  state,
  canManage,
  onSaved,
}: {
  provider: Provider;
  state: AIProviderState;
  canManage: boolean;
  onSaved: (view: AIProvidersView) => void;
}) {
  const [key, setKey] = useState("");
  const [baseUrl, setBaseUrl] = useState(state.base_url ?? "");
  const [busy, setBusy] = useState<"save" | "test" | "clear" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [result, setResult] = useState<AIProviderTestResult | null>(null);
  const [pricePrefill, setPricePrefill] = useState("");
  const needsKey = provider !== "ollama";

  async function run<T>(kind: "save" | "test" | "clear", fn: () => Promise<T>): Promise<T | undefined> {
    setBusy(kind);
    setError(null);
    setNotice(null);
    try {
      return await fn();
    } catch (err) {
      setError(errorText(err, "Permintaan gagal."));
      return undefined;
    } finally {
      setBusy(null);
    }
  }

  async function save() {
    const body = needsKey ? { api_key: key.trim() } : { ollama_base_url: baseUrl.trim() };
    const view = await run("save", () => api.aiProviders.update(provider, body));
    if (view) {
      onSaved(view);
      setKey("");
      setNotice(needsKey ? "API key disimpan (terenkripsi di backend)." : "URL Ollama disimpan.");
    }
  }

  async function clear() {
    if (!window.confirm(`Hapus API key ${INFO[provider].title} dari Settings? (.env tetap berlaku bila diisi)`)) return;
    const view = await run("clear", () => api.aiProviders.update(provider, { clear_key: true }));
    if (view) {
      onSaved(view);
      setResult(null);
      setNotice("API key dihapus dari Settings.");
    }
  }

  async function test() {
    const body = needsKey ? (key.trim() ? { api_key: key.trim() } : {}) : baseUrl.trim() ? { ollama_base_url: baseUrl.trim() } : {};
    const res = await run("test", () => api.aiProviders.test(provider, body));
    if (res) {
      setResult(res);
      if (res.ok) onSaved(await api.aiProviders.get());
    }
  }

  const models = result?.ok ? result.models : state.models;
  const canTest = needsKey ? Boolean(key.trim() || state.has_key) : true;

  return (
    <div className="space-y-3 rounded-lg border border-slate-800 p-3" data-testid={`ai-provider-${provider}`}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h4 className="text-sm font-medium text-slate-200">{INFO[provider].title}</h4>
        {needsKey && (
          <span className={`text-xs ${state.has_key ? "text-emerald-300" : "text-slate-500"}`} data-testid={`key-status-${provider}`}>
            {state.has_key
              ? `Key tersimpan ${state.key_hint ?? ""} (${state.key_source === "settings" ? "dari Settings" : "dari .env"})`
              : "Belum ada API key"}
          </span>
        )}
      </div>
      <p className="text-xs text-slate-500">{INFO[provider].hint}</p>

      {canManage && needsKey && (
        <label className="block text-sm">
          <span className="mb-1 block text-slate-400">{state.has_key ? "Ganti API key" : "API key"}</span>
          <input
            type="password"
            autoComplete="off"
            spellCheck={false}
            className={inputClass}
            aria-label={`API key ${INFO[provider].title}`}
            placeholder={state.has_key ? "kosongkan bila tidak diganti" : "tempel API key di sini"}
            value={key}
            onChange={(e) => setKey(e.target.value)}
          />
        </label>
      )}
      {canManage && !needsKey && (
        <label className="block text-sm">
          <span className="mb-1 block text-slate-400">URL server Ollama</span>
          <input className={inputClass} aria-label="URL server Ollama" value={baseUrl} onChange={(e) => setBaseUrl(e.target.value)} />
        </label>
      )}

      {canManage && (
        <div className="flex flex-wrap gap-2">
          <Button onClick={() => void test()} disabled={busy !== null || !canTest} data-testid={`test-${provider}`}>
            {busy === "test" ? "Menguji…" : "Test & deteksi model"}
          </Button>
          <Button variant="primary" onClick={() => void save()} disabled={busy !== null || (needsKey ? !key.trim() : !baseUrl.trim())}>
            {busy === "save" ? "Menyimpan…" : needsKey ? "Simpan key" : "Simpan URL"}
          </Button>
          {needsKey && state.key_source === "settings" && (
            <Button variant="danger" onClick={() => void clear()} disabled={busy !== null}>
              Hapus key
            </Button>
          )}
        </div>
      )}
      {!canManage && <p className="text-xs text-slate-500">Hanya Manager yang dapat mengubah atau menguji kredensial.</p>}

      {error && <Alert>{error}</Alert>}
      {notice && <Alert tone="success">{notice}</Alert>}
      {result && (
        <Alert tone={result.ok ? "success" : "error"}>
          <span data-testid={`test-result-${provider}`}>{result.message}</span>
        </Alert>
      )}
      {models.length > 0 && (
        <div className="space-y-1">
          <p className="text-xs text-slate-400">
            Model terdeteksi{state.tested_at && !result ? ` (test terakhir ${formatDateTime(state.tested_at)})` : ""} — dipakai sebagai
            pilihan di form AI Employees:
          </p>
          <ModelList models={models} onPrice={provider === "gemini" && canManage ? setPricePrefill : undefined} />
        </div>
      )}
      {provider === "gemini" && <PriceEditor state={state} canManage={canManage} prefill={pricePrefill} onSaved={onSaved} />}
    </div>
  );
}

export function AIProvidersCard() {
  const canManage = useAuthStore((s) => s.can("settings:manage"));
  const [view, setView] = useState<AIProvidersView | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setView(await api.aiProviders.get());
      setError(null);
    } catch (err) {
      setError(errorText(err, "Gagal memuat provider AI."));
    }
  }, []);
  useEffect(() => {
    void load();
  }, [load]);

  return (
    <Card title="Provider AI — API key & model">
      <p className="mb-3 text-xs text-slate-500">
        API key dikirim sekali ke backend dan disimpan <b>terenkripsi</b>; dashboard tidak pernah menerima key kembali (hanya 4
        karakter terakhir). Nilai di sini mengalahkan <code>.env</code>. Tombol test hanya meminta daftar model — gratis, tanpa
        token. Setelah itu pilih provider &amp; model per karyawan di halaman AI Employees.
      </p>
      {error && <Alert>{error}</Alert>}
      {view && (
        <div className="grid gap-3 xl:grid-cols-3">
          {(["gemini", "anthropic", "ollama"] as Provider[]).map((p) => (
            <ProviderPanel key={p} provider={p} state={view[p]} canManage={canManage} onSaved={setView} />
          ))}
        </div>
      )}
    </Card>
  );
}
