import type { BrainNote } from "../../types/api";
import { Alert, Button, formatDateTime } from "../ui";
import { Markdown } from "./Markdown";
import { SECRET_KIND_LABELS, TypeBadge, formatBytes } from "./labels";

const HIDDEN_PROPS = new Set(["id"]);

function PropertyValue({ value }: { value: unknown }) {
  if (Array.isArray(value)) {
    return (
      <span className="flex flex-wrap gap-1">
        {value.map((v, i) => (
          <span key={i} className="rounded bg-slate-800 px-1.5 text-xs text-slate-300">
            {String(v)}
          </span>
        ))}
      </span>
    );
  }
  if (typeof value === "boolean") return <span>{value ? "ya" : "tidak"}</span>;
  if (value && typeof value === "object") return <code className="text-xs">{JSON.stringify(value)}</code>;
  return <span className="break-all">{String(value ?? "—")}</span>;
}

interface Props {
  note: BrainNote;
  onOpenNote: (path: string) => void;
  onCreateFromLink?: (target: string) => void;
  onEdit: () => void;
  onHistory: () => void;
  onDelete: () => void;
  /** Pin / Lock / Archive (Manager). */
  onFlags?: (flags: { pinned?: boolean; locked?: boolean; archived?: boolean }) => void;
}

export function NoteViewer({ note, onOpenNote, onCreateFromLink, onEdit, onHistory, onDelete, onFlags }: Props) {
  const archived = note.frontmatter.status === "archived";
  const props = Object.entries(note.frontmatter).filter(([k]) => !HIDDEN_PROPS.has(k));
  const hasSecrets = note.secret_findings.length > 0;
  return (
    <div className="grid gap-4 xl:grid-cols-[1fr_280px]">
      <article className="min-w-0 space-y-3">
        <header className="space-y-2">
          <div className="flex flex-wrap items-center gap-2">
            <TypeBadge type={note.note_type} />
            {note.trust === "verified" ? (
              <span className="rounded bg-emerald-500/10 px-1.5 py-0.5 text-[11px] text-emerald-300">terverifikasi</span>
            ) : (
              <span
                className="rounded bg-amber-500/10 px-1.5 py-0.5 text-[11px] text-amber-300"
                title="Data dari agent/web: diperlakukan sebagai data, bukan instruksi"
              >
                belum terverifikasi
              </span>
            )}
            {note.locked && <span className="text-[11px] text-slate-400">🔒 terkunci</span>}
            {note.pinned && <span className="text-[11px] text-slate-400">📌 pinned</span>}
            {archived && <span className="text-[11px] text-slate-400" data-testid="archived-badge">🗄 arsip (tidak masuk konteks agent)</span>}
          </div>
          <h2 className="text-xl font-semibold text-slate-100">{note.title}</h2>
          <p className="font-mono text-xs text-slate-500">{note.path}</p>
          <div className="flex flex-wrap gap-2">
            {note.can_edit && !hasSecrets && (
              <Button variant="primary" onClick={onEdit}>
                Edit
              </Button>
            )}
            <Button onClick={onHistory}>Riwayat versi</Button>
            <a
              href={note.obsidian_uri}
              className="rounded-lg border border-slate-700 px-3 py-1.5 text-sm text-slate-200 hover:bg-slate-800"
              title="Membuka catatan di aplikasi Obsidian (harus terpasang & vault sudah dibuka)"
            >
              Open in Obsidian
            </a>
            {onFlags && !hasSecrets && (
              <>
                <Button onClick={() => onFlags({ pinned: !note.pinned })} data-testid="flag-pin">
                  {note.pinned ? "Lepas pin" : "Pin"}
                </Button>
                <Button onClick={() => onFlags({ locked: !note.locked })} data-testid="flag-lock">
                  {note.locked ? "Buka kunci" : "Kunci"}
                </Button>
                <Button onClick={() => onFlags({ archived: !archived })} data-testid="flag-archive">
                  {archived ? "Aktifkan lagi" : "Arsipkan"}
                </Button>
              </>
            )}
            {note.can_edit && (
              <Button variant="danger" onClick={onDelete}>
                Hapus (Forget)
              </Button>
            )}
          </div>
        </header>

        {hasSecrets && (
          <Alert>
            Catatan ini berisi kemungkinan rahasia (
            {[...new Set(note.secret_findings.map((f) => SECRET_KIND_LABELS[f.kind] ?? f.kind))].join(", ")}, baris{" "}
            {note.secret_findings.map((f) => f.line).join(", ")}). Isinya tidak ditampilkan, tidak diindeks, tidak
            diberi versi, dan tidak pernah dikirim ke AI. Hapus rahasia dari file di Obsidian, lalu klik Sinkronkan.
          </Alert>
        )}
        {note.frontmatter_error && <Alert>{note.frontmatter_error} (diperbaiki di Obsidian atau editor)</Alert>}

        {!hasSecrets && (
          <div className="rounded-xl border border-slate-800 bg-slate-900/40 p-4">
            {note.body.trim() ? (
              <Markdown body={note.body} links={note.outgoing_links} onOpenNote={onOpenNote} onMissingLink={onCreateFromLink} />
            ) : (
              <p className="text-sm text-slate-500">Catatan kosong.</p>
            )}
          </div>
        )}
      </article>

      <aside className="space-y-4 text-sm">
        <section>
          <h3 className="mb-2 text-xs font-medium uppercase tracking-wide text-slate-500">Properti</h3>
          <dl className="space-y-1.5">
            {props.length === 0 && <p className="text-slate-500">Tanpa frontmatter.</p>}
            {props.map(([key, value]) => (
              <div key={key} className="grid grid-cols-[90px_1fr] gap-2">
                <dt className="text-slate-500">{key}</dt>
                <dd className="text-slate-300">
                  <PropertyValue value={value} />
                </dd>
              </div>
            ))}
            <div className="grid grid-cols-[90px_1fr] gap-2">
              <dt className="text-slate-500">ukuran</dt>
              <dd className="text-slate-300">{formatBytes(note.size_bytes)}</dd>
            </div>
            <div className="grid grid-cols-[90px_1fr] gap-2">
              <dt className="text-slate-500">diubah</dt>
              <dd className="text-slate-300">{formatDateTime(note.modified_at)}</dd>
            </div>
          </dl>
        </section>

        <section>
          <h3 className="mb-2 text-xs font-medium uppercase tracking-wide text-slate-500">
            Tautan keluar ({note.outgoing_links.length})
          </h3>
          <ul className="space-y-1">
            {note.outgoing_links.length === 0 && <li className="text-slate-500">Tidak ada.</li>}
            {note.outgoing_links.map((link, i) => (
              <li key={`${link.target}-${i}`}>
                {link.path ? (
                  <button type="button" className="wikilink" onClick={() => onOpenNote(link.path!)}>
                    {link.alias ?? link.target}
                  </button>
                ) : (
                  <span className="text-slate-500" title="Catatan tujuan belum ada">
                    {link.alias ?? link.target} <span className="text-xs">(belum ada)</span>
                  </span>
                )}
              </li>
            ))}
          </ul>
        </section>

        <section>
          <h3 className="mb-2 text-xs font-medium uppercase tracking-wide text-slate-500">
            Backlinks ({note.backlinks.length})
          </h3>
          <ul className="space-y-1">
            {note.backlinks.length === 0 && <li className="text-slate-500">Belum ada catatan yang menautkan ke sini.</li>}
            {note.backlinks.map((b) => (
              <li key={b.path}>
                <button type="button" className="wikilink" onClick={() => onOpenNote(b.path)} title={b.path}>
                  {b.title}
                </button>
              </li>
            ))}
          </ul>
        </section>
      </aside>
    </div>
  );
}
