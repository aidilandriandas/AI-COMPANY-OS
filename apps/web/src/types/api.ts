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
  workflow: WorkflowStage[];
  is_builtin: boolean;
  version: number;
}

export interface WorkflowStage {
  key: string;
  name: string;
  roles: string[];
  risk_level: RiskLevel;
  note: string;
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

// ---------------------------------------------------------------- Phase 5: Company

export type EmployeeStatus = "active" | "idle" | "working" | "waiting" | "error" | "disabled" | "meeting";
export type TaskStatus = "todo" | "assigned" | "in_progress" | "waiting" | "done" | "failed" | "cancelled";
export type PlanStatus = "proposed" | "approved" | "rejected" | "superseded";

export interface ToolInfo {
  key: string;
  name: string;
  description: string;
  risk_level: RiskLevel;
  available_phase: number;
}

export interface AgentTemplateInput {
  title: string;
  department: string;
  description: string;
  system_prompt: string;
  skills: string[];
  tools: string[];
  max_risk_level: RiskLevel;
}

export interface AgentTemplate extends AgentTemplateInput {
  id: string;
  key: string;
  is_builtin: boolean;
  version: number;
  used_by: number;
}

export interface Employee {
  id: string;
  code: string;
  name: string;
  title: string;
  mission_id: string | null;
  mission_slug: string | null;
  mission_name: string | null;
  department_id: string | null;
  department_name: string | null;
  template_key: string | null;
  executive_role: "ceo" | "operations" | "brain_keeper" | null;
  description: string;
  system_prompt: string;
  skills: string[];
  tools: string[];
  max_risk_level: RiskLevel;
  provider: string;
  model: string;
  provider_state: string;
  status: EmployeeStatus;
  status_message: string;
  brain_path: string;
  brain_note_exists: boolean;
  open_tasks: number;
  disabled_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface EmployeeProfileInput {
  name: string;
  title: string;
  description: string;
  system_prompt: string;
  skills: string[];
  tools: string[];
  max_risk_level: RiskLevel;
  provider: string;
  model: string;
}

export interface Task {
  id: string;
  mission_id: string;
  title: string;
  description: string;
  status: TaskStatus;
  priority: number;
  risk_level: RiskLevel;
  stage: string;
  assignee_id: string | null;
  assignee_name: string | null;
  assignee_title: string | null;
  created_by_type: string;
  created_by_label: string;
  brain_path: string;
  created_at: string;
  updated_at: string;
  completed_at: string | null;
}

export interface TaskInput {
  title: string;
  description?: string;
  priority?: number;
  risk_level?: RiskLevel;
  stage?: string;
  assignee_id?: string | null;
}

export interface PlanEmployee {
  template_key: string;
  title: string;
  max_risk_level: RiskLevel;
}

export interface PlanTask {
  title: string;
  role: string | null;
  stage: string;
  risk_level: RiskLevel;
  priority: number;
  description: string;
}

export interface PlanContent {
  mock: boolean;
  basis: "template" | "goal_keywords";
  provider: string;
  model: string;
  summary: string;
  goal: string;
  template: string | null;
  departments: { name: string; employees: PlanEmployee[] }[];
  workflow: WorkflowStage[];
  tools: string[];
  estimated_cost: { currency: string; per_day: number; per_month: number; basis: string };
  risks: string[];
  approvals_required: { stage: string; name: string; risk_level: RiskLevel; mode: string }[];
  initial_tasks: PlanTask[];
  context: { snapshot_id: string | null; notes: string[]; tokens: number };
  edited?: boolean;
}

export interface MissionPlan {
  id: string;
  mission_id: string;
  version: number;
  status: PlanStatus;
  summary: string;
  plan: PlanContent;
  author_label: string;
  provider: string;
  model: string;
  is_mock: boolean;
  context_snapshot_id: string | null;
  edited: boolean;
  decided_at: string | null;
  decision_note: string;
  created_at: string;
  updated_at: string;
}

export interface PlanUpdate {
  summary: string;
  departments: { name: string; employees: { template_key: string }[] }[];
  initial_tasks: PlanTask[];
}

export interface PlanApproved {
  plan: MissionPlan;
  hired: Employee[];
  tasks_created: number;
  mission_status: MissionStatus;
}

export interface OfficeEmployee {
  id: string;
  code: string;
  name: string;
  title: string;
  status: EmployeeStatus;
  status_message: string;
  executive_role: string | null;
  open_tasks: number;
  current_task: string | null;
  provider: string;
  model: string;
  provider_mock: boolean;
  mission_id: string | null;
  run_id: string | null;
  run_status: RunStatus | null;
  step_index: number;
  step_total: number;
  current_step: string;
  last_handoff: string;
  avatar?: string | null;
}

export interface OfficeRoom {
  key: string;
  name: string;
  department_id: string | null;
  employees: OfficeEmployee[];
}

export interface OfficeFloor {
  key: string;
  name: string;
  level: number;
  mission_id: string | null;
  mission_slug: string | null;
  mission_status: MissionStatus | null;
  kill_switch: boolean;
  rooms: OfficeRoom[];
  custom_layout?: boolean;
}

export interface OfficeView {
  enabled: boolean;
  realtime: boolean;
  realtime_path: string | null;
  max_fps: number;
  low_power: boolean;
  poll_seconds: number;
  kill_switch_active: boolean;
  floors: OfficeFloor[];
  generated_at: string;
}

// ---------------------------------------------------------------- Phase 6: orchestration

export type RunStatus = "queued" | "running" | "pausing" | "paused" | "waiting_approval" | "succeeded" | "failed" | "cancelled";

export interface TaskRun {
  id: string;
  task_id: string;
  task_title: string;
  task_stage: string;
  risk_level: RiskLevel;
  mission_id: string;
  mission_name: string;
  employee_id: string | null;
  employee_name: string | null;
  employee_title: string | null;
  status: RunStatus;
  step_index: number;
  step_total: number;
  current_step: string;
  attempt: number;
  max_attempts: number;
  auto_continue: boolean;
  provider: string;
  model: string;
  provider_mock: boolean;
  handoff_note: string;
  last_error: string;
  action_request_id: string | null;
  requested_by_label: string;
  queued_at: string | null;
  started_at: string | null;
  heartbeat_at: string | null;
  finished_at: string | null;
  created_at: string;
}

export interface RunStep {
  key: string;
  name: string;
  kind: string;
  done: boolean;
  current: boolean;
  provider: string | null;
  model: string | null;
  summary: string | null;
  at: string | null;
  attempt: number | null;
}

export interface TaskRunDetail extends TaskRun {
  steps: RunStep[];
}

export type RunAction = "pause" | "resume" | "retry" | "cancel";

export interface QueueStatus {
  backend: "celery" | "thread";
  workers_online: number;
  concurrency: number;
  broker_queue_length: number | null;
  detail: string;
  counts: Partial<Record<RunStatus, number>>;
  stale_runs: number;
  kill_switch_active: boolean;
}

export interface MissionRunResult {
  started: TaskRun[];
  message: string;
}

export interface OfficeEvent {
  id: string;
  type: string;
  level: "info" | "warn" | "error";
  message: string;
  mission_id: string | null;
  task_id: string | null;
  employee_id: string | null;
  run_id: string | null;
  actor_label: string;
  data: Record<string, unknown>;
  created_at: string;
}

export interface EmployeeMessage {
  id: string;
  kind: "instruction" | "reply";
  status: "queued" | "consumed" | "escalated" | "blocked" | "sent";
  sender_label: string;
  body: string;
  risk_level: RiskLevel;
  task_id: string | null;
  action_request_id: string | null;
  consumed_at: string | null;
  created_at: string;
}

export interface WorkflowStageDef extends WorkflowStage {
  max_attempts: number;
  steps: string[];
}


export interface StepLibraryItem {
  key: string;
  name: string;
  kind: string;
  purpose: string;
}

export interface WorkflowView {
  mission_id: string;
  mission_name: string;
  mission_status: MissionStatus;
  version: number;
  stages: WorkflowStageDef[];
  defaults: WorkflowStageDef[];
  locked: Record<string, RiskLevel>;
  roles: string[];
  step_library: StepLibraryItem[];
  max_attempts_limit: number;
}

// ---------------------------------------------------------------------------- Phase 7: Content Factory

export type ContentStatus =
  | "producing"
  | "qc_failed"
  | "ready_for_review"
  | "approved"
  | "published"
  | "rejected"
  | "failed"
  | "cancelled"
  | "archived";

export interface ContentVersionBrief {
  version: number;
  status: string;
  stage: string;
  qc_score: number | null;
  qc_passed: boolean | null;
  duration_seconds: number | null;
  video_sha256: string;
  metadata_hash: string;
  revision_note: string;
  last_error: string;
  created_at: string;
  completed_at: string | null;
}

export interface ContentSummary {
  id: string;
  kind?: "video" | "website" | "startup";
  mission_id: string;
  mission_name: string;
  title: string;
  slug: string;
  topic: string;
  status: ContentStatus;
  platforms: string[];
  current_version: number;
  version: ContentVersionBrief;
  stages_done: number;
  stages_total: number;
  thumbnail_asset_id: string | null;
  video_asset_id: string | null;
  preview_asset_id: string | null;
  voice_label: string | null;
  voice_mock: boolean;
  size_bytes: number | null;
  storage_dir: string;
  created_by_label: string;
  created_at: string;
  updated_at: string;
}

export interface ContentAsset {
  id: string;
  kind: string;
  path: string;
  name: string;
  sha256: string;
  size_bytes: number;
  mime: string;
  duration_seconds: number | null;
  origin: string;
  license: string;
  provider: string;
  is_mock: boolean;
  producer: string | null;
}

export interface ContentSource {
  key: string;
  title: string;
  url: string;
  kind: string;
  trust: string;
  note_path: string;
}

export interface ContentClaim {
  key: string;
  text: string;
  source_key: string;
  important: boolean;
  status: "verified" | "unverified" | "disputed";
  confidence: number;
  method: string;
  reason: string;
  used_in_script: boolean;
}

export interface QcFinding {
  category: string;
  severity: "info" | "warning" | "hard_fail";
  message: string;
}

export interface ContentQuality {
  total: number;
  passed: boolean;
  hard_fail: boolean;
  pass_score: number;
  scores: Record<string, number>;
  weights: Record<string, number>;
  labels: Record<string, string>;
  hard_fails: string[];
  findings: QcFinding[];
  probe: Record<string, string | number | boolean | null>;
  checked_by_label: string;
  created_at: string;
}

export interface ContentStage {
  stage: string;
  title: string;
  task_id: string;
  task_status: string;
  employee_name: string | null;
  employee_title: string | null;
  run_id: string | null;
  run_status: RunStatus | null;
  last_error: string;
}

export interface ScriptScene {
  index: number;
  kind: string;
  headline: string;
  narration: string;
  claim_keys: string[];
}

export interface PlatformMetadata {
  label: string;
  title?: string;
  caption: string;
  hashtags: string[];
  category: string;
}

export interface ContentDetail extends ContentSummary {
  brief: { title: string; topic: string; angle: string; facts: { claim: string; source_url: string; source_title: string; important: boolean }[] };
  brain_path: string;
  versions: ContentVersionBrief[];
  selected_version: number;
  script: { scenes?: ScriptScene[]; word_count?: number; writer?: string; mock?: boolean; revision_note?: string };
  voice: { label?: string; mock?: boolean; total_seconds?: number };
  platform_metadata: { platforms?: Record<string, PlatformMetadata>; hash?: string; mock?: boolean; writer?: string };
  sources: ContentSource[];
  claims: ContentClaim[];
  quality: ContentQuality | null;
  assets: ContentAsset[];
  stages: ContentStage[];
}

export interface ContentFactInput {
  claim: string;
  source_url: string;
  source_title: string;
  important: boolean;
}

export interface ContentInput {
  title: string;
  topic: string;
  angle: string;
  facts: ContentFactInput[];
  platforms: string[];
}

export interface MediaUrl {
  url: string;
  expires_at: string;
  mime: string;
  name: string;
}

export interface ContentTools {
  ffmpeg: { available: boolean; version: string | null };
  tts: { provider: string; label: string; mock: boolean; detail: string };
  script_writer: { name: string; mock: boolean };
  metadata_writer: { name: string; mock: boolean };
  search: { provider: string; mock: boolean };
  visuals: { name: string; mock: boolean };
  render_preset: string;
  storage_videos_bytes: number;
  storage_videos_path: string;
  platforms: Record<string, string>;
}

// ---------------------------------------------------------------------------- Phase 8: Approval & Publishing

export type ReviewStatus =
  | "pending_review"
  | "approved"
  | "revision_requested"
  | "rejected"
  | "expired"
  | "invalidated"
  | "superseded";

export interface ReviewMark {
  at: number;
  note: string;
}

export interface ReviewBrief {
  id: string;
  kind?: "video" | "website" | "startup";
  status: ReviewStatus;
  artifact_id: string;
  artifact_title: string;
  mission_id: string;
  mission_name: string;
  version: number;
  qc_score: number | null;
  duration_seconds: number | null;
  thumbnail_asset_id: string | null;
  platforms: string[];
  approved_platforms: string[];
  video_sha256: string;
  metadata_hash: string;
  note: string;
  marks: ReviewMark[];
  decided_by_label: string;
  decided_at: string | null;
  expires_at: string | null;
  invalid_reason: string;
  created_at: string;
}

export interface PlanItem {
  platform: string;
  label: string;
  mode: "api" | "manual";
  adapter: string;
  mock: boolean;
  account_label: string;
  proposed_at: string | null;
  window: string;
  daily_limit: number;
  reason: string;
  hash: string;
}

export interface MetadataRevision {
  revision: number;
  metadata_hash: string;
  edited_by_label: string;
  by_manager: boolean;
  note: string;
  created_at: string;
}

export type JobStatus = "scheduled" | "queued" | "uploading" | "published" | "manual_ready" | "failed" | "blocked" | "cancelled";
export type JobAction = "cancel" | "retry" | "package" | "mark_published";

export interface PublishJob {
  id: string;
  approval_id: string;
  artifact_id: string;
  artifact_title: string;
  mission_id: string;
  version: number;
  platform: string;
  platform_label: string;
  mode: "api" | "manual";
  adapter: string;
  status: JobStatus;
  scheduled_at: string;
  started_at: string | null;
  published_at: string | null;
  attempts: number;
  max_attempts: number;
  external_id: string;
  external_url: string;
  is_mock: boolean;
  last_error: string;
  video_sha256: string;
  metadata_hash: string;
  requested_by_label: string;
  expires_at: string | null;
  actions: JobAction[];
}

export interface VersionDiff {
  previous_version: number;
  revision_note: string;
  qc_before: number | null;
  qc_after: number | null;
  duration_before: number | null;
  duration_after: number | null;
  video_changed: boolean;
  scenes: { index: number; before: string; after: string }[];
  metadata_changes: { platform: string; field: string }[];
}

export interface ReviewPackage {
  review: ReviewBrief;
  content: ContentDetail;
  project?: ProjectView | null;
  subtitles_srt: string;
  plan: PlanItem[];
  cost: { total: number; currency: string; runs: number; providers: string[]; voice: string; note: string };
  diff: VersionDiff | null;
  metadata_revisions: MetadataRevision[];
  history: ReviewBrief[];
  jobs: PublishJob[];
  checklist: string[];
  integrity: { ok: boolean; problem: string; video_sha256: string; metadata_hash: string };
  expiry_days: number;
  publishing_enabled: boolean;
  auto_upload_after_approval: boolean;
  kill_switch_active: boolean;
  queue_position: number;
  queue_total: number;
  next_review_id: string | null;
  previous_review_id: string | null;
}

export interface ApproveInput {
  platforms: string[];
  checklist: string[];
  schedule_mode: "now" | "schedule";
  schedule_at: string | null;
  note: string;
}

export interface MetadataEditInput {
  platform: string;
  title?: string | null;
  caption?: string | null;
  hashtags?: string[] | null;
  note?: string;
}

export interface PublishingChannel {
  platform: string;
  label: string;
  mode: "manual" | "api";
  adapter: string;
  connected: boolean;
  mock: boolean;
  account_label: string;
  connected_at: string | null;
  connected_by_label: string;
  daily_limit: number;
  window_start: string;
  window_end: string;
  default_time: string;
  visibility: "public" | "unlisted" | "private";
  api_adapters: string[];
  kind?: "video" | "deploy" | "social";
  oauth_configured: boolean;
  netlify_configured?: boolean;
  manual_reason: string;
  upload_page: string;
}

export interface ChannelUpdateInput {
  mode?: "manual" | "api";
  daily_limit?: number;
  window_start?: string;
  window_end?: string;
  default_time?: string;
  visibility?: "public" | "unlisted" | "private";
}

export interface PublishingStatus {
  publishing_enabled: boolean;
  auto_upload_after_approval: boolean;
  require_manager_review_before_upload: boolean;
  allow_unapproved_publish: boolean;
  kill_switch_active: boolean;
  pending_reviews: number;
  jobs: Record<string, number>;
  queue_backend: string;
  timezone: string;
  channels: PublishingChannel[];
  checklist: string[];
}

export interface ManualPackage {
  job_id: string;
  platform: string;
  kind?: "video" | "deploy" | "social";
  site_url?: string;
  url_missing?: boolean;
  label: string;
  upload_page: string;
  title: string;
  caption: string;
  hashtags: string[];
  video_asset_id: string | null;
  thumbnail_asset_id: string | null;
  video_sha256: string;
  approval_valid: boolean;
  hash_ok: boolean;
  expires_at: string | null;
  suggested_time: string;
}

export interface AppNotification {
  id: string;
  kind: string;
  level: "info" | "success" | "warning" | "error";
  title: string;
  message: string;
  link: string;
  read: boolean;
  created_at: string;
}

export interface NotificationList {
  items: AppNotification[];
  unread: number;
}

// ---------------------------------------------------------------------------- Phase 9: Website & Startup

export type ProjectKind = "website" | "startup";

export interface ProjectArticleRow {
  slug: string;
  title: string;
  written: boolean;
  word_count: number | null;
  reason: string | null;
  description: string | null;
}

export interface ProjectMvp {
  files: string[];
  commit: string;
  branch: string;
  note: string;
  tests: { ran: boolean; passed: boolean | null; output: string; tests?: number; pass?: number; fail?: number } | null;
  commits: { commit: string; message: string; date: string }[];
  repo_path: string;
}

export interface ProjectView {
  kind: ProjectKind;
  brief: ProjectBrief;
  pages: string[];
  site_files: [string, { sha256: string; bytes: number }][];
  tree_hash: string;
  articles: ProjectArticleRow[];
  documents: { name: string; title: string }[];
  validation: { score: number; verdict: string; method: string; items: { key: string; label: string; weight: number; passed: boolean }[] } | null;
  prd: { stories: { id: string; feature: string; story: string; acceptance: string[] }[] } | null;
  mvp: ProjectMvp | null;
  hosted: { provider: string; url: string; site_name: string; last_deployed_at: string | null }[];
  storage_path: string;
}

export interface ProjectBrief {
  kind: ProjectKind;
  name: string;
  tagline: string;
  description: string;
  topic: string;
  base_url: string;
  contact_email: string;
  articles?: { title: string; summary: string; facts: ContentFactInput[] }[];
  problem?: string;
  solution?: string;
  audience?: string;
  differentiation?: string;
  revenue_model?: string;
  features?: { title: string; description: string }[];
  facts?: ContentFactInput[];
}

export interface ProjectSummary extends ContentSummary {
  site_url: string;
}

export interface ProjectDetail extends Omit<ContentDetail, "brief"> {
  brief: ProjectBrief;
  site_url: string;
  project: ProjectView;
}

export interface ProjectInput {
  kind: ProjectKind;
  name: string;
  tagline: string;
  description: string;
  topic: string;
  base_url: string;
  contact_email: string;
  articles: { title: string; summary: string; facts: ContentFactInput[] }[];
  problem: string;
  solution: string;
  audience: string;
  differentiation: string;
  revenue_model: string;
  features: { title: string; description: string }[];
  facts: ContentFactInput[];
  platforms: string[];
}

export interface ProjectTools {
  site_builder: { name: string; mock: boolean };
  article_writer: { name: string; mock: boolean };
  startup_writer: { name: string; mock: boolean };
  mvp_generator: { name: string; mock: boolean };
  promo_writer: { name: string; mock: boolean };
  git: { available: boolean };
  node: { available: boolean; version: string };
  netlify: { configured: boolean };
  search: { provider: string; mock: boolean };
  storage_bytes: number;
  platforms: Record<string, string>;
}

export interface TrafficReport {
  artifact_id: string;
  site_url: string;
  deploys: { platform: string; label: string; status: string; mode: string; mock: boolean; url: string; published_at: string | null; scheduled_at: string }[];
  posts: { platform: string; label: string; status: string; mode: string; mock: boolean; url: string; published_at: string | null; scheduled_at: string }[];
  analytics_connected: boolean;
  note: string;
}

// ---------------------------------------------------------------------------- Phase 10: Finance & Budget

export type FinancePeriod = "daily" | "monthly" | "all";

export interface CostBreakdownRow {
  key: string;
  label: string;
  calls: number;
  tokens: number;
  cost: number;
  mock: boolean;
  artifact_id?: string;
}

export interface BudgetLimitStatus {
  scope: "global" | "mission" | "employee" | "output";
  label: string;
  period: string;
  limit: number;
  spent: number;
  remaining: number;
  ratio: number;
  exhausted: boolean;
}

export interface FinanceReport {
  period: FinancePeriod;
  since: string | null;
  currency: string;
  calls: number;
  mock_calls: number;
  input_tokens: number;
  output_tokens: number;
  total_cost: number;
  by_mission: CostBreakdownRow[];
  by_employee: CostBreakdownRow[];
  by_kind: CostBreakdownRow[];
  by_provider: CostBreakdownRow[];
  by_output: CostBreakdownRow[];
  series: { day: string; cost: number; tokens: number; calls: number }[];
  limits: BudgetLimitStatus[];
  global_limits: { daily: number | null; monthly: number | null; output: number | null };
  note: string;
}

export interface CostRecordRow {
  id: string;
  created_at: string;
  kind: string;
  provider: string;
  model: string;
  purpose: string;
  employee: string;
  mission_id: string | null;
  input_tokens: number;
  output_tokens: number;
  units: number;
  unit_label: string;
  cost: number;
  is_mock: boolean;
}

export interface EmployeeBudget {
  id: string;
  name: string;
  title: string;
  mission_id: string | null;
  provider: string;
  model: string;
  mock: boolean;
  budget_daily: number | null;
  budget_monthly: number | null;
  spent_today: number;
  spent_month: number;
}

// ---------------------------------------------------------------------------- Phase 10: Analytics Center

export interface AnalyticsRecommendation {
  id: string;
  severity: "good" | "info" | "warning";
  title: string;
  detail: string;
  evidence: Record<string, unknown>;
  method: string;
}

export interface PlatformStats {
  platform: string;
  total: number;
  mock: number;
  by_status: Record<string, number>;
  published: number;
  failed: number;
  manual: number;
  success_rate: number | null;
}

export interface AnalyticsOverview {
  period: { start: string; end: string; days: number };
  mission_id: string | null;
  outputs: {
    total: number;
    by_kind: Record<string, number>;
    by_status: Record<string, number>;
    versions: number;
    revisions: number;
    qc_failed: number;
    qc_avg: number | null;
  };
  reviews: {
    decided: number;
    approved: number;
    revision_requested: number;
    rejected: number;
    approval_rate: number | null;
    revision_rate: number | null;
    pending: number;
  };
  publishing: { platforms: PlatformStats[]; published: number; failed: number; mock: number; api_connected: string[] };
  runs: { by_status: Record<string, number>; succeeded: number; failed: number; failure_rate: number | null; avg_seconds: number | null };
  cost: { total: number; tokens: number; calls: number; mock_calls: number };
  series: { day: string; outputs: number; published: number; failed_runs: number }[];
  by_mission: { mission_id: string; name: string; slug: string; status: string; outputs: number; published: number; failed_runs: number; cost: number }[];
  external: { connected: boolean; note: string };
  recommendations: AnalyticsRecommendation[];
  method: string;
  method_label: string;
}

export interface AnalyticsReportRecord {
  id: string;
  created_at: string | null;
  mission_id: string | null;
  period_start: string;
  period_end: string;
  method: string;
  method_label: string;
  summary: Record<string, unknown>;
  recommendations: AnalyticsRecommendation[];
  brain_path: string;
  created_by_label: string;
}

// ---------------------------------------------------------------------------- Phase 10: Brain Explorer lanjutan

export interface BrainGraphNode {
  id: string;
  title: string;
  type: string;
  mission: string | null;
  pinned: boolean;
  locked: boolean;
  archived: boolean;
  trust: string;
  degree: number;
}

export interface BrainGraph {
  nodes: BrainGraphNode[];
  edges: { source: string; target: string }[];
  total_notes: number;
  truncated: boolean;
}

export interface BrainAnswer {
  question: string;
  answer: string;
  citations: { n: number; path: string; title: string; trust: string; excerpt: string }[];
  provider: string;
  mock: boolean;
  note: string;
}

export interface MindSnapshot {
  id: string;
  created_at: string | null;
  purpose: string;
  agent: string | null;
  mission: string | null;
  task_path: string | null;
  provider: string | null;
  model: string | null;
  token_budget: number;
  token_estimate: number;
  sections: { key: string; title: string; tokens: number; items: { path: string; title: string; trust: string; reason: string }[] }[];
  content?: string;
}

export interface InboxItem {
  path: string;
  title: string;
  status: string;
  target: string | null;
  agent: string | null;
  created: string | null;
  decided_by: string | null;
}

export interface TimelineEntry {
  commit: string;
  short: string;
  author: string;
  date: string;
  message: string;
  files: string[];
  file_count: number;
}

export interface KeeperResult {
  path: string;
  changes: number;
  stale: number;
  duplicates: number;
  inbox: number;
}

// ---------------------------------------------------------------- Phase 10: AI Office v3

export type MeetingStatus = "running" | "completed" | "failed" | "cancelled";

export interface MeetingDecision {
  text: string;
  risk_level: string;
  status: "recorded" | "waiting_approval" | "blocked";
  action_request_id: string | null;
}

export interface MeetingTurn {
  round: number;
  employee_id: string | null;
  speaker: string;
  text: string;
  provider: string;
  model: string;
  tokens: number;
  created_at: string | null;
}

export interface Meeting {
  id: string;
  mission_id: string | null;
  agenda: string;
  status: MeetingStatus;
  max_rounds: number;
  rounds_done: number;
  called_by_label: string;
  summary: string;
  decisions: MeetingDecision[];
  minutes_path: string;
  decisions_path: string;
  tokens: number;
  cost: number;
  last_error: string;
  created_at: string | null;
  finished_at: string | null;
  participants: { id: string; code: string; name: string; title: string; provider: string; mock: boolean }[];
  turns?: MeetingTurn[];
}

export interface MeetingConfig {
  max_rounds: number;
  min_participants: number;
  max_participants: number;
  daily_standup: boolean;
}

export interface StandupReport {
  employee_id: string;
  name: string;
  title: string;
  mission_id: string | null;
  yesterday: string;
  today: string;
  blockers: string;
  brain_path?: string;
}

export interface StandupView {
  day: string;
  enabled: boolean;
  reports: StandupReport[];
}

export interface LayoutRoom {
  key: string;
  name: string;
  department_id: string | null;
}

export interface LayoutDesk {
  room: string;
  avatar: string;
}

export interface OfficeLayoutView {
  floor: string;
  rooms: LayoutRoom[];
  desks: Record<string, LayoutDesk>;
  version: number;
  updated_by_label: string;
  custom: boolean;
  avatars: string[];
}

export interface ReplayView {
  since: string;
  until: string;
  total: number;
  truncated: boolean;
  events: OfficeEvent[];
}

// ---------------------------------------------------------------- Phase 10: monitoring & integrations

export interface StorageUsage {
  provider: string;
  total_bytes: number;
  total_gb: number;
  categories: { name: string; bytes: number; gb: number }[];
  missions: { mission_id: string; name: string; slug: string; status: string; bytes: number; gb: number }[];
  vault: { bytes: number; git_bytes: number; notes_bytes: number };
  backups_bytes: number;
  disk: { total_gb: number; free_gb: number };
  quota: {
    max_gb: number | null;
    max_temp_gb: number | null;
    max_mission_gb: number | null;
    warning_free_gb: number;
    temp_retention_hours: number;
    retention_days: number | null;
  };
  warnings: { level: "warning" | "critical"; message: string }[];
}

export interface HousekeepingJob {
  job: string;
  enabled: boolean;
  ok?: boolean;
  message?: string;
  last_run?: string;
  period?: string | null;
}

export interface BackupItem {
  id: string;
  status: "running" | "succeeded" | "failed";
  trigger: "manual" | "schedule";
  created_at: string;
  finished_at: string | null;
  file_name: string;
  available: boolean;
  size_bytes: number;
  sha256: string;
  method: string;
  rotated: boolean;
  error: string;
  created_by_label: string;
}

export interface SystemMonitor {
  storage: StorageUsage;
  housekeeping: HousekeepingJob[];
  housekeeping_interval_seconds: number;
  backup: { interval_hours: number; keep: number; last_success: BackupItem | null };
}

export interface RetentionCandidate {
  version_id: string;
  artifact: string;
  version: number;
  status: string;
  mission: string;
  storage_dir: string;
  bytes: number;
  updated_at: string;
}

export type ConnectionState =
  | "connected"
  | "configured"
  | "mock"
  | "local"
  | "manual"
  | "available"
  | "missing"
  | "not_configured"
  | "not_implemented";

export interface IntegrationConnection {
  key: string;
  category: "ai" | "publishing" | "system";
  name: string;
  state: ConnectionState;
  mock: boolean;
  detail: string;
  configure: string;
  link: string | null;
}

export interface ToolEntry {
  key: string;
  name: string;
  description: string;
  risk_level: string;
  available_phase: number;
  employees: number;
  holders: { id: string; name: string; title: string; mission: string }[];
  missions: string[];
}

export interface IntegrationsOverview {
  connections: IntegrationConnection[];
  tools: ToolEntry[];
}

export interface DetectedModel {
  id: string;
  label: string;
  /** true = ada harga; false = belum ada harga (ditolak saat dipakai); null = gratis (lokal) */
  priced: boolean | null;
}

export interface AIProviderState {
  models: DetectedModel[];
  tested_at: string | null;
  has_key?: boolean;
  key_source?: "settings" | "env" | null;
  key_hint?: string | null;
  prices?: Record<string, [number, number]>;
  prices_from_settings?: string[];
  base_url?: string;
  base_url_source?: "settings" | "env";
}

export type AIProvidersView = Record<"anthropic" | "gemini" | "ollama", AIProviderState>;

export interface AIProviderTestResult {
  ok: boolean;
  message: string;
  models: DetectedModel[];
}

export interface AIProviderUpdate {
  api_key?: string;
  clear_key?: boolean;
  gemini_prices?: Record<string, [number, number]>;
  ollama_base_url?: string;
}
