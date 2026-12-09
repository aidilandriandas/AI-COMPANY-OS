import { useCallback } from "react";
import { useAutoRefresh } from "../hooks/useAutoRefresh";
import { useAuthStore } from "../stores/authStore";
import { useMissionStore } from "../stores/missionStore";
import { useSystemStore } from "../stores/systemStore";
import { DashboardPage } from "./DashboardPage";

const REFRESH_INTERVAL_MS = 15_000;

export function DashboardRoute() {
  const { health, summary, loading, error, lastUpdated, refresh } = useSystemStore();
  const canSeeSystem = useAuthStore((s) => s.can("system:read"));
  const canReadMissions = useAuthStore((s) => s.can("missions:read"));
  const missionId = useMissionStore((s) => s.selectedId);
  const doRefresh = useCallback(
    () => void refresh({ includeHealth: canSeeSystem, missionId }),
    [refresh, canSeeSystem, missionId],
  );
  useAutoRefresh(doRefresh, REFRESH_INTERVAL_MS);
  return (
    <DashboardPage
      health={health}
      summary={summary}
      loading={loading}
      error={error}
      lastUpdated={lastUpdated}
      onRefresh={doRefresh}
      canSeeSystem={canSeeSystem}
      canReadMissions={canReadMissions}
    />
  );
}
