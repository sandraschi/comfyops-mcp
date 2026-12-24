import { useState, useEffect, useCallback } from "react";
import Sidebar, { type Page } from "@/components/Sidebar";
import Topbar from "@/components/Topbar";
import Dashboard from "@/pages/Dashboard";
import Generate from "@/pages/Generate";
import Gallery from "@/pages/Gallery";
import Projects from "@/pages/Projects";
import Colorize from "@/pages/Colorize";
import Cast from "@/pages/Cast";
import Gpu from "@/pages/Gpu";
import Workflows from "@/pages/Workflows";
import Models from "@/pages/Models";
import Discover from "@/pages/Discover";
import Help from "@/pages/Help";
import Settings from "@/pages/Settings";
import { checkHealth } from "@/lib/api";
import { useZoom } from "@/lib/use-zoom";
import { useExternalLinks } from "@/lib/external-links";

function PageContent({ page, onNavigate }: { page: Page; onNavigate: (p: string) => void }) {
  switch (page) {
    case "dashboard":
      return <Dashboard onNavigate={onNavigate} />;
    case "generate":
      return <Generate />;
    case "gallery":
      return <Gallery onNavigate={onNavigate} />;
    case "projects":
      return <Projects onNavigate={onNavigate} />;
    case "colorize":
      return <Colorize />;
    case "cast":
      return <Cast />;
    case "gpu":
      return <Gpu />;
    case "workflows":
      return <Workflows />;
    case "discover":
      return <Discover onNavigate={onNavigate} />;
    case "models":
      return <Models />;
    case "help":
      return <Help />;
    case "settings":
      return <Settings />;
    default:
      return <Dashboard onNavigate={onNavigate} />;
  }
}

export default function App() {
  const [page, setPage] = useState<Page>("dashboard");
  const [backendOk, setBackendOk] = useState<boolean | null>(null);

  const handleNavigate = useCallback((p: string) => {
    setPage(p as Page);
  }, []);

  const refresh = useCallback(async () => {
    try {
      await checkHealth();
      setBackendOk(true);
    } catch {
      setBackendOk(false);
    }
  }, []);

  useZoom();
  useExternalLinks();

  // The desktop app starts its backend while this page loads, so ask often
  // until it answers, then settle to a slow check.
  useEffect(() => {
    refresh();
    const interval = setInterval(refresh, backendOk ? 15000 : 2000);
    return () => clearInterval(interval);
  }, [refresh, backendOk]);

  return (
    <div className="flex h-screen bg-zinc-950 text-zinc-100">
      <Sidebar activePage={page} onNavigate={handleNavigate} backendOk={backendOk} />

      <div className="flex-1 flex flex-col min-w-0">
        <Topbar title={page} backendOk={backendOk} />

        <main className="flex-1 overflow-y-auto">
          {/* Remount when the backend comes up, so a page that loaded too early loads again. */}
          <PageContent key={backendOk ? "up" : "down"} page={page} onNavigate={handleNavigate} />
        </main>
      </div>
    </div>
  );
}
