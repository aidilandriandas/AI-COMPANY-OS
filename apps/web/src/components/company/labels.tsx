import type { EmployeeStatus, PlanStatus, RiskLevel, TaskStatus } from "../../types/api";

export const EMPLOYEE_STATUS_LABELS: Record<EmployeeStatus, string> = {
  active: "Aktif",
  idle: "Siaga",
  working: "Bekerja",
  waiting: "Menunggu",
  error: "Error",
  disabled: "Nonaktif",
  meeting: "Rapat",
};

export const EMPLOYEE_STATUS_TONES: Record<EmployeeStatus, string> = {
  active: "border-sky-500/40 text-sky-300",
  idle: "border-slate-600 text-slate-300",
  working: "border-emerald-500/40 text-emerald-300",
  waiting: "border-amber-500/40 text-amber-300",
  error: "border-rose-500/50 text-rose-300",
  disabled: "border-slate-700 text-slate-500",
  meeting: "border-violet-500/40 text-violet-300",
};

/** Warna titik status avatar (SVG). */
export const STATUS_DOT: Record<EmployeeStatus, string> = {
  active: "#38bdf8",
  idle: "#94a3b8",
  working: "#34d399",
  waiting: "#fbbf24",
  error: "#fb7185",
  disabled: "#475569",
  meeting: "#a78bfa",
};

export const TASK_STATUS_LABELS: Record<TaskStatus, string> = {
  todo: "Belum ditugaskan",
  assigned: "Ditugaskan",
  in_progress: "Dikerjakan",
  waiting: "Menunggu",
  done: "Selesai",
  failed: "Gagal",
  cancelled: "Dibatalkan",
};

export const PLAN_STATUS_LABELS: Record<PlanStatus, string> = {
  proposed: "Menunggu keputusan",
  approved: "Di-approve",
  rejected: "Ditolak",
  superseded: "Digantikan",
};

export const RISK_LEVELS: RiskLevel[] = ["R0", "R1", "R2", "R3", "R4", "R5"];

export const EXECUTIVE_LABELS: Record<string, string> = {
  ceo: "AI CEO",
  operations: "Operations",
  brain_keeper: "Brain Keeper",
};

export function Pill({ children, tone = "border-slate-700 text-slate-300" }: { children: React.ReactNode; tone?: string }) {
  return <span className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-medium ${tone}`}>{children}</span>;
}

export function MockBadge({ label = "MOCK" }: { label?: string }) {
  return (
    <span
      data-testid="mock-badge"
      title="Provider mock: tanpa biaya, tidak terhubung ke layanan AI nyata."
      className="inline-flex items-center rounded border border-amber-500/50 bg-amber-500/10 px-1.5 py-0.5 text-[10px] font-semibold tracking-wide text-amber-300"
    >
      {label}
    </span>
  );
}

export function EmployeeStatusBadge({ status }: { status: EmployeeStatus }) {
  return (
    <span data-testid="employee-status">
      <Pill tone={EMPLOYEE_STATUS_TONES[status]}>{EMPLOYEE_STATUS_LABELS[status]}</Pill>
    </span>
  );
}

export function RiskBadge({ level }: { level: RiskLevel }) {
  const tone = level === "R0" || level === "R1" ? "border-slate-600 text-slate-300" : level === "R2" ? "border-sky-500/40 text-sky-300" : "border-amber-500/50 text-amber-300";
  return <Pill tone={tone}>{level}</Pill>;
}

/** Unduh teks sebagai file (ekspor YAML/JSON) tanpa server tambahan. */
export function downloadText(filename: string, text: string): void {
  const url = URL.createObjectURL(new Blob([text], { type: "text/plain;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}

export function splitList(text: string): string[] {
  return text
    .split(/[,\n]/)
    .map((s) => s.trim())
    .filter(Boolean);
}
