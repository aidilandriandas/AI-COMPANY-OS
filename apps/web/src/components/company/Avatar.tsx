import type { EmployeeStatus } from "../../types/api";
import { STATUS_DOT } from "./labels";

/** Palet avatar orisinal (bukan aset game/merek). Warna dipilih deterministik dari kode employee. */
const PALETTE = [
  ["#6366f1", "#c7d2fe"],
  ["#0ea5e9", "#bae6fd"],
  ["#10b981", "#a7f3d0"],
  ["#f59e0b", "#fde68a"],
  ["#ec4899", "#fbcfe8"],
  ["#8b5cf6", "#ddd6fe"],
  ["#14b8a6", "#99f6e4"],
  ["#f97316", "#fed7aa"],
  ["#22c55e", "#bbf7d0"],
  ["#e11d48", "#fecdd3"],
  ["#3b82f6", "#bfdbfe"],
  ["#a855f7", "#e9d5ff"],
];

/** Avatar bawaan Office Editor: a1–a12 (bentuk + warna digambar sendiri, aset orisinal). */
export const AVATAR_VARIANTS = Array.from({ length: 12 }, (_, i) => `a${i + 1}`);

/** Indeks palet: avatar pilihan (a1–a12) bila ada, selain itu deterministik dari kode employee. */
export function paletteIndex(code: string, avatar?: string | null): number {
  const match = avatar ? /^a(\d{1,2})$/.exec(avatar) : null;
  if (match) return (Number(match[1]) - 1) % PALETTE.length;
  return hashCode(code) % PALETTE.length;
}

/** Avatar bawaan default untuk employee yang belum memilih (sama dengan warna otomatisnya). */
export function defaultAvatar(code: string): string {
  return `a${(hashCode(code) % PALETTE.length) + 1}`;
}

export function hashCode(text: string): number {
  let hash = 0;
  for (let i = 0; i < text.length; i += 1) hash = (hash * 31 + text.charCodeAt(i)) >>> 0;
  return hash;
}

interface AvatarGlyphProps {
  code: string;
  status: EmployeeStatus;
  executive?: boolean;
  /** Posisi pusat di dalam SVG induk. */
  x: number;
  y: number;
  size?: number;
  /** false = Low Power (tanpa animasi). */
  animate?: boolean;
  /** Avatar pilihan Office Editor (a1–a12). */
  avatar?: string | null;
}

/** Avatar sebagai elemen SVG (dipakai peta kantor). */
export function AvatarGlyph({ code, status, executive = false, x, y, size = 40, animate = true, avatar }: AvatarGlyphProps) {
  const [body, face] = PALETTE[paletteIndex(code, avatar)];
  const r = size / 2;
  const disabled = status === "disabled";
  return (
    <g transform={`translate(${x - r} ${y - r})`} opacity={disabled ? 0.45 : 1}>
      <circle cx={r} cy={r} r={r} fill="#0f172a" stroke={executive ? "#fbbf24" : "#334155"} strokeWidth={executive ? 2 : 1} />
      <path d={`M ${r * 0.35} ${size * 0.92} Q ${r} ${size * 0.5} ${r * 1.65} ${size * 0.92} Z`} fill={body} />
      <circle cx={r} cy={r * 0.8} r={r * 0.36} fill={face} />
      {executive && <path d={`M ${r * 0.7} ${r * 0.28} L ${r} ${r * 0.08} L ${r * 1.3} ${r * 0.28} Z`} fill="#fbbf24" />}
      <circle
        cx={size * 0.86}
        cy={size * 0.86}
        r={size * 0.13}
        fill={STATUS_DOT[status]}
        stroke="#0f172a"
        strokeWidth={2}
        className={status === "working" && animate ? "animate-pulse" : undefined}
      />
    </g>
  );
}

/** Avatar mandiri (daftar & panel). */
export function Avatar({
  code,
  status,
  executive = false,
  size = 36,
  avatar,
}: {
  code: string;
  status: EmployeeStatus;
  executive?: boolean;
  size?: number;
  avatar?: string | null;
}) {
  return (
    <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} aria-hidden className="shrink-0">
      <AvatarGlyph code={code} status={status} executive={executive} x={size / 2} y={size / 2} size={size} avatar={avatar} />
    </svg>
  );
}
