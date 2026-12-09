import { create } from "zustand";
import { api } from "../services/api";
import type { Mission } from "../types/api";

const STORAGE_KEY = "aicos.selectedMission";

function readStored(): string | null {
  try {
    return localStorage.getItem(STORAGE_KEY);
  } catch {
    return null;
  }
}

/**
 * Mission Switcher: "Semua Misi" (null) atau satu misi. Hanya ID misi yang disimpan di
 * localStorage (bukan data sensitif) agar pilihan bertahan saat halaman dimuat ulang.
 */
interface MissionState {
  missions: Mission[];
  selectedId: string | null;
  loaded: boolean;
  error: string | null;
  load: () => Promise<void>;
  select: (id: string | null) => void;
  upsert: (mission: Mission) => void;
}

export const useMissionStore = create<MissionState>((set, get) => ({
  missions: [],
  selectedId: readStored(),
  loaded: false,
  error: null,
  load: async () => {
    try {
      const missions = await api.missions.list();
      const selected = get().selectedId;
      // Pilihan yang sudah tidak ada (diarsipkan) kembali ke "Semua Misi".
      const stillExists = selected === null || missions.some((m) => m.id === selected);
      set({ missions, loaded: true, error: null });
      if (!stillExists) get().select(null);
    } catch (error) {
      set({ loaded: true, error: error instanceof Error ? error.message : "Gagal memuat misi." });
    }
  },
  select: (id) => {
    try {
      if (id) localStorage.setItem(STORAGE_KEY, id);
      else localStorage.removeItem(STORAGE_KEY);
    } catch {
      /* localStorage tidak tersedia */
    }
    set({ selectedId: id });
  },
  upsert: (mission) => {
    const others = get().missions.filter((m) => m.id !== mission.id);
    const missions = mission.status === "archived" ? others : [mission, ...others];
    set({ missions: missions.sort((a, b) => b.created_at.localeCompare(a.created_at)) });
    if (mission.status === "archived" && get().selectedId === mission.id) get().select(null);
  },
}));

export const STATUS_LABELS: Record<string, string> = {
  draft: "Draft",
  planning: "Planning",
  waiting_approval: "Menunggu Approval",
  running: "Berjalan",
  paused: "Dijeda",
  completed: "Selesai",
  archived: "Diarsipkan",
};

export const STATUS_TONES: Record<string, string> = {
  draft: "border-slate-600 text-slate-300",
  planning: "border-sky-500/40 text-sky-300",
  waiting_approval: "border-amber-500/40 text-amber-300",
  running: "border-emerald-500/40 text-emerald-300",
  paused: "border-amber-500/40 text-amber-300",
  completed: "border-indigo-500/40 text-indigo-300",
  archived: "border-slate-700 text-slate-500",
};
