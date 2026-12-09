export const TYPE_LABELS: Record<string, string> = {
  company: "Perusahaan",
  mission: "Misi",
  task: "Tugas",
  agent: "Agent",
  knowledge: "Pengetahuan",
  decision: "Keputusan",
  learning: "Pelajaran",
  playbook: "Playbook",
  daily: "Harian",
  proposal: "Usulan",
  policy: "Policy",
  note: "Catatan",
};

export const TYPE_COLORS: Record<string, string> = {
  company: "bg-indigo-500/15 text-indigo-300",
  mission: "bg-sky-500/15 text-sky-300",
  task: "bg-cyan-500/15 text-cyan-300",
  agent: "bg-violet-500/15 text-violet-300",
  knowledge: "bg-emerald-500/15 text-emerald-300",
  decision: "bg-amber-500/15 text-amber-300",
  learning: "bg-lime-500/15 text-lime-300",
  playbook: "bg-orange-500/15 text-orange-300",
  daily: "bg-slate-500/20 text-slate-300",
  proposal: "bg-pink-500/15 text-pink-300",
  policy: "bg-red-500/15 text-red-300",
};

export function TypeBadge({ type }: { type: string }) {
  return (
    <span className={`rounded px-1.5 py-0.5 text-[11px] ${TYPE_COLORS[type] ?? "bg-slate-700/40 text-slate-300"}`}>
      {TYPE_LABELS[type] ?? type}
    </span>
  );
}

export const SECRET_KIND_LABELS: Record<string, string> = {
  known_secret: "rahasia aplikasi",
  private_key: "private key",
  anthropic_api_key: "API key Anthropic",
  openai_api_key: "API key OpenAI",
  github_token: "token GitHub",
  gitlab_token: "token GitLab",
  aws_access_key: "AWS access key",
  google_api_key: "API key Google",
  google_oauth_secret: "Google OAuth secret",
  slack_token: "token Slack",
  stripe_key: "key Stripe",
  huggingface_token: "token Hugging Face",
  telegram_bot_token: "token bot Telegram",
  jwt: "JWT",
  bearer_token: "bearer token",
  credential_in_url: "kredensial di URL",
  assigned_secret: "nilai password/token/key",
};

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}
