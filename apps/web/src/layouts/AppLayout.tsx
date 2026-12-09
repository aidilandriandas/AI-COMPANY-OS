import { useCallback } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { KillSwitchBanner } from "../components/missions/KillSwitchBanner";
import { MissionSwitcher } from "../components/missions/MissionSwitcher";
import { NotificationBell } from "../components/notifications/NotificationBell";
import { useAutoRefresh } from "../hooks/useAutoRefresh";
import { api } from "../services/api";
import { useAuthStore } from "../stores/authStore";
import { useKillSwitchStore } from "../stores/killSwitchStore";
import { useMissionStore } from "../stores/missionStore";
import { NAV_ITEMS } from "./navigation";

const TITLES: Record<string, { title: string; subtitle: string }> = {
  "/": { title: "Executive Dashboard", subtitle: "Ringkasan status sistem perusahaan AI" },
  "/missions": { title: "Mission Center", subtitle: "Misi perusahaan: tujuan, KPI, anggaran, status, dan kebijakan otonomi" },
  "/settings": { title: "Settings", subtitle: "Policy Engine, Kill Switch, dan pengaturan operasional" },
  "/users": { title: "Users & Access", subtitle: "Akun manusia, role, dan hak akses (RBAC)" },
  "/brain": { title: "Brain Explorer", subtitle: "Otak permanen perusahaan — kompatibel Obsidian, tetap ada saat provider AI diganti" },
  "/audit": { title: "Audit Log", subtitle: "Catatan semua tindakan penting — tidak dapat diubah atau dihapus" },
  "/employees": { title: "Employee Center", subtitle: "AI Employees, Executive Layer, dan Agent Template Library" },
  "/office": { title: "AI Office", subtitle: "Kantor visual real-time — status, handoff, dan aktivitas nyata dari backend" },
  "/production": { title: "Production Monitor", subtitle: "Antrean, task run, progres, error, dan retry runtime agent" },
  "/library": { title: "Content & Asset Library", subtitle: "Video hasil produksi AI — tonton, cek QC, fakta, aset, dan unduh" },
  "/workflow": { title: "Workflow Studio", subtitle: "Tahap workflow misi, agent per tahap, langkah eksekusi, dan retry" },
  "/approvals": { title: "Approval Center", subtitle: "Review paket video / situs, checklist, lalu Setujui / Revisi / Tolak — approval terikat hash file" },
  "/publishing": { title: "Publishing Center", subtitle: "Jadwal upload, akun platform (OAuth resmi), mode manual, dan status publikasi" },
  "/studio": { title: "Website & Startup Studio", subtitle: "Situs statis, artikel bersumber, dokumen startup, kode MVP, deploy & promosi (approval R3)" },
  "/analytics": { title: "Analytics Center", subtitle: "Statistik nyata per misi & platform, rekomendasi berbasis aturan, dan pelajaran ke Brain" },
  "/finance": { title: "Finance & Budget", subtitle: "Token, pemakaian API, biaya per misi / agent / output, dan batas anggaran harian / bulanan" },
  "/integrations": { title: "Integrations & Tools", subtitle: "Status koneksi nyata, registry tool, dan tool yang dipasang ke AI Employee" },
  "/monitoring": { title: "Monitoring & Backup", subtitle: "Storage, kuota, pembersihan, retensi, backup database + Brain, dan housekeeping terjadwal" },
  "/account": { title: "Akun Saya", subtitle: "Password dan sesi login" },
};

export function AppLayout({ currentPhase }: { currentPhase: number }) {
  const user = useAuthStore((s) => s.user);
  const location = useLocation();
  const navigate = useNavigate();
  const permissions = new Set(user?.permissions ?? []);
  const heading = TITLES[location.pathname] ?? TITLES["/"];
  const canReadMissions = permissions.has("missions:read");
  const loadMissions = useMissionStore((s) => s.load);
  const refreshKillSwitch = useKillSwitchStore((s) => s.refresh);
  const poll = useCallback(() => {
    void refreshKillSwitch();
    if (canReadMissions) void loadMissions();
  }, [refreshKillSwitch, loadMissions, canReadMissions]);
  useAutoRefresh(poll, 30_000);

  const items = NAV_ITEMS.filter((item) => !item.permission || item.phase > currentPhase || permissions.has(item.permission));

  async function onLogout() {
    await api.logout();
    navigate("/login", { replace: true });
  }

  return (
    <div className="flex min-h-screen bg-slate-950 text-slate-100">
      <aside className="hidden w-64 shrink-0 flex-col border-r border-slate-800 bg-slate-900/60 md:flex">
        <div className="px-5 py-5">
          <div className="text-lg font-semibold tracking-tight">
            AI Company <span className="text-indigo-400">OS</span>
          </div>
          <div className="mt-0.5 text-xs text-slate-500">Manager Control Center</div>
        </div>
        <nav aria-label="Navigasi utama" className="flex-1 space-y-0.5 px-3 pb-6">
          {items.map((item) => {
            const available = item.phase <= currentPhase && item.path !== undefined;
            const base = "flex items-center gap-3 rounded-lg px-3 py-2 text-sm";
            const content = (
              <>
                <span aria-hidden className="w-4 text-center">
                  {item.icon}
                </span>
                <span className="flex-1 truncate">{item.label}</span>
                {!available && (
                  <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] text-slate-500">Phase {item.phase}</span>
                )}
              </>
            );
            if (available) {
              return (
                <NavLink
                  key={item.key}
                  to={item.path!}
                  end
                  data-testid={`nav-${item.key}`}
                  className={({ isActive }) =>
                    `${base} ${isActive ? "bg-indigo-500/15 text-indigo-200" : "text-slate-300 hover:bg-slate-800/60"}`
                  }
                >
                  {content}
                </NavLink>
              );
            }
            return (
              <div
                key={item.key}
                data-testid={`nav-${item.key}`}
                aria-disabled
                title={`Tersedia di Phase ${item.phase}`}
                className={`${base} cursor-not-allowed text-slate-600`}
              >
                {content}
              </div>
            );
          })}
        </nav>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 px-6 py-4">
          <div>
            <h1 className="text-xl font-semibold tracking-tight">{heading.title}</h1>
            <p className="text-sm text-slate-400">{heading.subtitle}</p>
          </div>
          <div className="flex flex-wrap items-center gap-2 text-xs">
            {canReadMissions && <MissionSwitcher />}
            <span className="rounded-full border border-slate-700 px-3 py-1 text-slate-300">Phase {currentPhase}</span>
            {canReadMissions && <NotificationBell />}
            {user && (
              <>
                <NavLink
                  to="/account"
                  data-testid="user-menu"
                  className="rounded-full border border-slate-700 px-3 py-1 text-slate-200 hover:bg-slate-800"
                  title="Akun Saya"
                >
                  {user.full_name || user.username} · <span className="text-indigo-300">{user.roles.join(", ")}</span>
                </NavLink>
                <button
                  type="button"
                  onClick={onLogout}
                  className="rounded-full border border-slate-700 px-3 py-1 text-slate-300 hover:bg-slate-800"
                >
                  Keluar
                </button>
              </>
            )}
          </div>
        </header>
        <KillSwitchBanner />
        <main className="flex-1 px-6 py-6">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
