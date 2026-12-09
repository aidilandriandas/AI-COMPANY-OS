import { useEffect, useRef, useState } from "react";
import { useAuthStore } from "../stores/authStore";
import type { OfficeEvent } from "../types/api";
import { refreshSession, websocketUrl } from "./api";

export type RealtimeStatus = "connecting" | "online" | "offline";

interface Options {
  path: string | null;
  onEvent: (event: OfficeEvent) => void;
  /** Dipanggil setiap kali koneksi (ulang) berhasil — untuk memuat ulang snapshot yang mungkin terlewat. */
  onReconnect?: () => void;
}

const PING_MS = 25_000;
const MAX_BACKOFF_MS = 30_000;

/**
 * Koneksi WebSocket AI Office yang terautentikasi.
 *
 * - Access token dikirim sebagai pesan pertama (tidak pernah di URL).
 * - Token kedaluwarsa / ditolak (4401) → sesi diperbarui lewat refresh cookie lalu sambung ulang.
 * - Terputus → status "offline" + reconnect otomatis dengan backoff. Tidak ada status palsu.
 * - Tab tersembunyi → koneksi ditutup (hemat resource) dan dibuka lagi saat tab terlihat.
 */
export function useRealtime({ path, onEvent, onReconnect }: Options): { status: RealtimeStatus; attempts: number } {
  const [status, setStatus] = useState<RealtimeStatus>(path ? "connecting" : "offline");
  const [attempts, setAttempts] = useState(0);
  const handlers = useRef({ onEvent, onReconnect });
  handlers.current = { onEvent, onReconnect };

  useEffect(() => {
    if (!path) {
      setStatus("offline");
      return;
    }
    let socket: WebSocket | null = null;
    let stopped = false;
    let retry = 0;
    let retryTimer: ReturnType<typeof setTimeout> | undefined;
    let pingTimer: ReturnType<typeof setInterval> | undefined;
    let reauthTimer: ReturnType<typeof setTimeout> | undefined;

    const clearTimers = () => {
      clearTimeout(retryTimer);
      clearInterval(pingTimer);
      clearTimeout(reauthTimer);
    };

    const scheduleReconnect = () => {
      if (stopped || document.hidden) return;
      const delay = Math.min(MAX_BACKOFF_MS, 1000 * 2 ** Math.min(retry, 5));
      retry += 1;
      setAttempts(retry);
      retryTimer = setTimeout(connect, delay);
    };

    const scheduleReauth = (expiresAt: string) => {
      const ms = new Date(expiresAt).getTime() - Date.now() - 60_000;
      clearTimeout(reauthTimer);
      reauthTimer = setTimeout(async () => {
        if (await refreshSession()) {
          const token = useAuthStore.getState().accessToken;
          if (token && socket?.readyState === WebSocket.OPEN) socket.send(JSON.stringify({ type: "auth", token }));
        }
      }, Math.max(5_000, ms));
    };

    function connect() {
      clearTimers();
      const token = useAuthStore.getState().accessToken;
      if (!token) {
        setStatus("offline");
        return;
      }
      setStatus("connecting");
      let ws: WebSocket;
      try {
        ws = new WebSocket(websocketUrl(path!));
      } catch {
        setStatus("offline");
        scheduleReconnect();
        return;
      }
      socket = ws;
      ws.onopen = () => ws.send(JSON.stringify({ type: "auth", token }));
      ws.onmessage = (message) => {
        let data: { type?: string; event?: OfficeEvent; expires_at?: string };
        try {
          data = JSON.parse(String(message.data));
        } catch {
          return;
        }
        if (data.type === "ready") {
          retry = 0;
          setAttempts(0);
          setStatus("online");
          if (data.expires_at) scheduleReauth(data.expires_at);
          pingTimer = setInterval(() => ws.readyState === WebSocket.OPEN && ws.send(JSON.stringify({ type: "ping" })), PING_MS);
          handlers.current.onReconnect?.();
        } else if (data.type === "reauthenticated" && data.expires_at) {
          scheduleReauth(data.expires_at);
        } else if (data.type === "event" && data.event) {
          handlers.current.onEvent(data.event);
        }
      };
      ws.onclose = (close) => {
        clearTimers();
        if (socket === ws) socket = null;
        if (stopped) return;
        setStatus("offline");
        if (close.code === 4403) return; // tidak punya izin: jangan mencoba terus
        if (close.code === 4401) {
          void refreshSession().then((ok) => (ok ? scheduleReconnect() : setStatus("offline")));
          return;
        }
        scheduleReconnect();
      };
    }

    const onVisibility = () => {
      if (document.hidden) {
        clearTimers();
        socket?.close(1000, "hidden");
        socket = null;
        setStatus("offline");
      } else if (!socket) {
        retry = 0;
        connect();
      }
    };

    connect();
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      stopped = true;
      clearTimers();
      document.removeEventListener("visibilitychange", onVisibility);
      socket?.close(1000, "unmount");
    };
  }, [path]);

  return { status, attempts };
}
