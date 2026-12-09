import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useAutoRefresh } from "../../hooks/useAutoRefresh";
import { api } from "../../services/api";
import type { AppNotification } from "../../types/api";
import { formatDateTime } from "../ui";

const LEVEL_DOT: Record<AppNotification["level"], string> = {
  info: "bg-sky-400",
  success: "bg-emerald-400",
  warning: "bg-amber-400",
  error: "bg-rose-400",
};

/** Lonceng notifikasi (polling). Notifikasi browser hanya muncul bila Manager mengizinkannya sendiri. */
export function NotificationBell() {
  const navigate = useNavigate();
  const [items, setItems] = useState<AppNotification[]>([]);
  const [unread, setUnread] = useState(0);
  const [open, setOpen] = useState(false);
  const seen = useRef<Set<string> | null>(null);
  const box = useRef<HTMLDivElement>(null);

  const load = useCallback(async () => {
    try {
      const data = await api.notifications.list();
      setItems(data.items);
      setUnread(data.unread);
      const known = seen.current;
      if (known && typeof Notification !== "undefined" && Notification.permission === "granted") {
        for (const n of data.items) {
          if (!n.read && !known.has(n.id)) new Notification(n.title, { body: n.message });
        }
      }
      seen.current = new Set(data.items.map((n) => n.id));
    } catch {
      /* lonceng bersifat opsional; kegagalan polling tidak mengganggu halaman */
    }
  }, []);
  useAutoRefresh(load, 20_000);

  useEffect(() => {
    if (!open) return;
    const onClick = (e: MouseEvent) => box.current && !box.current.contains(e.target as Node) && setOpen(false);
    document.addEventListener("mousedown", onClick);
    return () => document.removeEventListener("mousedown", onClick);
  }, [open]);

  async function markAll() {
    await api.notifications.markRead([]);
    await load();
  }

  async function openItem(n: AppNotification) {
    if (!n.read) await api.notifications.markRead([n.id]).catch(() => undefined);
    setOpen(false);
    void load();
    if (n.link.startsWith("/")) navigate(n.link);
  }

  const canAskBrowser = typeof Notification !== "undefined" && Notification.permission === "default";

  return (
    <div className="relative" ref={box}>
      <button
        type="button"
        onClick={() => {
          if (!open) void load();
          setOpen(!open);
        }}
        className="relative rounded-full border border-slate-700 px-2.5 py-1 text-slate-200 hover:bg-slate-800"
        aria-label={`Notifikasi (${unread} belum dibaca)`}
        data-testid="notification-bell"
      >
        🔔
        {unread > 0 && (
          <span className="absolute -right-1 -top-1 min-w-[18px] rounded-full bg-rose-500 px-1 text-center text-[10px] font-semibold text-white" data-testid="notification-count">
            {unread > 99 ? "99+" : unread}
          </span>
        )}
      </button>
      {open && (
        <div className="absolute right-0 z-50 mt-2 w-80 rounded-xl border border-slate-800 bg-slate-950 p-2 shadow-2xl" data-testid="notification-panel">
          <div className="mb-1 flex items-center justify-between px-1 text-xs text-slate-400">
            <span>Notifikasi</span>
            <button className="text-indigo-300 hover:underline disabled:opacity-40" onClick={() => void markAll()} disabled={unread === 0}>
              Tandai semua dibaca
            </button>
          </div>
          <ul className="max-h-96 space-y-1 overflow-y-auto">
            {items.length === 0 && <li className="px-1 py-2 text-xs text-slate-500">Belum ada notifikasi.</li>}
            {items.map((n) => (
              <li key={n.id}>
                <button
                  onClick={() => void openItem(n)}
                  className={`w-full rounded-lg px-2 py-1.5 text-left text-xs hover:bg-slate-900 ${n.read ? "text-slate-500" : "text-slate-200"}`}
                >
                  <div className="flex items-center gap-1.5">
                    <span className={`h-1.5 w-1.5 shrink-0 rounded-full ${LEVEL_DOT[n.level]}`} />
                    <span className="flex-1 truncate font-medium">{n.title}</span>
                  </div>
                  <div className="mt-0.5 line-clamp-2 text-slate-400">{n.message}</div>
                  <div className="mt-0.5 text-[10px] text-slate-600">{formatDateTime(n.created_at)}</div>
                </button>
              </li>
            ))}
          </ul>
          {canAskBrowser && (
            <button className="mt-1 w-full rounded px-2 py-1 text-left text-[11px] text-slate-400 hover:bg-slate-900" onClick={() => void Notification.requestPermission()}>
              Aktifkan notifikasi browser…
            </button>
          )}
        </div>
      )}
    </div>
  );
}
