import { create } from "zustand";
import { api } from "../services/api";
import type { KillSwitch } from "../types/api";

interface KillSwitchState {
  state: KillSwitch | null;
  error: string | null;
  refresh: () => Promise<void>;
  set: (state: KillSwitch) => void;
}

export const useKillSwitchStore = create<KillSwitchState>((set) => ({
  state: null,
  error: null,
  refresh: async () => {
    try {
      set({ state: await api.killSwitch.get(), error: null });
    } catch (error) {
      // Status tidak diketahui: jangan tampilkan "OFF" palsu.
      set({ state: null, error: error instanceof Error ? error.message : "Gagal memuat Kill Switch." });
    }
  },
  set: (state) => set({ state, error: null }),
}));
