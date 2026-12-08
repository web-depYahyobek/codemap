import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState, type KeyboardEvent as ReactKeyboardEvent } from "react";
import type { CodemapApi } from "./api/client";
import { resolveApi } from "./api/resolve";
import type { ProjectSummary } from "./api/types";
import { ActivityBar, VIEWS, type View } from "./components/ActivityBar";
import { ErrorNote, Spinner } from "./components/Badges";
import { DependenciesPanel } from "./components/DependenciesPanel";
import { ExplorerPanel } from "./components/ExplorerPanel";
import { Inspector } from "./components/Inspector";
import type { MapController, MapSettings, MapStats } from "./components/map/CodeMap";
const CodeMap = lazy(() => import("./components/map/CodeMap").then((m) => ({ default: m.CodeMap })));
import { MapPanel } from "./components/map/MapPanel";
import { OverviewPage } from "./components/OverviewPage";
import { SearchPanel, type SearchHandle } from "./components/SearchPanel";
import { StatusBar } from "./components/StatusBar";
import { TopBar, type ScanUi } from "./components/TopBar";
import { DEFAULT_FILTERS } from "./graph/elements";
import { AppContext, type AppActions } from "./state/AppContext";
import { isTypingTarget } from "./state/hooks";

type MainTab = "overview" | "map";

export interface AppProps {
  /** Resolves the data source; defaults to health-check detection (`/api/health`, `?mock=1`). */
  resolve?: () => Promise<CodemapApi>;
  /** Scan polling interval (ms). */
  pollMs?: number;
}

const defaultResolve = () =>
  resolveApi({ search: typeof window !== "undefined" ? window.location.search : "", mockLatency: 40 });

export default function App({ resolve = defaultResolve, pollMs = 500 }: AppProps) {
  const [api, setApi] = useState<CodemapApi | null>(null);
  const [bootError, setBootError] = useState<string | null>(null);
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [projectId, setProjectId] = useState<number | null>(null);
  const [dataVersion, setDataVersion] = useState(0);
  const [view, setView] = useState<View>("overview");
  const [sideOpen, setSideOpen] = useState(false);
  const [mainTab, setMainTab] = useState<MainTab>("overview");
  const [mapVisited, setMapVisited] = useState(false);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [impact, setImpactState] = useState<{ root: string | null; ids: string[] }>({ root: null, ids: [] });
  const [focus, setFocus] = useState<{ id: string; seq: number } | null>(null);
  const [mapSettings, setMapSettings] = useState<MapSettings>({ level: "file", filters: DEFAULT_FILTERS });
  const [mapStats, setMapStats] = useState<MapStats | null>(null);
  const [scan, setScan] = useState<ScanUi>({ running: false, status: null, error: null });
  const scanIdRef = useRef<number | null>(null);
  const searchInputRef = useRef<HTMLInputElement>(null);
  const searchHandle = useRef<SearchHandle>(null);
  const mapController = useRef<MapController>(null);

  // Boot: pick the data source, then load projects.
  useEffect(() => {
    let alive = true;
    resolve().then(
      (a) => alive && setApi(a),
      (e: unknown) => alive && setBootError(String(e)),
    );
    return () => {
      alive = false;
    };
  }, [resolve]);

  const loadProjects = useCallback(
    async (prefer?: number) => {
      if (!api) return;
      try {
        const r = await api.listProjects();
        setProjects(r.projects);
        setProjectId((cur) => {
          if (prefer !== undefined && r.projects.some((p) => p.id === prefer)) return prefer;
          if (cur !== null && r.projects.some((p) => p.id === cur)) return cur;
          return r.projects[0]?.id ?? null;
        });
      } catch (e) {
        setBootError(e instanceof Error ? e.message : String(e));
      }
    },
    [api],
  );
  useEffect(() => {
    void loadProjects();
  }, [loadProjects]);

  // Scan polling
  useEffect(() => {
    if (!api || !scan.running || scanIdRef.current === null) return;
    let alive = true;
    let timer: ReturnType<typeof setTimeout>;
    const tick = async () => {
      try {
        const s = await api.getScan(scanIdRef.current!);
        if (!alive) return;
        if (s.status === "running") {
          setScan({ running: true, status: s, error: null });
          timer = setTimeout(tick, pollMs);
        } else if (s.status === "completed") {
          setScan({ running: false, status: s, error: null });
          await loadProjects(s.project_id);
          setSelectedId(null);
          setImpactState({ root: null, ids: [] });
          setDataVersion((v) => v + 1);
        } else {
          setScan({ running: false, status: s, error: s.error ?? "Scan failed" });
        }
      } catch (e) {
        if (alive) setScan({ running: false, status: null, error: e instanceof Error ? e.message : String(e) });
      }
    };
    timer = setTimeout(tick, pollMs);
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, [api, scan.running, pollMs, loadProjects]);

  const startScan = useCallback(
    async (path: string, full: boolean) => {
      if (!api) return;
      try {
        const r = await api.startScan({ path, full });
        scanIdRef.current = r.scan_id;
        setScan({ running: true, status: null, error: null });
      } catch (e) {
        setScan({ running: false, status: null, error: e instanceof Error ? e.message : String(e) });
      }
    },
    [api],
  );

  const openMap = useCallback(() => {
    setMainTab("map");
    setMapVisited(true);
  }, []);

  const changeView = useCallback(
    (v: View) => {
      if (v === "overview") {
        setView(v);
        setSideOpen(false);
        setMainTab("overview");
        return;
      }
      if (v === view && sideOpen) {
        setSideOpen(false); // VS Code: clicking the active view collapses the side panel
        return;
      }
      setView(v);
      setSideOpen(true);
      if (v === "map") openMap();
    },
    [view, sideOpen, openMap],
  );

  const focusSearch = useCallback(() => {
    setView("search");
    setSideOpen(true);
    const el = searchInputRef.current;
    if (el) {
      el.focus();
      el.select();
    }
  }, []);

  const select = useCallback((id: string | null) => setSelectedId(id), []);
  const showInMap = useCallback(
    (id: string) => {
      if (id.startsWith("sym:")) setMapSettings((s) => (s.level === "symbol" ? s : { ...s, level: "symbol" }));
      if (id.startsWith("mod:")) setMapSettings((s) => (s.filters.showExternal ? s : { ...s, filters: { ...s.filters, showExternal: true } }));
      openMap();
      setSelectedId(id);
      setFocus((f) => ({ id, seq: (f?.seq ?? 0) + 1 }));
    },
    [openMap],
  );
  const setImpact = useCallback((root: string | null, ids: string[]) => setImpactState({ root, ids }), []);

  const changeProject = (id: number) => {
    setProjectId(id);
    setSelectedId(null);
    setImpactState({ root: null, ids: [] });
  };

  // Global keyboard shortcuts
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const typing = isTypingTarget(e.target);
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        focusSearch();
        return;
      }
      if (e.key === "Escape") {
        if (typing && e.target instanceof HTMLElement) e.target.blur();
        if (selectedId) setSelectedId(null);
        else if (impact.ids.length) setImpactState({ root: null, ids: [] });
        return;
      }
      if (typing || e.ctrlKey || e.metaKey || e.altKey || e.defaultPrevented) return;
      if (e.key === "/") {
        e.preventDefault();
        focusSearch();
      } else if (/^[1-5]$/.test(e.key)) {
        changeView(VIEWS[Number(e.key) - 1].id);
      } else if (mainTab === "map") {
        if (e.key === "f") mapController.current?.fit();
        else if (e.key === "+" || e.key === "=") mapController.current?.zoom(1.25);
        else if (e.key === "-" || e.key === "_") mapController.current?.zoom(0.8);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [focusSearch, changeView, selectedId, impact.ids.length, mainTab]);

  const onSearchKey = (e: ReactKeyboardEvent<HTMLInputElement>) => {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setView("search");
      setSideOpen(true);
      searchHandle.current?.focusResults();
    } else if (e.key === "Enter") {
      e.preventDefault();
      searchHandle.current?.openActive();
    }
  };

  const ctx = useMemo<AppActions | null>(
    () => (api ? { api, projectId, dataVersion, selectedId, select, showInMap, setImpact } : null),
    [api, projectId, dataVersion, selectedId, select, showInMap, setImpact],
  );
  const project = projects.find((p) => p.id === projectId) ?? null;
  const languages = project?.languages ?? [];

  if (!ctx) {
    return (
      <div className="flex h-full items-center justify-center bg-bg-2">
        {bootError ? <ErrorNote message={bootError} /> : <Spinner label="Starting CODEMAP" />}
      </div>
    );
  }

  return (
    <AppContext.Provider value={ctx}>
      <div className="flex h-full flex-col bg-bg-2 text-fg">
        <TopBar
          projects={projects}
          projectId={projectId}
          onProject={changeProject}
          onScan={startScan}
          scan={scan}
          query={query}
          onQuery={(q) => {
            setQuery(q);
            if (view !== "search" || !sideOpen) {
              setView("search");
              setSideOpen(true);
            }
          }}
          onSearchKey={onSearchKey}
          onSearchFocus={() => {
            if (query) {
              setView("search");
              setSideOpen(true);
            }
          }}
          searchRef={searchInputRef}
        />
        <div className="flex min-h-0 flex-1">
          <ActivityBar view={view} sideOpen={sideOpen} onView={changeView} />
          {sideOpen && view !== "overview" && (
            <div className="flex w-[300px] shrink-0 flex-col border-r border-line bg-bg-1">
              {view === "explorer" && <ExplorerPanel />}
              {view === "search" && <SearchPanel query={query} languages={languages} handle={searchHandle} />}
              {view === "deps" && <DependenciesPanel />}
              {view === "map" && <MapPanel settings={mapSettings} onSettings={setMapSettings} languages={languages} stats={mapStats} />}
            </div>
          )}
          <main className="flex min-w-0 flex-1 flex-col" aria-label="Main area">
            <div role="tablist" aria-label="Main views" className="flex h-8 shrink-0 items-end gap-px border-b border-line bg-bg-0 px-1">
              {(
                [
                  ["overview", "Overview"],
                  ["map", "Code Map"],
                ] as const
              ).map(([id, label]) => (
                <button
                  key={id}
                  type="button"
                  role="tab"
                  aria-selected={mainTab === id}
                  className={`h-7 rounded-t px-3 text-[12px] ${mainTab === id ? "border-x border-t border-line bg-bg-2 text-fg" : "text-fg-muted hover:text-fg"}`}
                  onClick={() => (id === "map" ? openMap() : setMainTab("overview"))}
                >
                  {label}
                </button>
              ))}
            </div>
            <div className="relative min-h-0 flex-1">
              <div className={`absolute inset-0 ${mainTab === "overview" ? "" : "invisible"}`} role="tabpanel" aria-label="Overview">
                <OverviewPage />
              </div>
              {mapVisited && (
                <div className={`absolute inset-0 ${mainTab === "map" ? "" : "invisible"}`} role="tabpanel" aria-label="Code Map">
                  <Suspense fallback={<div className="p-4"><Spinner label="Loading map" /></div>}>
                    <CodeMap settings={mapSettings} onSettings={setMapSettings} impactIds={impact.ids} focus={focus} onStats={setMapStats} controller={mapController} />
                  </Suspense>
                </div>
              )}
            </div>
          </main>
          {selectedId && (
            <div className="w-[400px] shrink-0 border-l border-line">
              <Inspector nodeId={selectedId} onClose={() => setSelectedId(null)} />
            </div>
          )}
        </div>
        <StatusBar source={api?.source ?? null} scan={scan} project={project} mapStats={mainTab === "map" ? mapStats : null} selectedId={selectedId} />
      </div>
    </AppContext.Provider>
  );
}
