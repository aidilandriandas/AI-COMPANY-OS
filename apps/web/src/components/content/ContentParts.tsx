import { useEffect, useState } from "react";
import { api } from "../../services/api";
import type { ContentStatus } from "../../types/api";

export const CONTENT_STATUS_LABELS: Record<ContentStatus, string> = {
  producing: "Diproduksi",
  ready_for_review: "Siap review",
  approved: "Disetujui",
  published: "Terpublikasi",
  rejected: "Ditolak",
  qc_failed: "QC gagal",
  failed: "Gagal",
  cancelled: "Dibatalkan",
  archived: "Arsip",
};

const STATUS_TONE: Record<ContentStatus, string> = {
  producing: "border-sky-500/50 text-sky-300",
  ready_for_review: "border-emerald-500/50 text-emerald-300",
  approved: "border-indigo-500/50 text-indigo-300",
  published: "border-violet-500/50 text-violet-300",
  rejected: "border-rose-500/50 text-rose-300",
  qc_failed: "border-rose-500/50 text-rose-300",
  failed: "border-rose-500/50 text-rose-300",
  cancelled: "border-slate-600 text-slate-400",
  archived: "border-slate-600 text-slate-400",
};

export function ContentStatusBadge({ status }: { status: ContentStatus }) {
  return (
    <span className={`inline-block rounded-full border px-2 py-0.5 text-[11px] ${STATUS_TONE[status]}`} data-testid="content-status">
      {CONTENT_STATUS_LABELS[status] ?? status}
    </span>
  );
}

export function QcScore({ score, passed }: { score: number | null; passed: boolean | null }) {
  if (score === null) return <span className="text-xs text-slate-500">QC —</span>;
  return (
    <span className={`text-xs font-medium ${passed ? "text-emerald-300" : "text-rose-300"}`} data-testid="qc-score">
      QC {score.toFixed(1)}
    </span>
  );
}

export function MockTag({ children = "MOCK" }: { children?: string }) {
  return <span className="rounded border border-amber-500/60 bg-amber-500/10 px-1.5 text-[10px] font-semibold text-amber-300">{children}</span>;
}

export function formatBytes(bytes: number | null | undefined): string {
  if (!bytes) return "—";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1_048_576) return `${(bytes / 1024).toFixed(0)} KB`;
  if (bytes < 1_073_741_824) return `${(bytes / 1_048_576).toFixed(1)} MB`;
  return `${(bytes / 1_073_741_824).toFixed(2)} GB`;
}

export function formatSeconds(value: number | null | undefined): string {
  if (!value && value !== 0) return "—";
  const s = Math.round(value);
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

/** Ambil URL media bertanda tangan (berumur pendek) untuk satu aset. */
export function useMediaUrl(assetId: string | null | undefined, nonce = 0): { url: string | null; error: boolean } {
  const [state, setState] = useState<{ url: string | null; error: boolean }>({ url: null, error: false });
  useEffect(() => {
    let alive = true;
    if (!assetId) {
      setState({ url: null, error: false });
      return;
    }
    api.content
      .mediaUrl(assetId)
      .then((r) => alive && setState({ url: r.url, error: false }))
      .catch(() => alive && setState({ url: null, error: true }));
    return () => {
      alive = false;
    };
  }, [assetId, nonce]);
  return state;
}

export function Thumbnail({ assetId, title }: { assetId: string | null; title: string }) {
  const { url } = useMediaUrl(assetId);
  if (!url) {
    return (
      <div className="flex aspect-[9/16] w-full items-center justify-center rounded-lg bg-slate-900 text-xs text-slate-500">
        {assetId ? "Memuat…" : "Belum ada thumbnail"}
      </div>
    );
  }
  return <img src={url} alt={`Thumbnail ${title}`} className="aspect-[9/16] w-full rounded-lg object-cover" loading="lazy" />;
}

export async function downloadAsset(assetId: string): Promise<void> {
  const { url } = await api.content.mediaUrl(assetId, true);
  const link = document.createElement("a");
  link.href = url;
  link.rel = "noopener";
  document.body.appendChild(link);
  link.click();
  link.remove();
}
