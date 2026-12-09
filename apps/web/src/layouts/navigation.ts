export interface NavItem {
  key: string;
  label: string;
  icon: string;
  /** Fase saat halaman ini dibangun. Item dengan fase > fase aktif ditampilkan nonaktif. */
  phase: number;
  /** Path halaman (hanya untuk halaman yang sudah dibangun). */
  path?: string;
  /** Permission yang dibutuhkan; item disembunyikan bila user tidak memilikinya. */
  permission?: string;
}

export const NAV_ITEMS: NavItem[] = [
  { key: "dashboard", label: "Executive Dashboard", icon: "◧", phase: 1, path: "/", permission: "dashboard:read" },
  { key: "missions", label: "Mission Center", icon: "◎", phase: 4, path: "/missions", permission: "missions:read" },
  { key: "employees", label: "Employee Center", icon: "◉", phase: 5, path: "/employees", permission: "missions:read" },
  { key: "workflow", label: "Workflow Studio", icon: "⇄", phase: 6, path: "/workflow", permission: "missions:read" },
  { key: "office", label: "AI Office", icon: "▦", phase: 5, path: "/office", permission: "missions:read" },
  { key: "production", label: "Production Monitor", icon: "▶", phase: 6, path: "/production", permission: "missions:read" },
  { key: "brain", label: "Brain Explorer", icon: "✺", phase: 3, path: "/brain", permission: "brain:read" },
  { key: "library", label: "Content & Assets", icon: "▤", phase: 7, path: "/library", permission: "missions:read" },
  { key: "studio", label: "Website & Startup", icon: "◇", phase: 9, path: "/studio", permission: "missions:read" },
  { key: "approval", label: "Approval Center", icon: "✓", phase: 8, path: "/approvals", permission: "missions:read" },
  { key: "publishing", label: "Publishing Center", icon: "↑", phase: 8, path: "/publishing", permission: "missions:read" },
  { key: "analytics", label: "Analytics Center", icon: "◔", phase: 10, path: "/analytics", permission: "missions:read" },
  { key: "finance", label: "Finance & Budget", icon: "¤", phase: 10, path: "/finance", permission: "missions:read" },
  { key: "integrations", label: "Integrations & Tools", icon: "⚙", phase: 10, path: "/integrations", permission: "missions:read" },
  { key: "monitoring", label: "Monitoring & Backup", icon: "♥", phase: 10, path: "/monitoring", permission: "system:read" },
  { key: "users", label: "Users & Access", icon: "☺", phase: 2, path: "/users", permission: "users:read" },
  { key: "audit", label: "Audit Log", icon: "☷", phase: 2, path: "/audit", permission: "audit:read" },
  { key: "settings", label: "Settings", icon: "☰", phase: 4, path: "/settings", permission: "settings:read" },
];
