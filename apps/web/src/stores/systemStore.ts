import { create } from "zustand";
import { api } from "../services/api";
import type { DashboardSummary, HealthReport } from "../types/api";

interface SystemState {
  health: HealthReport | null;
  summary: DashboardSummary | null;
  loading: boolean;
  error: string | null;
  lastUpdated: Date | null;
  refresh: (options: { includeHealth: boolean; missionId?: string | null }) => Promise<void>;
}

export const useSystemStore = create<SystemState>((set) => ({
  health: null,
  summary: null,
  loading: false,
  error: null,
  lastUpdated: null,
  refresh: async ({ includeHealth, missionId }) => {
    set({ loading: true });
    try {
      const [health, summary] = await Promise.all([
        includeHealth ? api.health() : Promise.resolve(null),
        api.dashboardSummary(missionId),
      ]);
      set({ health, summary, error: null, loading: false, lastUpdated: new Date() });
    } catch (error) {
      // Jangan tampilkan data lama seolah-olah masih valid.
      set({
        health: null,
        summary: null,
        error: error instanceof Error ? error.message : "Kesalahan tidak diketahui.",
        loading: false,
        lastUpdated: new Date(),
      });
    }
  },
}));
