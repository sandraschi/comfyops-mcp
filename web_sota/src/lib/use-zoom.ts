import { useCallback, useEffect, useRef } from "react";

const ZOOM_LEVELS = [0.8, 1.0, 1.25, 1.5, 2.0, 3.0];
const STORAGE_KEY = "tauri-zoom";

function savedIndex(): number {
  try {
    const saved = localStorage.getItem(STORAGE_KEY);
    const index = saved ? ZOOM_LEVELS.indexOf(parseFloat(saved)) : -1;
    return index >= 0 ? index : 1;
  } catch {
    return 1;
  }
}

/** Ctrl + mouse wheel steps the page zoom; the level survives restarts. */
export function useZoom() {
  const index = useRef(savedIndex());

  const applyZoom = useCallback(async (level: number) => {
    try {
      localStorage.setItem(STORAGE_KEY, String(level));
    } catch {
      /* storage blocked: zoom still applies for this session */
    }
    try {
      const { getCurrentWebview } = await import("@tauri-apps/api/webview");
      await getCurrentWebview().setZoom(level);
      return;
    } catch {
      /* not the desktop app: fall through to CSS zoom */
    }
    document.documentElement.style.setProperty("zoom", String(level));
  }, []);

  useEffect(() => {
    const handler = (e: WheelEvent) => {
      if (!e.ctrlKey) return;
      e.preventDefault();
      const next =
        e.deltaY < 0 ? Math.min(index.current + 1, ZOOM_LEVELS.length - 1) : Math.max(index.current - 1, 0);
      if (next !== index.current) {
        index.current = next;
        applyZoom(ZOOM_LEVELS[next]);
      }
    };
    window.addEventListener("wheel", handler, { passive: false });
    if (ZOOM_LEVELS[index.current] !== 1.0) applyZoom(ZOOM_LEVELS[index.current]);
    return () => window.removeEventListener("wheel", handler);
  }, [applyZoom]);
}
