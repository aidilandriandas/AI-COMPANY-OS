export type ComponentState = "ok" | "degraded" | "down" | "mock";
export type OverallState = "ok" | "degraded" | "down";

export interface ComponentHealth {
  name: string;
  status: ComponentState;
  message: string;
  latency_ms: number | null;
  details: Record<string, unknown>;
}

export interface HealthReport {
  status: OverallState;
  app: string;
  version: string;
  environment: string;
  phase: number;
  checked_at: string;
  components: Record<string, ComponentHealth>;
}

export interface Metric {
  key: string;
  label: string;
  value: number | null;
  available: boolean;
  available_in_phase: number | null;
  note: string;
}

export interface SafetyStatus {
  manager_review_required: boolean;
  manager_review_locked: boolean;
  allow_unapproved_publish: boolean;
  publishing_enabled: boolean;
  auto_upload_after_approval: boolean;
  approval_expiry_days: number;
  kill_switch: boolean;
  autonomy_mode: string;
}

export interface DashboardSummary {
  app: string;
  environment: string;
  phase: number;
  language: string;
  timezone: string;
  daily_video_target: number;
  max_concurrent_workers: number;
  max_concurrent_render_jobs: number;
  scope: { mission_id: string | null; mission_name: string | null; mission_status: MissionStatus | null };
  metrics: Metric[];
  mission_status_counts: Record<MissionStatus, number>;
  missions: MissionDigest[];
  kpis: KpiDigest[];
  kill_switch: KillSwitch;
  safety: SafetyStatus;
}

// ---------------------------------------------------------------- Phase 4: Mission Core & Policy

export type MissionStatus = "draft" | "planning" | "waiting_approval" | "running" | "paused" | "completed" | "archived";
export type MissionAction = "start" | "pause" | "complete" | "archive";
export type RiskLevel = "R0" | "R1" | "R2" | "R3" | "R4" | "R5";
export type PolicyMode = "auto" | "approval" | "blocked";
export type KpiPeriod = "daily" | "weekly" | "monthly" | "total";

export interface MissionDigest {
  id: string;
  slug: string;
  name: string;
  status: MissionStatus;
  kill_switch: boolean;
  kpi_total: number;
  kpi_measured: number;
  pending_requests: number;
}

export interface KpiDigest {
  mission_id: string;
  mission_name: string;
  name: string;
  target_value: number;
  current_value: number | null;
  unit: string;
  period: KpiPeriod;
}

export interface KillSwitch {
  active: boolean;
  env_forced: boolean;
  reason: string;
  changed_at: string | null;
  changed_by: string | null;
  stopped_levels: RiskLevel[];
}

export interface KpiInput {
  name: string;
  target_value: number;
  unit: string;
  period: KpiPeriod;
}

export interface Kpi extends KpiInput {
  id: string;
  current_value: number | null;
  measured: boolean;
}

export interface MissionInput {
  name: string;
  goal: string;
  kpis: KpiInput[];
  budget_daily: number | null;
  budget_monthly: number | null;
  budget_total: number | null;
}

export interface Mission {
  id: string;
  slug: string;
  name: string;
  goal: string;
  status: MissionStatus;
  template_key: string | null;
  template_name: string | null;
  kill_switch: boolean;
  kill_switch_reason: string;
  budget_daily: number | null;
  budget_monthly: number | null;
  budget_total: number | null;
  currency: string;
  brain_path: string;
  kpis: Kpi[];
  allowed_actions: MissionAction[];
  pending_requests: number;
  created_at: string;
  updated_at: string;
  started_at: string | null;
  paused_at: string | null;
  completed_at: string | null;
  archived_at: string | null;
  brain_note?: "created" | "existing";
}

export interface MissionTemplate {
  key: string;
  name: string;
  description: string;
  goal_template: string;
  default_kpis: KpiInput[];
  departments: { name: string; roles: string[] }[];
  is_builtin: boolean;
  version: number;
}

export interface LevelPolicy {
  code: RiskLevel;
  name: string;
  examples: string;
  default_mode: PolicyMode;
  global_mode: PolicyMode | null;
  mission_mode: PolicyMode | null;
  effective_mode: PolicyMode;
  source: "default" | "global" | "mission";
  locked: boolean;
  locked_reason: string;
  stopped_by_kill_switch: boolean;
}

export interface PolicyView {
  mission_id: string | null;
  levels: LevelPolicy[];
  kill_switch: KillSwitch;
  mission_kill_switch: boolean | null;
}

export interface PolicyDecision {
  outcome: "allowed" | "requires_approval" | "blocked";
  risk_level: RiskLevel;
  effective_mode: PolicyMode;
  source: string;
  reasons: string[];
  kill_switch_active: boolean;
}

export type ActionStatus = "allowed" | "pending" | "blocked" | "approved" | "rejected" | "cancelled";

export interface ActionRequestRecord {
  id: string;
  mission_id: string | null;
  mission_name: string | null;
  risk_level: RiskLevel;
  action_type: string;
  summary: string;
  requested_by_type: string;
  requested_by_label: string;
  status: ActionStatus;
  policy_reason: string;
  decided_at: string | null;
  decision_note: string;
  created_at: string;
}

export interface EditableSetting {
  key: string;
  label: string;
  description: string;
  kind: "int" | "money";
  group: string;
  value: number | null;
  env_value: number | null;
  source: "env" | "database";
  minimum: number;
  maximum: number;
  nullable: boolean;
  permission: string;
  can_edit: boolean;
}

export interface ReadOnlySetting {
  key: string;
  label: string;
  value: unknown;
  note: string;
  locked: boolean;
}

export interface SettingsView {
  editable: EditableSetting[];
  locked: ReadOnlySetting[];
  environment: ReadOnlySetting[];
  providers: ReadOnlySetting[];
}

export interface Me {
  id: string;
  username: string;
  email: string;
  full_name: string;
  is_active: boolean;
  roles: string[];
  permissions: string[];
  last_login_at: string | null;
  created_at: string;
  session_id: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: Me;
}

export interface UserRecord {
  id: string;
  username: string;
  email: string;
  full_name: string;
  is_active: boolean;
  roles: string[];
  last_login_at: string | null;
  created_at: string;
}

export interface RoleRecord {
  name: string;
  description: string;
  is_system: boolean;
  permissions: string[];
}

export interface SessionRecord {
  id: string;
  user_agent: string;
  ip_address: string | null;
  created_at: string;
  last_used_at: string;
  expires_at: string;
  current: boolean;
}

export interface AuditLogEntry {
  id: string;
  created_at: string;
  actor_type: string;
  actor_id: string | null;
  actor_label: string;
  action: string;
  resource_type: string | null;
  resource_id: string | null;
  outcome: "success" | "failure" | "denied";
  ip_address: string | null;
  request_id: string | null;
  details: Record<string, unknown>;
}

export interface AuditLogPage {
  items: AuditLogEntry[];
  total: number;
  limit: number;
  offset: number;
}

// ---------------------------------------------------------------- Brain (Phase 3)

export interface BrainTreeFolder {
  kind: "folder";
  name: string;
  path: string;
  children: BrainTreeNode[];
}

export interface BrainTreeNote {
  kind: "note";
  name: string;
  path: string;
  title: string;
  indexed: boolean;
  note_type: string;
  mission: string | null;
  agent: string | null;
  tags: string[];
  locked: boolean;
  pinned: boolean;
  trust: string;
  has_secrets: boolean;
}

export type BrainTreeNode = BrainTreeFolder | BrainTreeNote;

export interface BrainLink {
  target: string;
  path: string | null;
  heading: string | null;
  alias: string | null;
  origin: string;
  resolved: boolean;
}

export interface SecretFinding {
  kind: string;
  line: number;
}

export interface BrainNote {
  path: string;
  content: string;
  content_hash: string;
  frontmatter: Record<string, unknown>;
  frontmatter_error: string | null;
  body: string;
  title: string;
  note_type: string;
  trust: string;
  locked: boolean;
  pinned: boolean;
  size_bytes: number;
  modified_at: string | null;
  secret_findings: SecretFinding[];
  outgoing_links: BrainLink[];
  backlinks: { path: string; title: string }[];
  obsidian_uri: string;
  can_edit: boolean;
}

export interface BrainPreview {
  path: string;
  exists: boolean;
  content: string;
  content_hash: string;
  diff: string;
  lines_added: number;
  lines_removed: number;
  secret_findings: SecretFinding[];
  errors: string[];
  warnings: string[];
}

export interface BrainWriteResult {
  path: string;
  content_hash: string;
  commit: string | null;
  created: boolean;
  lines_added: number;
  lines_removed: number;
}

export interface BrainCommit {
  commit: string;
  short: string;
  author: string;
  date: string;
  message: string;
}

export interface BrainVersion {
  path: string;
  commit: string;
  content: string;
  diff: string;
}

export interface BrainSearchHit {
  path: string;
  title: string;
  note_type: string;
  mission: string | null;
  trust: string;
  score: number;
  snippet: string;
  match: string;
}

export type BrainSearchMode = "hybrid" | "keyword" | "semantic";

export interface BrainSearchResult {
  query: string;
  mode: BrainSearchMode;
  embedding_model: string | null;
  embedding_is_mock: boolean;
  results: BrainSearchHit[];
}

export interface BrainFacets {
  types: string[];
  missions: string[];
  agents: string[];
  tags: string[];
}

export interface BrainSyncResult {
  added: number;
  updated: number;
  removed: number;
  skipped: number;
  secret_flagged: number;
  embeddings_updated: number;
  commit: string | null;
  finished_at: string | null;
  error: string | null;
}

export interface BrainHealth {
  vault: { path: string; exists: boolean; writable: boolean; file_count: number; size_bytes: number; missing_folders: string[] };
  index: {
    notes: number;
    by_type: Record<string, number>;
    not_indexed: number;
    unresolved_links: number;
    frontmatter_errors: string[];
    secret_flagged: string[];
    duplicates: string[][];
    stale: string[];
  };
  embeddings: {
    provider: string;
    model: string | null;
    available: boolean;
    is_mock: boolean;
    embedded_notes: number;
    embeddable_notes: number;
    pending: number;
    models: Record<string, number>;
  };
  versioning: {
    enabled: boolean;
    git_available: boolean;
    initialized: boolean;
    last_commit: BrainCommit | null;
    uncommitted_changes: number;
  };
  sync: { watcher_enabled: boolean; interval_seconds: number; last: BrainSyncResult | null };
}

export interface BrainContextRequest {
  agent?: string;
  mission?: string;
  task_path?: string;
  query?: string;
  max_tokens?: number;
}

export interface BrainContext {
  content: string;
  token_budget: number;
  token_estimate: number;
  token_estimate_note: string;
  sections: {
    key: string;
    title: string;
    tokens: number;
    items: { path: string; title: string; trust: string; tokens: number; truncated: boolean; reason: string }[];
  }[];
  omitted: { path: string; reason: string }[];
}
