import { useEffect, useState, type FormEvent } from "react";
import { api, ApiError } from "../../services/api";
import type { AgentTemplateInput, AIProvidersView, RiskLevel, ToolInfo } from "../../types/api";
import { Alert, Button } from "../ui";
import { RISK_LEVELS, splitList } from "./labels";

export interface ProfileValues extends AgentTemplateInput {
  key?: string;
  name?: string;
  provider?: string;
  model?: string;
}

interface Props {
  initial: ProfileValues;
  /** "template" menampilkan key & departemen; "employee" menampilkan nama, provider, model. */
  mode: "template" | "employee" | "new-template";
  submitLabel: string;
  onSubmit: (values: ProfileValues) => Promise<void>;
  onCancel: () => void;
}

const inputClass = "w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 outline-none focus:border-indigo-400";

let toolCache: ToolInfo[] | null = null;
const CUSTOM = "__custom__";

export function ProfileForm({ initial, mode, submitLabel, onSubmit, onCancel }: Props) {
  const [values, setValues] = useState<ProfileValues>(initial);
  const [skillsText, setSkillsText] = useState(initial.skills.join(", "));
  const [tools, setTools] = useState<ToolInfo[] | null>(toolCache);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [providers, setProviders] = useState<AIProvidersView | null>(null);
  const [manualModel, setManualModel] = useState(false);

  useEffect(() => {
    if (mode !== "employee") return;
    // Model yang terdeteksi lewat tombol test di Settings → pilihan model (key tidak pernah ikut)
    api.aiProviders
      .get()
      .then(setProviders)
      .catch(() => setProviders(null));
  }, [mode]);

  useEffect(() => {
    if (toolCache) return;
    api
      .tools()
      .then((list) => {
        toolCache = list;
        setTools(list);
      })
      .catch(() => setTools([]));
  }, []);

  function set<K extends keyof ProfileValues>(key: K, value: ProfileValues[K]) {
    setValues((v) => ({ ...v, [key]: value }));
  }

  const detectable = ["gemini", "anthropic", "ollama"].includes(values.provider ?? "");
  const providerState = detectable ? providers?.[values.provider as keyof AIProvidersView] : undefined;
  // Harga Gemini bisa diisi setelah test → status harga dihitung ulang dari daftar harga terbaru
  const detected = (providerState?.models ?? []).map((m) =>
    values.provider === "gemini" ? { ...m, priced: Boolean(providerState?.prices?.[m.id]) } : m,
  );
  const selected = detected.find((m) => m.id === values.model);

  function changeProvider(provider: string) {
    // model provider lama (mis. "mock-default") tidak berlaku untuk provider baru
    setValues((v) => ({ ...v, provider, model: provider === initial.provider ? initial.model : "" }));
    setManualModel(false);
  }

  function toggleTool(key: string) {
    set("tools", values.tools.includes(key) ? values.tools.filter((t) => t !== key) : [...values.tools, key]);
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    try {
      await onSubmit({ ...values, skills: splitList(skillsText) });
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Gagal menyimpan.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={(e) => void submit(e)} className="space-y-3 text-sm" data-testid="profile-form">
      {mode === "new-template" && (
        <label className="block">
          <span className="mb-1 block text-slate-400">Key (huruf kecil &amp; tanda hubung)</span>
          <input required pattern="[a-z0-9]+(-[a-z0-9]+)*" className={inputClass} value={values.key ?? ""} onChange={(e) => set("key", e.target.value)} />
        </label>
      )}
      {mode === "employee" && (
        <label className="block">
          <span className="mb-1 block text-slate-400">Nama</span>
          <input required maxLength={128} className={inputClass} value={values.name ?? ""} onChange={(e) => set("name", e.target.value)} />
        </label>
      )}
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="block">
          <span className="mb-1 block text-slate-400">Jabatan</span>
          <input required maxLength={128} className={inputClass} value={values.title} onChange={(e) => set("title", e.target.value)} />
        </label>
        {mode !== "employee" ? (
          <label className="block">
            <span className="mb-1 block text-slate-400">Departemen</span>
            <input maxLength={128} className={inputClass} value={values.department} onChange={(e) => set("department", e.target.value)} />
          </label>
        ) : (
          <label className="block">
            <span className="mb-1 block text-slate-400">Risiko maksimum yang boleh diajukan</span>
            <select className={inputClass} value={values.max_risk_level} onChange={(e) => set("max_risk_level", e.target.value as RiskLevel)}>
              {RISK_LEVELS.map((r) => (
                <option key={r}>{r}</option>
              ))}
            </select>
          </label>
        )}
      </div>
      {mode !== "employee" && (
        <label className="block">
          <span className="mb-1 block text-slate-400">Risiko maksimum yang boleh diajukan</span>
          <select className={inputClass} value={values.max_risk_level} onChange={(e) => set("max_risk_level", e.target.value as RiskLevel)}>
            {RISK_LEVELS.map((r) => (
              <option key={r}>{r}</option>
            ))}
          </select>
          <span className="mt-1 block text-xs text-slate-500">Bukan izin: setiap tindakan tetap dievaluasi Policy Engine; R3/R5 selalu butuh Manager.</span>
        </label>
      )}
      <label className="block">
        <span className="mb-1 block text-slate-400">Deskripsi</span>
        <input maxLength={2000} className={inputClass} value={values.description} onChange={(e) => set("description", e.target.value)} />
      </label>
      <label className="block">
        <span className="mb-1 block text-slate-400">System prompt</span>
        <textarea rows={6} maxLength={8000} className={`${inputClass} font-mono text-xs`} value={values.system_prompt} onChange={(e) => set("system_prompt", e.target.value)} />
        <span className="mt-1 block text-xs text-slate-500">Jangan menulis API key atau rahasia — teks dipindai dan ditolak bila berisi rahasia.</span>
      </label>
      <label className="block">
        <span className="mb-1 block text-slate-400">Skill (pisahkan dengan koma)</span>
        <input className={inputClass} value={skillsText} onChange={(e) => setSkillsText(e.target.value)} />
      </label>
      <fieldset>
        <legend className="mb-1 text-slate-400">Tools</legend>
        {tools === null ? (
          <p className="text-xs text-slate-500">Memuat katalog tool…</p>
        ) : (
          <div className="grid gap-1 sm:grid-cols-2">
            {tools.map((tool) => (
              <label key={tool.key} className="flex items-start gap-2 rounded border border-slate-800 px-2 py-1" title={tool.description}>
                <input type="checkbox" className="mt-0.5" checked={values.tools.includes(tool.key)} onChange={() => toggleTool(tool.key)} />
                <span>
                  <span className="text-slate-200">{tool.name}</span>{" "}
                  <span className="text-xs text-slate-500">
                    {tool.key} · {tool.risk_level} · aktif Phase {tool.available_phase}
                  </span>
                </span>
              </label>
            ))}
          </div>
        )}
      </fieldset>
      {mode === "employee" && (
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="block">
            <span className="mb-1 block text-slate-400">Provider AI</span>
            <select className={inputClass} value={values.provider} onChange={(e) => changeProvider(e.target.value)}>
              <option value="mock">mock (MOCK — tanpa biaya)</option>
              <option value="mock-alt">mock-alt (MOCK — tanpa biaya)</option>
              <option value="anthropic">anthropic (Claude — berbayar per token)</option>
              <option value="gemini">gemini (Google — berbayar per token)</option>
              <option value="ollama">ollama (model lokal — tanpa biaya)</option>
            </select>
            <span className="mt-1 block text-xs text-slate-500">
              API key diisi di Settings › Provider AI (atau .env backend), tidak pernah disimpan di browser. Biaya dicatat di
              Finance.
            </span>
          </label>
          <label className="block">
            <span className="mb-1 block text-slate-400">Model</span>
            {detected.length > 0 && !manualModel ? (
              <select
                className={inputClass}
                aria-label="Model"
                value={detected.some((m) => m.id === values.model) ? values.model : ""}
                onChange={(e) => (e.target.value === CUSTOM ? setManualModel(true) : set("model", e.target.value))}
              >
                <option value="">— pilih model —</option>
                {detected.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.id}
                    {m.priced === false ? " (belum ada harga)" : m.priced === null ? " (gratis)" : ""}
                  </option>
                ))}
                <option value={CUSTOM}>Lainnya — ketik manual…</option>
              </select>
            ) : (
              <input
                maxLength={128}
                className={inputClass}
                aria-label="Model"
                value={values.model ?? ""}
                placeholder={values.provider === "anthropic" ? "claude-opus-5-5" : values.provider === "ollama" ? "llama3.2" : values.provider === "gemini" ? "nama model Gemini" : "mock-default"}
                onChange={(e) => set("model", e.target.value)}
              />
            )}
            {detectable && !detected.length && (
              <span className="mt-1 block text-xs text-slate-500">Klik "Test &amp; deteksi model" di Settings agar daftar model muncul di sini.</span>
            )}
            {selected?.priced === false && (
              <span className="mt-1 block text-xs text-amber-300">
                Model ini belum punya harga — isi di Settings › Provider AI (klik "isi harga"), kalau tidak akan ditolak.
              </span>
            )}
            {manualModel && detected.length > 0 && (
              <button type="button" className="mt-1 text-xs text-indigo-300 underline" onClick={() => setManualModel(false)}>
                Pilih dari daftar model
              </button>
            )}
          </label>
        </div>
      )}
      {error && <Alert>{error}</Alert>}
      <div className="flex gap-2">
        <Button type="submit" variant="primary" disabled={busy}>
          {busy ? "Menyimpan…" : submitLabel}
        </Button>
        <Button onClick={onCancel} disabled={busy}>
          Batal
        </Button>
      </div>
    </form>
  );
}
