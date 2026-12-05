import type { SafetyStatus } from "../types/api";

function Row({ label, value, tone, testId }: { label: string; value: string; tone: "good" | "warn" | "muted"; testId: string }) {
  const toneClass = { good: "text-emerald-300", warn: "text-amber-300", muted: "text-slate-300" }[tone];
  return (
    <div className="flex items-center justify-between gap-4 py-2">
      <dt className="text-sm text-slate-400">{label}</dt>
      <dd data-testid={testId} className={`text-sm font-medium ${toneClass}`}>
        {value}
      </dd>
    </div>
  );
}

export function SafetyPanel({ safety }: { safety: SafetyStatus }) {
  return (
    <section className="rounded-xl border border-slate-800 bg-slate-900/50 p-4" aria-label="Keamanan & Publikasi">
      <h3 className="text-sm font-medium text-slate-300">Keamanan & Publikasi</h3>
      <dl className="mt-2 divide-y divide-slate-800">
        <Row
          testId="safety-review"
          label="Review Manager wajib sebelum upload"
          value={safety.manager_review_required ? `AKTIF${safety.manager_review_locked ? " (terkunci)" : ""}` : "NONAKTIF"}
          tone={safety.manager_review_required ? "good" : "warn"}
        />
        <Row
          testId="safety-publishing"
          label="Publishing"
          value={safety.publishing_enabled ? "ON" : "OFF"}
          tone={safety.publishing_enabled ? "warn" : "muted"}
        />
        <Row
          testId="safety-kill-switch"
          label="Kill Switch"
          value={safety.kill_switch ? "ON — semua tindakan berisiko dihentikan" : "OFF"}
          tone={safety.kill_switch ? "warn" : "muted"}
        />
        <Row
          testId="safety-auto-upload"
          label="Auto upload setelah approval"
          value={safety.auto_upload_after_approval ? `Ya (approval berlaku ${safety.approval_expiry_days} hari)` : "Tidak"}
          tone="muted"
        />
        <Row testId="safety-autonomy" label="Mode otonomi" value={safety.autonomy_mode} tone="muted" />
      </dl>
    </section>
  );
}
