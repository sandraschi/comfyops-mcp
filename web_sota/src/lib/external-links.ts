import { useEffect } from "react";

/**
 * In the desktop app a link with target="_blank" would do nothing: the WebView
 * opens no new windows. Send such links to the default browser instead.
 * In a normal browser this hook does nothing.
 */
export function useExternalLinks() {
  useEffect(() => {
    if (!("__TAURI_INTERNALS__" in window)) return;
    const handler = (e: MouseEvent) => {
      const link = (e.target as HTMLElement | null)?.closest?.('a[target="_blank"]') as HTMLAnchorElement | null;
      if (!link || !/^https?:/.test(link.href)) return;
      e.preventDefault();
      import("@tauri-apps/api/core")
        .then(({ invoke }) => invoke("plugin:shell|open", { path: link.href }))
        .catch((err) => console.error("could not open link", link.href, err));
    };
    document.addEventListener("click", handler);
    return () => document.removeEventListener("click", handler);
  }, []);
}
