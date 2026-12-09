import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { ContentStatusBadge, formatBytes, MockTag, QcScore } from "../components/content/ContentParts";
import { RealtimeBadge } from "../components/orchestration/RunParts";
import { DocumentsView, MvpView, PagesView, SiteDownloads, SitePreview } from "../components/projects/ProjectParts";
import { Alert, Button, Card, formatDateTime } from "../components/ui";
import { useAutoRefresh } from "../hooks/useAutoRefresh";
import { api, ApiError } from "../services/api";
import { useRealtime } from "../services/realtime";
import { useAuthStore } from "../stores/authStore";
import { useMissionStore } from "../stores/missionStore";
import type { ContentDetail, ContentFactInput, ProjectDetail, ProjectKind, ProjectSummary, ProjectTools, TrafficReport } from "../types/api";
import { TabBody } from "./LibraryPage";

const EMPTY_FACT: ContentFactInput = { claim: "", source_url: "", source_title: "", important: true };
const TEMPLATE: Record<ProjectKind, string> = { website: "website-growth", startup: "startup-builder" };
const KIND_LABEL: Record<ProjectKind, string> = { website: "Website + Growth", startup: "Startup Builder" };
const SOCIAL: { key: string; label: string }[] = [
  { key: "x", label: "X (Twitter)" },
  { key: "linkedin", label: "LinkedIn" },
  { key: "facebook_page", label: "Facebook Page" },
  { key: "instagram_post", label: "Instagram (feed)" },
];
const inputCls = "mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1.5";

// ---------------------------------------------------------------------------- tools

function ToolsCard({ tools }: { tools: ProjectTools | null }) {
  if (!tools) return <Card title="Alat Website & Startup">Memuat…</Card>;
  return (
    <Card title="Alat Website & Startup">
      <div className="grid gap-2 text-xs text-slate-300 sm:grid-cols-2 xl:grid-cols-4" data-testid="project-tools">
        <div>
          <div className="text-slate-500">Builder situs</div>
          <span className="text-emerald-300">{tools.site_builder.name}</span> · HTML statis tanpa JS pihak ketiga
        </div>
        <div>
          <div className="text-slate-500">Artikel · dokumen · MVP · promosi</div>
          <MockTag /> template (tanpa LLM) — hanya dari fakta bersumber
        </div>
        <div>
          <div className="text-slate-500">Repository & test MVP</div>
          <span className={tools.git.available ? "text-emerald-300" : "text-amber-300"}>git {tools.git.available ? "tersedia" : "tidak ada"}</span>
          {" · "}
          <span className={tools.node.available ? "text-emerald-300" : "text-amber-300"}>
            {tools.node.available ? `Node ${tools.node.version}` : "Node.js tidak ada (test MVP tidak dijalankan)"}
          </span>
        </div>
        <div data-testid="netlify-tool">
          <div className="text-slate-500">Deploy</div>
          {tools.netlify.configured ? (
            <span className="text-emerald-300">Netlify API siap (token di .env backend)</span>
          ) : (
            <span className="text-amber-300">NETLIFY_AUTH_TOKEN kosong — deploy MOCK / manual (ZIP)</span>
          )}
          <div className="text-slate-500">Storage: {formatBytes(tools.storage_bytes)}</div>
        </div>
      </div>
    </Card>
  );
}

// ---------------------------------------------------------------------------- create form

function FactRows({ facts, onChange, label }: { facts: ContentFactInput[]; onChange: (f: ContentFactInput[]) => void; label: string }) {
  const set = (i: number, patch: Partial<ContentFactInput>) => onChange(facts.map((f, j) => (j === i ? { ...f, ...patch } : f)));
  return (
    <div className="space-y-1.5">
      {facts.map((f, i) => (
        <div key={i} className="grid gap-1.5 md:grid-cols-[2fr_1.4fr_1fr_auto_auto]">
          <input aria-label={`${label} klaim ${i + 1}`} placeholder="Klaim fakta" value={f.claim} maxLength={400} onChange={(e) => set(i, { claim: e.target.value })}
            className="rounded border border-slate-700 bg-slate-950 px-2 py-1 text-xs" />
          <input aria-label={`${label} URL sumber ${i + 1}`} placeholder="https://sumber…" value={f.source_url} maxLength={500} onChange={(e) => set(i, { source_url: e.target.value })}
            className="rounded border border-slate-700 bg-slate-950 px-2 py-1 text-xs" />
          <input aria-label={`${label} judul sumber ${i + 1}`} placeholder="Nama sumber" value={f.source_title} maxLength={200} onChange={(e) => set(i, { source_title: e.target.value })}
            className="rounded border border-slate-700 bg-slate-950 px-2 py-1 text-xs" />
          <label className="flex items-center gap-1 text-[11px] text-slate-400">
            <input type="checkbox" checked={f.important} onChange={(e) => set(i, { important: e.target.checked })} /> penting
          </label>
          <Button type="button" onClick={() => onChange(facts.filter((_, j) => j !== i))} aria-label={`Hapus ${label} fakta ${i + 1}`} disabled={facts.length <= 1}>
            ✕
          </Button>
        </div>
      ))}
      <Button type="button" onClick={() => onChange([...facts, { ...EMPTY_FACT }])} disabled={facts.length >= 6}>
        + Fakta
      </Button>
    </div>
  );
}

interface ArticleDraft {
  title: string;
  summary: string;
  facts: ContentFactInput[];
}

function CreateForm({ kind, onCreated, onCancel }: { kind: ProjectKind; onCreated: (d: ProjectDetail) => void; onCancel: () => void }) {
  const { missions, selectedId } = useMissionStore();
  const eligible = missions.filter((m) => m.template_key === TEMPLATE[kind] && m.status === "running");
  const [missionId, setMissionId] = useState(eligible.find((m) => m.id === selectedId)?.id ?? eligible[0]?.id ?? "");
  const [name, setName] = useState("");
  const [tagline, setTagline] = useState("");
  const [description, setDescription] = useState("");
  const [baseUrl, setBaseUrl] = useState("");
  const [email, setEmail] = useState("");
  const [articles, setArticles] = useState<ArticleDraft[]>([{ title: "", summary: "", facts: [{ ...EMPTY_FACT }] }]);
  const [problem, setProblem] = useState("");
  const [solution, setSolution] = useState("");
  const [audience, setAudience] = useState("");
  const [differentiation, setDifferentiation] = useState("");
  const [revenue, setRevenue] = useState("");
  const [features, setFeatures] = useState([{ title: "", description: "" }]);
  const [facts, setFacts] = useState<ContentFactInput[]>([{ ...EMPTY_FACT }]);
  const [social, setSocial] = useState<Set<string>>(new Set(["x", "linkedin"]));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    const clean = (list: ContentFactInput[]) => list.filter((f) => f.claim.trim());
    try {
      const created = await api.projects.create(missionId, {
        kind,
        name,
        tagline,
        description,
        topic: "",
        base_url: baseUrl,
        contact_email: email,
        articles: kind === "website" ? articles.filter((a) => a.title.trim()).map((a) => ({ ...a, facts: clean(a.facts) })) : [],
        problem,
        solution,
        audience,
        differentiation,
        revenue_model: revenue,
        features: features.filter((f) => f.title.trim()),
        facts: kind === "startup" ? clean(facts) : [],
        platforms: ["website", ...SOCIAL.map((s) => s.key).filter((k) => social.has(k))],
      });
      onCreated(created);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Gagal membuat proyek.");
    } finally {
      setBusy(false);
    }
  }

  if (!eligible.length) {
    return (
      <Card title={`Proyek ${KIND_LABEL[kind]}`}>
        <Alert tone="info">
          Belum ada misi <b>{KIND_LABEL[kind]}</b> yang berjalan. Buat misi dari template {KIND_LABEL[kind]} di Mission Center, minta AI CEO menyusun
          rencana, lalu approve — tim akan direkrut otomatis.
        </Alert>
        <div className="mt-2">
          <Button onClick={onCancel}>Tutup</Button>
        </div>
      </Card>
    );
  }

  return (
    <Card title={kind === "website" ? "Website baru" : "Ide startup baru"}>
      <form onSubmit={submit} className="space-y-3 text-sm" data-testid="project-form">
        <div className="grid gap-3 md:grid-cols-2">
          <label className="block">
            <span className="text-xs text-slate-400">Misi</span>
            <select aria-label="Misi proyek" value={missionId} onChange={(e) => setMissionId(e.target.value)} className={inputCls}>
              {eligible.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.name}
                </option>
              ))}
            </select>
          </label>
          <label className="block">
            <span className="text-xs text-slate-400">{kind === "website" ? "Nama situs" : "Nama startup"}</span>
            <input aria-label="Nama" required minLength={3} maxLength={80} value={name} onChange={(e) => setName(e.target.value)} className={inputCls} />
          </label>
          <label className="block">
            <span className="text-xs text-slate-400">Tagline</span>
            <input aria-label="Tagline" maxLength={160} value={tagline} onChange={(e) => setTagline(e.target.value)} className={inputCls} />
          </label>
          <label className="block">
            <span className="text-xs text-slate-400">Alamat situs (opsional, untuk sitemap/canonical)</span>
            <input aria-label="Alamat situs" placeholder="https://contoh.netlify.app" maxLength={200} value={baseUrl} onChange={(e) => setBaseUrl(e.target.value)} className={inputCls} />
          </label>
          {kind === "website" ? (
            <label className="block md:col-span-2">
              <span className="text-xs text-slate-400">Deskripsi situs</span>
              <input aria-label="Deskripsi" maxLength={300} value={description} onChange={(e) => setDescription(e.target.value)} className={inputCls} />
            </label>
          ) : (
            <label className="block md:col-span-2">
              <span className="text-xs text-slate-400">Email kontak di landing page (opsional)</span>
              <input aria-label="Email kontak" type="email" maxLength={254} value={email} onChange={(e) => setEmail(e.target.value)} className={inputCls} />
            </label>
          )}
        </div>

        {kind === "website" ? (
          <div className="space-y-2">
            <div className="text-xs text-slate-400">Artikel — setiap fakta wajib punya URL sumber agar bisa ditulis (penulis tidak mengarang)</div>
            {articles.map((a, i) => (
              <div key={i} className="space-y-1.5 rounded border border-slate-800 p-2">
                <div className="flex gap-2">
                  <input aria-label={`Judul artikel ${i + 1}`} placeholder={`Judul artikel ${i + 1}`} required minLength={3} maxLength={120} value={a.title}
                    onChange={(e) => setArticles((list) => list.map((x, j) => (j === i ? { ...x, title: e.target.value } : x)))}
                    className="flex-1 rounded border border-slate-700 bg-slate-950 px-2 py-1" />
                  <Button type="button" onClick={() => setArticles((list) => list.filter((_, j) => j !== i))} disabled={articles.length <= 1} aria-label={`Hapus artikel ${i + 1}`}>
                    ✕
                  </Button>
                </div>
                <FactRows label={`Artikel ${i + 1}`} facts={a.facts} onChange={(f) => setArticles((list) => list.map((x, j) => (j === i ? { ...x, facts: f } : x)))} />
              </div>
            ))}
            <Button type="button" onClick={() => setArticles((l) => [...l, { title: "", summary: "", facts: [{ ...EMPTY_FACT }] }])} disabled={articles.length >= 20}>
              + Artikel
            </Button>
          </div>
        ) : (
          <div className="space-y-2">
            <div className="grid gap-3 md:grid-cols-2">
              {(
                [
                  ["Masalah", problem, setProblem, true],
                  ["Solusi", solution, setSolution, true],
                  ["Target pengguna", audience, setAudience, true],
                  ["Pembeda dari alternatif", differentiation, setDifferentiation, false],
                  ["Model pendapatan", revenue, setRevenue, false],
                ] as const
              ).map(([label, value, set, required]) => (
                <label key={label} className="block">
                  <span className="text-xs text-slate-400">{label}</span>
                  <input aria-label={label} required={required} maxLength={400} value={value} onChange={(e) => set(e.target.value)} className={inputCls} />
                </label>
              ))}
            </div>
            <div className="text-xs text-slate-400">Fitur MVP (menjadi user story PRD & layar prototipe)</div>
            {features.map((f, i) => (
              <div key={i} className="grid gap-1.5 md:grid-cols-[1fr_2fr_auto]">
                <input aria-label={`Fitur ${i + 1}`} placeholder="Nama fitur" maxLength={80} value={f.title}
                  onChange={(e) => setFeatures((l) => l.map((x, j) => (j === i ? { ...x, title: e.target.value } : x)))}
                  className="rounded border border-slate-700 bg-slate-950 px-2 py-1 text-xs" />
                <input aria-label={`Deskripsi fitur ${i + 1}`} placeholder="Manfaat untuk pengguna" maxLength={240} value={f.description}
                  onChange={(e) => setFeatures((l) => l.map((x, j) => (j === i ? { ...x, description: e.target.value } : x)))}
                  className="rounded border border-slate-700 bg-slate-950 px-2 py-1 text-xs" />
                <Button type="button" onClick={() => setFeatures((l) => l.filter((_, j) => j !== i))} disabled={features.length <= 1} aria-label={`Hapus fitur ${i + 1}`}>
                  ✕
                </Button>
              </div>
            ))}
            <Button type="button" onClick={() => setFeatures((l) => [...l, { title: "", description: "" }])} disabled={features.length >= 8}>
              + Fitur
            </Button>
            <div className="text-xs text-slate-400">Fakta pasar (dengan sumber)</div>
            <FactRows label="Pasar" facts={facts} onChange={setFacts} />
          </div>
        )}

        <fieldset className="text-xs text-slate-300">
          <legend className="mb-1 text-slate-400">Promosi (posting disiapkan tim, tayang hanya setelah approval)</legend>
          <div className="flex flex-wrap gap-3">
            <span className="text-slate-500">Website (deploy) ✓</span>
            {SOCIAL.map((s) => (
              <label key={s.key} className="flex items-center gap-1">
                <input
                  type="checkbox"
                  checked={social.has(s.key)}
                  onChange={() =>
                    setSocial((prev) => {
                      const next = new Set(prev);
                      if (next.has(s.key)) next.delete(s.key);
                      else next.add(s.key);
                      return next;
                    })
                  }
                />
                {s.label}
              </label>
            ))}
          </div>
        </fieldset>
        {error && <Alert>{error}</Alert>}
        <div className="flex gap-2">
          <Button variant="primary" type="submit" disabled={busy || !missionId} data-testid="submit-project">
            {busy ? "Membuat…" : "Mulai produksi"}
          </Button>
          <Button type="button" onClick={onCancel}>
            Batal
          </Button>
        </div>
      </form>
    </Card>
  );
}

// ---------------------------------------------------------------------------- detail

type ProjectTab = "progress" | "pages" | "documents" | "mvp" | "facts" | "qc" | "promo" | "assets" | "deploy" | "versions";

function tabsFor(kind: ProjectKind): Partial<Record<ProjectTab, string>> {
  return kind === "website"
    ? { progress: "Progres", pages: "Halaman & artikel", facts: "Fakta & sumber", qc: "QA", promo: "Promosi", assets: "Aset", deploy: "Deploy & trafik", versions: "Versi" }
    : { progress: "Progres", documents: "Dokumen", mvp: "Kode MVP", pages: "Landing page", facts: "Fakta pasar", qc: "QA", promo: "Promosi", assets: "Aset", deploy: "Deploy & trafik", versions: "Versi" };
}

function PromoView({ item }: { item: ProjectDetail }) {
  const platforms = item.platform_metadata.platforms;
  if (!platforms) return <p className="text-sm text-slate-500">Posting promosi dibuat setelah QA lulus.</p>;
  return (
    <div className="space-y-2 text-sm" data-testid="project-promo">
      <p className="text-xs text-slate-500">
        <MockTag /> Copywriter MOCK (template). <code>{"{url}"}</code> diganti URL situs yang sudah online tepat saat posting. Edit teks di Approval
        Center.
      </p>
      {Object.entries(platforms).map(([key, p]) => (
        <div key={key} className="rounded border border-slate-800 p-2">
          <div className="text-xs font-medium text-slate-300">{p.label}</div>
          {p.title && <div className="text-slate-100">{p.title}</div>}
          <pre className="mt-1 whitespace-pre-wrap font-sans text-xs text-slate-400">{p.caption}</pre>
        </div>
      ))}
    </div>
  );
}

function DeployView({ item }: { item: ProjectDetail }) {
  const [report, setReport] = useState<TrafficReport | null>(null);
  useEffect(() => {
    api.projects.report(item.id).then(setReport).catch(() => setReport(null));
  }, [item.id, item.status]);
  return (
    <div className="space-y-3 text-sm" data-testid="project-deploy">
      <Alert tone="info">
        Deploy publik & posting media sosial adalah tindakan R3: hanya berjalan setelah Manager menyetujui di{" "}
        <Link to="/approvals" className="underline">
          Approval Center
        </Link>
        , lalu dieksekusi Publishing Center (MOCK, Netlify API, atau manual).
      </Alert>
      {item.site_url ? (
        <div>
          Situs online:{" "}
          <a href={item.site_url} target="_blank" rel="noopener noreferrer" className="text-indigo-300 hover:underline" data-testid="site-url">
            {item.site_url}
          </a>
        </div>
      ) : (
        <div className="text-slate-400">Belum ada situs online.</div>
      )}
      {report && (
        <>
          <table className="w-full text-left text-xs">
            <thead className="text-slate-500">
              <tr>
                <th className="py-1 font-normal">Platform</th>
                <th className="py-1 font-normal">Status</th>
                <th className="py-1 font-normal">Waktu</th>
                <th className="py-1 font-normal">Tautan</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800">
              {[...report.deploys, ...report.posts].map((r, i) => (
                <tr key={i}>
                  <td className="py-1">
                    {r.label} {r.mock && <MockTag />}
                  </td>
                  <td className="py-1 text-slate-300">
                    {r.status} · {r.mode}
                  </td>
                  <td className="py-1 text-slate-400">{formatDateTime(r.published_at ?? r.scheduled_at)}</td>
                  <td className="py-1">{r.url ? <a className="text-indigo-300 hover:underline" href={r.url} target="_blank" rel="noopener noreferrer">{r.url}</a> : "—"}</td>
                </tr>
              ))}
              {!report.deploys.length && !report.posts.length && (
                <tr>
                  <td colSpan={4} className="py-2 text-slate-500">
                    Belum ada job deploy/posting.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
          <p className="text-xs text-amber-200/80" data-testid="traffic-note">
            {report.note}
          </p>
        </>
      )}
    </div>
  );
}

function DetailPanel({ id, onClose, onChanged }: { id: string; onClose: () => void; onChanged: () => void }) {
  const canManage = useAuthStore((s) => s.can("missions:manage"));
  const [item, setItem] = useState<ProjectDetail | null>(null);
  const [version, setVersion] = useState<number | undefined>(undefined);
  const [tab, setTab] = useState<ProjectTab>("progress");
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      setItem(await api.projects.get(id, version));
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Gagal memuat proyek.");
    }
  }, [id, version]);
  useEffect(() => {
    void load();
  }, [load]);
  useAutoRefresh(load, item?.status === "producing" ? 4000 : 30_000);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  async function act(action: "reproduce" | "archive") {
    if (!item) return;
    if (action === "archive" && !window.confirm(`Arsipkan "${item.title}"? File tetap disimpan.`)) return;
    setBusy(true);
    try {
      const next = action === "reproduce" ? await api.projects.reproduce(item.id, note) : await api.projects.archive(item.id);
      setVersion(undefined);
      setItem(next);
      setNote("");
      onChanged();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Aksi gagal.");
    } finally {
      setBusy(false);
    }
  }

  const tabs = item ? tabsFor(item.project.kind) : {};
  const asContent = item as unknown as ContentDetail;
  const built = (item?.project.pages.length ?? 0) > 0;

  return (
    <div className="fixed inset-0 z-40 flex justify-end bg-black/50" role="dialog" aria-label="Detail proyek" data-testid="project-detail">
      <div className="h-full w-full max-w-6xl overflow-y-auto border-l border-slate-800 bg-slate-950 p-4 shadow-2xl">
        <div className="mb-3 flex items-start justify-between gap-2">
          <div>
            <h2 className="text-lg font-semibold text-slate-100">{item?.title ?? "Memuat…"}</h2>
            {item && (
              <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-slate-400">
                <span className="rounded bg-slate-800 px-1.5 py-0.5 text-slate-200">{KIND_LABEL[item.project.kind]}</span>
                <ContentStatusBadge status={item.status} />
                <QcScore score={item.version.qc_score} passed={item.version.qc_passed} />
                <span>v{item.selected_version}</span>
                <span>{item.mission_name}</span>
                <code className="text-slate-300">{item.storage_dir}/</code>
              </div>
            )}
          </div>
          <Button onClick={onClose} aria-label="Tutup detail proyek">
            ✕
          </Button>
        </div>
        {error && <Alert>{error}</Alert>}
        {item && (
          <div className="grid gap-4 xl:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)]">
            <div className="space-y-3">
              {built ? (
                <SitePreview artifactId={item.id} version={version} pages={item.project.pages} />
              ) : (
                <div className="flex h-64 items-center justify-center rounded-xl border border-dashed border-slate-800 text-xs text-slate-500">
                  Situs belum dibangun — pratinjau muncul setelah tahap build/landing.
                </div>
              )}
              <SiteDownloads assets={item.assets} />
              {item.status === "ready_for_review" && (
                <Alert tone="success">
                  Lolos QA. Menunggu review Manager —{" "}
                  <Link to="/approvals" className="underline" data-testid="open-approval">
                    buka Approval Center
                  </Link>
                  . Belum ada deploy/posting.
                </Alert>
              )}
              {item.status === "qc_failed" && <Alert>QA gagal — tidak masuk antrean review. Perbaiki brief lalu produksi ulang.</Alert>}
              {item.version.last_error && item.status !== "qc_failed" && <Alert>{item.version.last_error}</Alert>}
              {canManage && item.status !== "archived" && (
                <div className="space-y-2 rounded border border-slate-800 p-2">
                  <textarea aria-label="Catatan produksi ulang" value={note} maxLength={1000} onChange={(e) => setNote(e.target.value)}
                    placeholder="Catatan untuk tim (mis. tambah artikel tentang …)" className="h-16 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1 text-xs" />
                  <div className="flex gap-2">
                    <Button onClick={() => void act("reproduce")} disabled={busy || item.status === "producing"}>
                      ↻ Produksi ulang (v{item.current_version + 1})
                    </Button>
                    <Button variant="danger" onClick={() => void act("archive")} disabled={busy || item.status === "producing"}>
                      Arsipkan
                    </Button>
                  </div>
                </div>
              )}
            </div>
            <div>
              <div className="mb-3 flex flex-wrap gap-1" role="tablist">
                {(Object.keys(tabs) as ProjectTab[]).map((t) => (
                  <button key={t} role="tab" aria-selected={tab === t} onClick={() => setTab(t)}
                    className={`rounded px-2.5 py-1 text-xs ${tab === t ? "bg-indigo-600 text-white" : "text-slate-400 hover:bg-slate-800"}`}>
                    {tabs[t]}
                  </button>
                ))}
              </div>
              {tab === "pages" && <PagesView project={item.project} />}
              {tab === "documents" && <DocumentsView artifactId={item.id} version={version} project={item.project} />}
              {tab === "mvp" && <MvpView artifactId={item.id} version={version} project={item.project} />}
              {tab === "promo" && <PromoView item={item} />}
              {tab === "deploy" && <DeployView item={item} />}
              {(tab === "progress" || tab === "facts" || tab === "qc" || tab === "assets" || tab === "versions") && (
                <TabBody tab={tab} item={asContent} onVersion={(v) => setVersion(v)} />
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------- page

export function StudioPage() {
  const canManage = useAuthStore((s) => s.can("missions:manage"));
  const { selectedId } = useMissionStore();
  const [kind, setKind] = useState<ProjectKind>("website");
  const [items, setItems] = useState<ProjectSummary[]>([]);
  const [tools, setTools] = useState<ProjectTools | null>(null);
  const [creating, setCreating] = useState(false);
  const [openId, setOpenId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loaded, setLoaded] = useState(false);

  const load = useCallback(async () => {
    try {
      setItems(await api.projects.list({ kind, mission_id: selectedId }));
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Gagal memuat proyek.");
    } finally {
      setLoaded(true);
    }
  }, [kind, selectedId]);
  useEffect(() => {
    void load();
  }, [load]);
  useEffect(() => {
    api.projects.tools().then(setTools).catch(() => setTools(null));
  }, []);
  const realtime = useRealtime({
    path: "/api/v1/realtime/ws",
    onEvent: (event) => {
      if (event.type.startsWith("content.") || event.type.startsWith("run.") || event.type.startsWith("publish.")) void load();
    },
    onReconnect: () => void load(),
  });
  const producing = useMemo(() => items.some((i) => i.status === "producing"), [items]);
  useAutoRefresh(load, realtime.status === "online" ? (producing ? 15_000 : 60_000) : 8000);

  return (
    <div className="space-y-4">
      <ToolsCard tools={tools} />
      <div className="flex flex-wrap items-center gap-2">
        <div className="flex gap-1" role="tablist" aria-label="Jenis proyek">
          {(["website", "startup"] as ProjectKind[]).map((k) => (
            <button key={k} role="tab" aria-selected={kind === k} onClick={() => { setKind(k); setCreating(false); }}
              className={`rounded px-3 py-1 text-sm ${kind === k ? "bg-indigo-600 text-white" : "border border-slate-700 text-slate-300 hover:bg-slate-800"}`}>
              {KIND_LABEL[k]}
            </button>
          ))}
        </div>
        <RealtimeBadge status={realtime.status} attempts={realtime.attempts} pollSeconds={8} />
        {canManage && (
          <Button variant="primary" className="ml-auto" onClick={() => setCreating(true)} data-testid="new-project">
            {kind === "website" ? "+ Website baru" : "+ Ide startup baru"}
          </Button>
        )}
      </div>
      {creating && (
        <CreateForm
          key={kind}
          kind={kind}
          onCancel={() => setCreating(false)}
          onCreated={(d) => {
            setCreating(false);
            void load();
            setOpenId(d.id);
          }}
        />
      )}
      {error && <Alert>{error}</Alert>}
      {loaded && !items.length && !error && (
        <Card>
          <p className="text-sm text-slate-400" data-testid="studio-empty">
            {kind === "website"
              ? "Belum ada website. Tim Web Developer, Content Writer, SEO Specialist, dan Growth Marketer akan membangun situs statis, menulis artikel bersumber, dan menyiapkan posting promosi."
              : "Belum ada ide startup. Tim akan menyusun riset pasar, validasi, business plan, PRD, kode MVP di repository git, landing page, dan pitch."}
          </p>
        </Card>
      )}
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3" data-testid="project-grid">
        {items.map((item) => (
          <button key={item.id} onClick={() => setOpenId(item.id)} data-testid="project-card" aria-label={`Buka ${item.title}`}
            className="rounded-xl border border-slate-800 bg-slate-900/60 p-3 text-left hover:border-indigo-500/60">
            <div className="text-sm font-medium text-slate-100">{item.title}</div>
            <div className="mt-1 flex flex-wrap items-center gap-1.5">
              <ContentStatusBadge status={item.status} />
              <QcScore score={item.version.qc_score} passed={item.version.qc_passed} />
            </div>
            <div className="mt-1 text-[11px] text-slate-500">
              v{item.current_version} · {item.mission_name} · {formatBytes(item.size_bytes)}
            </div>
            {item.site_url && <div className="mt-1 truncate text-[11px] text-emerald-300">{item.site_url}</div>}
            {item.status === "producing" && (
              <div className="mt-1.5 h-1.5 overflow-hidden rounded bg-slate-800" aria-label={`Progres ${item.stages_done} dari ${item.stages_total}`}>
                <div className="h-full bg-sky-500 transition-all" style={{ width: `${(item.stages_done / Math.max(1, item.stages_total)) * 100}%` }} />
              </div>
            )}
          </button>
        ))}
      </div>
      {openId && <DetailPanel id={openId} onClose={() => setOpenId(null)} onChanged={() => void load()} />}
    </div>
  );
}
