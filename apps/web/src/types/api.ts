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
  metrics: Metric[];
  safety: SafetyStatus;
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
