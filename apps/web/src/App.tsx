import { useEffect, type ReactNode } from "react";
import { BrowserRouter, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { AppLayout } from "./layouts/AppLayout";
import { AccountPage } from "./pages/AccountPage";
import { ApprovalCenterPage } from "./pages/ApprovalCenterPage";
import { AuditLogPage } from "./pages/AuditLogPage";
import { BrainPage } from "./pages/BrainPage";
import { DashboardRoute } from "./pages/DashboardRoute";
import { FinancePage } from "./pages/FinancePage";
import { IntegrationsPage } from "./pages/IntegrationsPage";
import { MonitoringPage } from "./pages/MonitoringPage";
import { AnalyticsPage } from "./pages/AnalyticsPage";
import { EmployeesPage } from "./pages/EmployeesPage";
import { LibraryPage } from "./pages/LibraryPage";
import { LoginPage } from "./pages/LoginPage";
import { MissionsPage } from "./pages/MissionsPage";
import { OfficePage } from "./pages/OfficePage";
import { ProductionPage } from "./pages/ProductionPage";
import { PublishingCenterPage } from "./pages/PublishingCenterPage";
import { SettingsPage } from "./pages/SettingsPage";
import { StudioPage } from "./pages/StudioPage";
import { UsersPage } from "./pages/UsersPage";
import { WorkflowPage } from "./pages/WorkflowPage";
import { refreshSession } from "./services/api";
import { useAuthStore } from "./stores/authStore";

export const CURRENT_PHASE = 10;

function RequireAuth({ children }: { children: ReactNode }) {
  const status = useAuthStore((s) => s.status);
  const location = useLocation();
  if (status === "checking") {
    return <div className="flex min-h-screen items-center justify-center bg-slate-950 text-slate-400">Memeriksa sesi…</div>;
  }
  if (status === "anonymous") return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  return <>{children}</>;
}

function RequirePermission({ permission, children }: { permission: string; children: ReactNode }) {
  const allowed = useAuthStore((s) => s.can(permission));
  if (!allowed) {
    return (
      <div role="alert" className="rounded-xl border border-rose-500/30 bg-rose-500/10 p-4 text-sm text-rose-200">
        Anda tidak memiliki izin untuk membuka halaman ini.
      </div>
    );
  }
  return <>{children}</>;
}

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route
        element={
          <RequireAuth>
            <AppLayout currentPhase={CURRENT_PHASE} />
          </RequireAuth>
        }
      >
        <Route
          index
          element={
            <RequirePermission permission="dashboard:read">
              <DashboardRoute />
            </RequirePermission>
          }
        />
        <Route
          path="users"
          element={
            <RequirePermission permission="users:read">
              <UsersPage />
            </RequirePermission>
          }
        />
        <Route
          path="brain"
          element={
            <RequirePermission permission="brain:read">
              <BrainPage />
            </RequirePermission>
          }
        />
        <Route
          path="missions"
          element={
            <RequirePermission permission="missions:read">
              <MissionsPage />
            </RequirePermission>
          }
        />
        <Route
          path="employees"
          element={
            <RequirePermission permission="missions:read">
              <EmployeesPage />
            </RequirePermission>
          }
        />
        <Route
          path="office"
          element={
            <RequirePermission permission="missions:read">
              <OfficePage />
            </RequirePermission>
          }
        />
        <Route
          path="settings"
          element={
            <RequirePermission permission="settings:read">
              <SettingsPage />
            </RequirePermission>
          }
        />
        <Route
          path="audit"
          element={
            <RequirePermission permission="audit:read">
              <AuditLogPage />
            </RequirePermission>
          }
        />
        <Route
          path="production"
          element={
            <RequirePermission permission="missions:read">
              <ProductionPage />
            </RequirePermission>
          }
        />
        <Route
          path="workflow"
          element={
            <RequirePermission permission="missions:read">
              <WorkflowPage />
            </RequirePermission>
          }
        />
        <Route
          path="library"
          element={
            <RequirePermission permission="missions:read">
              <LibraryPage />
            </RequirePermission>
          }
        />
        <Route
          path="approvals"
          element={
            <RequirePermission permission="missions:read">
              <ApprovalCenterPage />
            </RequirePermission>
          }
        />
        <Route
          path="publishing"
          element={
            <RequirePermission permission="missions:read">
              <PublishingCenterPage />
            </RequirePermission>
          }
        />
        <Route
          path="studio"
          element={
            <RequirePermission permission="missions:read">
              <StudioPage />
            </RequirePermission>
          }
        />
        <Route
          path="analytics"
          element={
            <RequirePermission permission="missions:read">
              <AnalyticsPage />
            </RequirePermission>
          }
        />
        <Route
          path="finance"
          element={
            <RequirePermission permission="missions:read">
              <FinancePage />
            </RequirePermission>
          }
        />
        <Route
          path="integrations"
          element={
            <RequirePermission permission="missions:read">
              <IntegrationsPage />
            </RequirePermission>
          }
        />
        <Route
          path="monitoring"
          element={
            <RequirePermission permission="system:read">
              <MonitoringPage />
            </RequirePermission>
          }
        />
        <Route path="account" element={<AccountPage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}

export default function App() {
  useEffect(() => {
    // Pulihkan sesi dari cookie refresh (httpOnly) saat aplikasi dibuka.
    if (useAuthStore.getState().status === "checking") void refreshSession();
  }, []);
  return (
    <BrowserRouter>
      <AppRoutes />
    </BrowserRouter>
  );
}
