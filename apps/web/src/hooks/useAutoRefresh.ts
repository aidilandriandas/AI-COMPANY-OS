import { useEffect } from "react";

/** Memanggil `callback` segera, lalu setiap `intervalMs`. Berhenti saat tab tidak terlihat. */
export function useAutoRefresh(callback: () => void, intervalMs: number): void {
  useEffect(() => {
    callback();
    let timer: ReturnType<typeof setInterval> | undefined;
    const start = () => {
      if (timer === undefined) timer = setInterval(callback, intervalMs);
    };
    const stop = () => {
      if (timer !== undefined) clearInterval(timer);
      timer = undefined;
    };
    const onVisibility = () => {
      if (document.hidden) stop();
      else {
        callback();
        start();
      }
    };
    start();
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      stop();
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [callback, intervalMs]);
}
