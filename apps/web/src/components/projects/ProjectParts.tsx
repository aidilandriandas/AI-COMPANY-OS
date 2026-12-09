import { useEffect, useState } from "react";
import { api, ApiError } from "../../services/api";
import type { ProjectView } from "../../types/api";
import { Alert, Button, formatDateTime } from "../ui";
import { downloadAsset, MockTag } from "../content/ContentParts";

/** Pratinjau situs hasil build: iframe ber-sandbox (tanpa skrip, origin terisolasi) dari URL bertanda tangan. */
export function SitePreview({ artifactId, version, pages }: { artifactId: string; version?: number; pages: string[] }) {
  const [base, setBase] = useState<string | null>(null);
  const [page, setPage] = useState("index.html");
  const [error, setError] = useState<string | null>(null);
  const [nonce, setNonce] = useState(0);

  useEffect(() => {
    let cancelled = false;
    setError(null);
    api.projects
      .previewUrl(artifactId, version)
      .then((r) => !cancelled && setBase(r.url.replace(/index\.html$/, "")))
      .catch((err) => !cancelled && setError(err instanceof ApiError ? err.message : "Pratinjau belum tersedia."));
    return () => {
      cancelled = true;
    };
  }, [artifactId, version, nonce]);

  if (error) return <Alert tone="info">{error}</Alert>;
  if (!base) return <div className="flex h-80 items-center justify-center rounded-xl bg-slate-900 text-xs text-slate-500">Memuat pratinjau…</div>;
  const src = base + page;
  return (
    <div className="space-y-2" data-testid="site-preview">
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <select
          aria-label="Halaman pratinjau"
          value={page}
          onChange={(e) => setPage(e.target.value)}
          className="min-w-0 flex-1 rounded border border-slate-700 bg-slate-950 px-2 py-1"
        >
          {(pages.length ? pages : ["index.html"]).map((p) => (
            <option key={p} value={p}>
              {p}
            </option>
          ))}
        </select>
        <Button onClick={() => setNonce((n) => n + 1)} aria-label="Muat ulang pratinjau">
          ↻
        </Button>
        <a href={src} target="_blank" rel="noopener noreferrer" className="text-indigo-300 hover:underline">
          Buka di tab baru ↗
        </a>
      </div>
      <iframe
        key={src}
        title="Pratinjau situs"
        src={src}
        sandbox=""
        referrerPolicy="no-referrer"
        className="h-[520px] w-full rounded-xl border border-slate-800 bg-white"
      />
      <p className="text-[11px] text-slate-500">Pratinjau lokal (bukan situs online). Tautan berlaku singkat; muat ulang bila kedaluwarsa.</p>
    </div>
  );
}

export function SiteDownloads({ assets }: { assets: { id: string; kind: string; name: string }[] }) {
  const bundle = assets.find((a) => a.kind === "site_bundle");
  const code = assets.find((a) => a.kind === "code_bundle");
  if (!bundle && !code) return null;
  return (
    <div className="flex flex-wrap gap-2 text-xs">
      {bundle && (
        <Button onClick={() => void downloadAsset(bundle.id)} data-testid="download-site">
          ⬇ Unduh ZIP situs
        </Button>
      )}
      {code && (
        <Button onClick={() => void downloadAsset(code.id)} data-testid="download-mvp">
          ⬇ Unduh kode MVP
        </Button>
      )}
    </div>
  );
}

export function PagesView({ project }: { project: ProjectView }) {
  return (
    <div className="space-y-3 text-sm" data-testid="project-pages">
      {project.kind === "website" && (
        <div>
          <div className="mb-1 text-xs text-slate-500">
            <MockTag /> Artikel dari penulis MOCK (template) — hanya fakta terverifikasi, tidak mengarang
          </div>
          <ul className="space-y-1">
            {project.articles.map((a) => (
              <li key={a.slug} className="rounded border border-slate-800 px-2 py-1.5">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-medium text-slate-100">{a.title}</span>
                  {a.written ? (
                    <span className="text-xs text-emerald-300">{a.word_count} kata · /artikel/{a.slug}/</span>
                  ) : (
                    <span className="text-xs text-rose-300">Tidak ditulis: {a.reason}</span>
                  )}
                </div>
                {a.description && <div className="text-xs text-slate-400">{a.description}</div>}
              </li>
            ))}
          </ul>
        </div>
      )}
      <div>
        <div className="mb-1 text-xs text-slate-500">
          File situs ({project.site_files.length}) · tree hash <code>{project.tree_hash.slice(0, 16)}…</code>
        </div>
        <ul className="grid gap-x-4 text-xs sm:grid-cols-2">
          {project.site_files.map(([path, info]) => (
            <li key={path} className="flex justify-between gap-2 border-b border-slate-900 py-0.5">
              <code className="truncate text-slate-300">{path}</code>
              <span className="shrink-0 text-slate-500">{(info.bytes / 1000).toFixed(1)} KB</span>
            </li>
          ))}
        </ul>
      </div>
      {project.hosted.length > 0 && (
        <div className="text-xs" data-testid="hosted-sites">
          <div className="mb-1 text-slate-500">Deploy tercatat</div>
          {project.hosted.map((h) => (
            <div key={h.provider} className="text-slate-300">
              {h.provider === "mock" ? <MockTag /> : <b>{h.provider}</b>}{" "}
              {h.url ? (
                <a href={h.url} target="_blank" rel="noopener noreferrer" className="text-indigo-300 hover:underline">
                  {h.url}
                </a>
              ) : (
                <span className="text-slate-500">tanpa URL (tidak online)</span>
              )}{" "}
              · {formatDateTime(h.last_deployed_at)}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

export function DocumentsView({ artifactId, version, project }: { artifactId: string; version?: number; project: ProjectView }) {
  const [name, setName] = useState(project.documents[0]?.name ?? "");
  const [text, setText] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (!name) return;
    setText(null);
    api.projects
      .document(artifactId, name, version)
      .then((d) => {
        setText(d.text);
        setError(null);
      })
      .catch((err) => setError(err instanceof ApiError ? err.message : "Gagal memuat dokumen."));
  }, [artifactId, name, version]);
  if (!project.documents.length) return <p className="text-sm text-slate-500">Dokumen belum ditulis.</p>;
  return (
    <div className="space-y-2 text-sm" data-testid="project-documents">
      <div className="flex flex-wrap gap-1" role="group" aria-label="Dokumen">
        {project.documents.map((d) => (
          <button
            key={d.name}
            onClick={() => setName(d.name)}
            aria-pressed={name === d.name}
            className={`rounded-full px-2.5 py-0.5 text-xs ${name === d.name ? "bg-indigo-600 text-white" : "border border-slate-700 text-slate-300 hover:bg-slate-800"}`}
          >
            {d.title}
          </button>
        ))}
      </div>
      {project.validation && (
        <div className="text-xs text-slate-300">
          Skor validasi <b>{project.validation.score}/100</b> → {project.validation.verdict}{" "}
          <span className="text-slate-500">({project.validation.method})</span>
        </div>
      )}
      {error && <Alert>{error}</Alert>}
      <pre className="max-h-[520px] overflow-auto whitespace-pre-wrap rounded border border-slate-800 bg-slate-950 p-3 font-sans text-xs text-slate-200" data-testid="document-text">
        {text ?? "Memuat…"}
      </pre>
    </div>
  );
}

export function MvpView({ artifactId, version, project }: { artifactId: string; version?: number; project: ProjectView }) {
  const mvp = project.mvp;
  const [path, setPath] = useState("app/store.js");
  const [text, setText] = useState<string | null>(null);
  useEffect(() => {
    if (!mvp) return;
    setText(null);
    api.projects
      .source(artifactId, path, version)
      .then((f) => setText(f.text))
      .catch(() => setText("(file tidak tersedia)"));
  }, [artifactId, path, version, mvp]);
  if (!mvp) return <p className="text-sm text-slate-500">Kode MVP belum dibuat.</p>;
  const tests = mvp.tests;
  return (
    <div className="space-y-2 text-sm" data-testid="project-mvp">
      <div className="text-xs text-slate-400">
        <MockTag /> Generator template (JS murni, tanpa dependensi). Repository git lokal: <code>{mvp.repo_path}</code>
        {mvp.commit ? (
          <>
            {" "}
            · branch <code>{mvp.branch}</code> · commit <code data-testid="mvp-commit">{mvp.commit.slice(0, 10)}</code>
          </>
        ) : (
          <span className="text-amber-300"> · {mvp.note || "tanpa commit"}</span>
        )}
      </div>
      {tests && (
        <div className={`text-xs ${tests.ran ? (tests.passed ? "text-emerald-300" : "text-rose-300") : "text-amber-300"}`} data-testid="mvp-tests">
          {tests.ran ? `Test otomatis (node --test): ${tests.pass ?? 0}/${tests.tests ?? 0} lulus` : tests.output}
        </div>
      )}
      <div className="grid gap-2 md:grid-cols-[200px_1fr]">
        <ul className="space-y-0.5 text-xs">
          {mvp.files.map((f) => (
            <li key={f}>
              <button onClick={() => setPath(f)} className={`w-full truncate text-left ${f === path ? "text-indigo-300" : "text-slate-300 hover:text-white"}`}>
                {f}
              </button>
            </li>
          ))}
        </ul>
        <pre className="max-h-[480px] overflow-auto rounded border border-slate-800 bg-slate-950 p-3 text-[11px] text-slate-200" data-testid="mvp-source">
          {text ?? "Memuat…"}
        </pre>
      </div>
      {mvp.commits.length > 0 && (
        <ul className="text-[11px] text-slate-500">
          {mvp.commits.map((c) => (
            <li key={c.commit}>
              <code>{c.commit.slice(0, 10)}</code> {c.message} · {formatDateTime(c.date)}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
