import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, ApiError } from "../../services/api";
import { useAuthStore } from "../../stores/authStore";
import type { AgentTemplate, MissionTemplate } from "../../types/api";
import { Alert, Button, Card } from "../ui";
import { Pill, RiskBadge, downloadText } from "./labels";
import { ProfileForm } from "./ProfileForm";

const EMPTY = { key: "", title: "", department: "", description: "", system_prompt: "", skills: [], tools: ["brain.read"], max_risk_level: "R1" as const };

function ImportBox({ label, onImport }: { label: string; onImport: (content: string, key: string) => Promise<string> }) {
  const [content, setContent] = useState("");
  const [key, setKey] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const file = useRef<HTMLInputElement>(null);

  async function submit() {
    try {
      setNotice(await onImport(content, key.trim()));
      setContent("");
      setKey("");
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Import gagal.");
    }
  }

  return (
    <details className="rounded-lg border border-slate-800 p-3 text-sm">
      <summary className="cursor-pointer text-slate-300">{label}</summary>
      <div className="mt-2 space-y-2">
        <input
          ref={file}
          type="file"
          accept=".yaml,.yml,.json,text/yaml,application/json"
          aria-label={`${label}: pilih file`}
          className="text-xs text-slate-400"
          onChange={async (e) => {
            const picked = e.target.files?.[0];
            if (picked) setContent(await picked.text());
          }}
        />
        <textarea
          rows={6}
          aria-label={`${label}: isi YAML/JSON`}
          placeholder="…atau tempel isi YAML/JSON di sini"
          value={content}
          onChange={(e) => setContent(e.target.value)}
          className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2 py-1 font-mono text-xs text-slate-100"
        />
        <input
          aria-label={`${label}: key baru (opsional)`}
          placeholder="Key baru (opsional, bila key di file sudah dipakai)"
          value={key}
          onChange={(e) => setKey(e.target.value)}
          className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2 py-1 text-sm text-slate-100"
        />
        {error && <Alert>{error}</Alert>}
        {notice && <Alert tone="success">{notice}</Alert>}
        <Button variant="primary" disabled={!content.trim()} onClick={() => void submit()}>
          Import
        </Button>
      </div>
    </details>
  );
}

/** Agent Template Library + ekspor/impor template agent & template misi (YAML/JSON). */
export function TemplateLibrary() {
  const canManage = useAuthStore((s) => s.can("missions:manage"));
  const [templates, setTemplates] = useState<AgentTemplate[] | null>(null);
  const [missionTemplates, setMissionTemplates] = useState<MissionTemplate[]>([]);
  const [editing, setEditing] = useState<AgentTemplate | "new" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [query, setQuery] = useState("");

  const load = useCallback(async () => {
    try {
      const [list, missions] = await Promise.all([api.agentTemplates.list(), api.missions.templates()]);
      setTemplates(list);
      setMissionTemplates(missions);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Gagal memuat template.");
      setTemplates([]);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const grouped = useMemo(() => {
    const q = query.trim().toLowerCase();
    const groups = new Map<string, AgentTemplate[]>();
    for (const t of templates ?? []) {
      if (q && !`${t.title} ${t.key} ${t.department} ${t.skills.join(" ")}`.toLowerCase().includes(q)) continue;
      groups.set(t.department || "Umum", [...(groups.get(t.department || "Umum") ?? []), t]);
    }
    return [...groups.entries()];
  }, [templates, query]);

  async function act(fn: () => Promise<string>) {
    try {
      setNotice(await fn());
      setError(null);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Permintaan gagal.");
    }
  }

  async function exportAgent(t: AgentTemplate, format: "yaml" | "json") {
    try {
      const { text, filename } = await api.agentTemplates.export(t.id, format);
      downloadText(filename, text);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Ekspor gagal.");
    }
  }

  async function exportMission(t: MissionTemplate, format: "yaml" | "json") {
    try {
      const { text, filename } = await api.missionTemplates.export(t.key, format);
      downloadText(filename, text);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Ekspor gagal.");
    }
  }

  if (editing) {
    const isNew = editing === "new";
    return (
      <Card title={isNew ? "Template agent baru" : `Ubah template: ${editing.title}`}>
        <ProfileForm
          mode={isNew ? "new-template" : "template"}
          initial={isNew ? EMPTY : editing}
          submitLabel={isNew ? "Buat template" : "Simpan template"}
          onCancel={() => setEditing(null)}
          onSubmit={async (v) => {
            const body = { title: v.title, department: v.department, description: v.description, system_prompt: v.system_prompt, skills: v.skills, tools: v.tools, max_risk_level: v.max_risk_level };
            if (isNew) await api.agentTemplates.create({ ...body, key: v.key ?? "" });
            else await api.agentTemplates.update(editing.id, body);
            setEditing(null);
            setNotice(isNew ? "Template dibuat." : "Template disimpan.");
            await load();
          }}
        />
      </Card>
    );
  }

  return (
    <div className="space-y-4" data-testid="template-library">
      {error && <Alert>{error}</Alert>}
      {notice && <Alert tone="success">{notice}</Alert>}
      <Card
        title={`Agent Template Library (${templates?.length ?? 0})`}
        actions={
          canManage ? (
            <Button variant="primary" onClick={() => setEditing("new")}>
              + Template baru
            </Button>
          ) : undefined
        }
      >
        <input
          aria-label="Cari template"
          placeholder="Cari jabatan, key, departemen, skill…"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          className="mb-3 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-sm text-slate-100"
        />
        {templates === null ? (
          <p className="text-sm text-slate-500">Memuat…</p>
        ) : (
          <div className="space-y-4">
            {grouped.map(([dept, list]) => (
              <div key={dept}>
                <h4 className="mb-1 text-xs font-medium uppercase tracking-wide text-slate-500">{dept}</h4>
                <ul className="divide-y divide-slate-800/70">
                  {list.map((t) => (
                    <li key={t.id} className="flex flex-wrap items-center gap-2 py-2 text-sm" data-testid="agent-template">
                      <div className="min-w-0 flex-1">
                        <p className="text-slate-200">
                          {t.title} <span className="font-mono text-xs text-slate-500">{t.key}</span>
                        </p>
                        <p className="truncate text-xs text-slate-500">{t.description}</p>
                      </div>
                      <RiskBadge level={t.max_risk_level} />
                      <Pill>{t.is_builtin ? `bawaan v${t.version}` : `kustom v${t.version}`}</Pill>
                      <span className="text-xs text-slate-500">{t.used_by} dipakai</span>
                      <div className="flex flex-wrap gap-1">
                        {canManage && (
                          <Button onClick={() => void act(async () => `Duplikat dibuat: ${(await api.agentTemplates.duplicate(t.id)).key}`)}>Duplikat</Button>
                        )}
                        {canManage && !t.is_builtin && <Button onClick={() => setEditing(t)}>Ubah</Button>}
                        {canManage && !t.is_builtin && t.used_by === 0 && (
                          <Button
                            variant="danger"
                            onClick={() => {
                              if (window.confirm(`Hapus template “${t.title}”?`))
                                void act(async () => {
                                  await api.agentTemplates.remove(t.id);
                                  return "Template dihapus.";
                                });
                            }}
                          >
                            Hapus
                          </Button>
                        )}
                        <Button onClick={() => void exportAgent(t, "yaml")}>YAML</Button>
                        <Button onClick={() => void exportAgent(t, "json")}>JSON</Button>
                      </div>
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </div>
        )}
        {canManage && (
          <div className="mt-3">
            <ImportBox
              label="Import template agent (YAML/JSON)"
              onImport={async (content, key) => {
                const t = await api.agentTemplates.import(content, key);
                await load();
                return `Template “${t.title}” (${t.key}) diimpor.`;
              }}
            />
          </div>
        )}
      </Card>

      <Card title="Template misi">
        <ul className="divide-y divide-slate-800/70">
          {missionTemplates.map((t) => (
            <li key={t.key} className="flex flex-wrap items-center gap-2 py-2 text-sm">
              <div className="min-w-0 flex-1">
                <p className="text-slate-200">
                  {t.name} <span className="font-mono text-xs text-slate-500">{t.key}</span>
                </p>
                <p className="truncate text-xs text-slate-500">
                  {t.departments.length} departemen · {t.workflow.length} tahap workflow
                </p>
              </div>
              <Pill>{t.is_builtin ? "bawaan" : "kustom"}</Pill>
              <Button onClick={() => void exportMission(t, "yaml")}>YAML</Button>
              <Button onClick={() => void exportMission(t, "json")}>JSON</Button>
            </li>
          ))}
        </ul>
        {canManage && (
          <div className="mt-3">
            <ImportBox
              label="Import template misi (YAML/JSON)"
              onImport={async (content, key) => {
                const t = await api.missionTemplates.import(content, key);
                await load();
                return `Template misi “${t.name}” (${t.key}) diimpor.`;
              }}
            />
          </div>
        )}
      </Card>
    </div>
  );
}
