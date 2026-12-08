import type { Core, NodeSingular } from "cytoscape";
import { useCallback, useEffect, useImperativeHandle, useMemo, useRef, useState, type KeyboardEvent, type Ref } from "react";
import type { GraphLevel } from "../../api/types";
import { toCyElements, type GraphFilters } from "../../graph/elements";
import { chooseLayout, withPositions } from "../../graph/layout";
import { stepIndex } from "../../graph/minimap";
import { orderedNeighbours } from "../../graph/neighbours";
import { formatNumber } from "../../lib/languages";
import { useApp } from "../../state/AppContext";
import { useAsync } from "../../state/hooks";
import { ErrorNote, Spinner } from "../Badges";
import { IconFit, IconMinus, IconPlus } from "../Icons";
import { GraphCanvas } from "./GraphCanvas";
import { Minimap } from "./Minimap";

export interface MapSettings {
  level: GraphLevel;
  filters: GraphFilters;
}

export interface MapController {
  fit(): void;
  zoom(factor: number): void;
}

export interface MapStats {
  nodes: number;
  edges: number;
  large: boolean;
  truncated: boolean;
  totalNodes: number;
}

interface Props {
  settings: MapSettings;
  onSettings(s: MapSettings): void;
  impactIds: string[];
  focus: { id: string; seq: number } | null;
  onStats(s: MapStats | null): void;
  controller?: Ref<MapController>;
}

export function CodeMap({ settings, onSettings, impactIds, focus, onStats, controller }: Props) {
  const { api, projectId, dataVersion, selectedId, select } = useApp();
  const { level, filters } = settings;
  const graph = useAsync(
    () => (projectId === null ? null : api.getGraph(projectId, { level, include_external: filters.showExternal, include_directories: true })),
    [api, projectId, dataVersion, level, filters.showExternal],
  );

  const filterKey = JSON.stringify(filters);
  const elements = useMemo(
    () => (graph.data ? withPositions(toCyElements(graph.data, filters)) : null),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [graph.data, filterKey],
  );
  const leafCount = elements?.leafCount ?? 0;
  const plan = useMemo(() => chooseLayout(leafCount), [leafCount]);

  const [cy, setCy] = useState<Core | null>(null);
  const cyRef = useRef<Core | null>(null);
  const onReady = useCallback((c: Core | null) => {
    cyRef.current = c;
    setCy(c);
  }, []);
  const onTap = useCallback((id: string | null) => select(id), [select]);

  useEffect(() => {
    if (!elements || !graph.data) {
      onStats(null);
      return;
    }
    onStats({ nodes: elements.leafCount, edges: elements.edges.length, large: plan.large, truncated: graph.data.truncated, totalNodes: graph.data.total_nodes });
  }, [elements, plan, graph.data, onStats]);

  useImperativeHandle(controller, () => ({
    fit: () => cyRef.current?.fit(undefined, 30),
    zoom: (factor: number) => {
      const c = cyRef.current;
      if (!c) return;
      c.zoom({ level: c.zoom() * factor, renderedPosition: { x: c.width() / 2, y: c.height() / 2 } });
    },
  }), []);

  // Neighbour stepping (Tab / Shift+Tab / arrows) around the selected node.
  const neighbours = useMemo(() => (elements && selectedId ? orderedNeighbours(elements, selectedId) : []), [elements, selectedId]);
  const [cursor, setCursor] = useState(-1);
  useEffect(() => setCursor(-1), [selectedId, elements]);

  // Selection + neighbourhood highlight
  useEffect(() => {
    if (!cy) return;
    cy.batch(() => {
      cy.elements().removeClass("faded selected hl-in hl-out");
      if (!selectedId) return;
      const n = cy.getElementById(selectedId);
      if (n.empty()) return;
      const hood = n.closedNeighborhood();
      const keep = hood.union(hood.nodes().ancestors()).union(n.descendants());
      cy.elements().difference(keep).addClass("faded");
      n.addClass("selected");
      n.outgoers("edge").addClass("hl-out");
      n.incomers("edge").addClass("hl-in");
    });
    if (selectedId) {
      const n = cy.getElementById(selectedId);
      if (n.nonempty()) {
        const bb = n.boundingBox({});
        const ext = cy.extent();
        const visible = bb.x1 >= ext.x1 && bb.x2 <= ext.x2 && bb.y1 >= ext.y1 && bb.y2 <= ext.y2;
        if (!visible) cy.center(n);
      }
    }
  }, [cy, selectedId]);

  // Keyboard cursor
  useEffect(() => {
    if (!cy) return;
    cy.nodes(".cursor").removeClass("cursor");
    const nb = neighbours[cursor];
    if (!nb) return;
    const n = cy.getElementById(nb.id) as NodeSingular;
    if (n.nonempty()) {
      n.addClass("cursor");
      const ext = cy.extent();
      const p = n.position();
      if (p.x < ext.x1 || p.x > ext.x2 || p.y < ext.y1 || p.y > ext.y2) cy.center(n);
    }
  }, [cy, cursor, neighbours]);

  // Change-impact outline
  useEffect(() => {
    if (!cy) return;
    cy.batch(() => {
      cy.nodes(".impact").removeClass("impact");
      for (const id of impactIds) cy.getElementById(id).addClass("impact");
    });
  }, [cy, impactIds]);

  // "Show in map" requests
  const handledFocus = useRef(0);
  useEffect(() => {
    if (!cy || !focus || focus.seq === handledFocus.current) return;
    const n = cy.getElementById(focus.id);
    if (n.empty()) return;
    handledFocus.current = focus.seq;
    cy.zoom(Math.max(cy.zoom(), 1));
    cy.center(n);
  }, [cy, focus]);

  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.target !== e.currentTarget) return;
    const c = cyRef.current;
    if (selectedId && neighbours.length) {
      let delta = 0;
      if (e.key === "Tab") delta = e.shiftKey ? -1 : 1;
      else if (e.key === "ArrowRight" || e.key === "ArrowDown") delta = 1;
      else if (e.key === "ArrowLeft" || e.key === "ArrowUp") delta = -1;
      if (delta) {
        e.preventDefault();
        setCursor((cur) => stepIndex(neighbours.length, cur, delta));
        return;
      }
      if (e.key === "Enter" && cursor >= 0) {
        e.preventDefault();
        select(neighbours[cursor].id);
        return;
      }
    }
    if (!selectedId && c && e.key.startsWith("Arrow")) {
      e.preventDefault();
      const d = 60;
      const map: Record<string, [number, number]> = { ArrowLeft: [d, 0], ArrowRight: [-d, 0], ArrowUp: [0, d], ArrowDown: [0, -d] };
      const [x, y] = map[e.key] ?? [0, 0];
      c.panBy({ x, y });
    }
  };

  const setLevel = (l: GraphLevel) => onSettings({ ...settings, level: l });

  return (
    <div className="relative flex h-full min-h-0 flex-col">
      <div className="flex h-9 shrink-0 items-center gap-2 border-b border-line bg-bg-1 px-2">
        <div role="radiogroup" aria-label="Graph level" className="flex overflow-hidden rounded border border-line-strong">
          {(["file", "symbol"] as const).map((l) => (
            <button
              key={l}
              type="button"
              role="radio"
              aria-checked={level === l}
              className={`h-6 px-2.5 text-[12px] ${level === l ? "bg-accent-soft text-fg" : "text-fg-muted hover:text-fg"}`}
              onClick={() => setLevel(l)}
            >
              {l === "file" ? "Files" : "Symbols"}
            </button>
          ))}
        </div>
        <label className="flex items-center gap-1.5 text-[12px] text-fg-muted">
          <input
            type="checkbox"
            className="accent-[var(--color-accent)]"
            checked={filters.showExternal}
            onChange={(e) => onSettings({ ...settings, filters: { ...filters, showExternal: e.target.checked } })}
          />
          External modules
        </label>
        <span className="ml-auto text-[11.5px] text-fg-faint">
          {elements && `${formatNumber(elements.leafCount)} nodes · ${formatNumber(elements.edges.length)} edges`}
          {plan.large && elements && " · fast layout"}
        </span>
        <div className="flex items-center">
          <button type="button" className="icon-btn" onClick={() => cyRef.current?.fit(undefined, 30)} title="Fit to view (f)" aria-label="Fit graph to view">
            <IconFit />
          </button>
          <button type="button" className="icon-btn" onClick={() => cyRef.current && cyRef.current.zoom({ level: cyRef.current.zoom() * 1.25, renderedPosition: { x: cyRef.current.width() / 2, y: cyRef.current.height() / 2 } })} title="Zoom in (+)" aria-label="Zoom in">
            <IconPlus />
          </button>
          <button type="button" className="icon-btn" onClick={() => cyRef.current && cyRef.current.zoom({ level: cyRef.current.zoom() / 1.25, renderedPosition: { x: cyRef.current.width() / 2, y: cyRef.current.height() / 2 } })} title="Zoom out (-)" aria-label="Zoom out">
            <IconMinus />
          </button>
        </div>
      </div>
      <div
        className="relative min-h-0 flex-1 bg-bg-2 focus-visible:outline-offset-[-2px]"
        tabIndex={0}
        role="application"
        aria-label="Code map. With a node selected, Tab, Shift+Tab or arrow keys step through its neighbours and Enter opens one. f fits, plus and minus zoom, Escape clears the selection."
        aria-describedby="map-cursor-status"
        onKeyDown={onKeyDown}
      >
        {graph.error && <ErrorNote message={graph.error} />}
        {!elements && !graph.error && <div className="p-4"><Spinner label="Loading graph" /></div>}
        {elements && elements.nodes.length === 0 && <p className="p-4 text-[12px] text-fg-muted">No nodes match the current filters.</p>}
        {elements && elements.nodes.length > 0 && <GraphCanvas elements={elements} plan={plan} onReady={onReady} onTap={onTap} />}
        {graph.data?.truncated && (
          <div className="absolute top-2 left-2 rounded border border-warn/40 bg-bg-0/90 px-2 py-1 text-[11.5px] text-warn" role="note">
            ⚠ Showing {formatNumber(graph.data.nodes.length)} of {formatNumber(graph.data.total_nodes)} nodes (limit). Filter by language to see more.
          </div>
        )}
        <div id="map-cursor-status" className="pointer-events-none absolute top-2 right-3 max-w-[50%] truncate rounded bg-bg-0/85 px-2 py-0.5 text-[11.5px] text-fg-muted" aria-live="polite">
          {cursor >= 0 && neighbours[cursor]
            ? `${neighbours[cursor].direction === "out" ? "→ depends on" : "← used by"} ${neighbours[cursor].label} (${cursor + 1}/${neighbours.length}) · Enter to open`
            : selectedId && neighbours.length
              ? `${neighbours.length} neighbours · Tab to step`
              : ""}
        </div>
        <Legend />
        <Minimap cy={cy} revision={selectedId} />
      </div>
    </div>
  );
}

function Legend() {
  return (
    <div className="pointer-events-none absolute bottom-3 left-3 flex flex-col gap-0.5 rounded-md border border-line bg-bg-0/85 px-2 py-1.5 text-[10.5px] text-fg-muted">
      <span className="flex items-center gap-1.5">
        <svg width="22" height="6" aria-hidden="true"><line x1="0" y1="3" x2="22" y2="3" stroke="#8c90a4" strokeWidth="2" /></svg> parsed
      </span>
      <span className="flex items-center gap-1.5">
        <svg width="22" height="6" aria-hidden="true"><line x1="0" y1="3" x2="22" y2="3" stroke="#8c90a4" strokeWidth="2" strokeDasharray="4 3" /></svg> heuristic
      </span>
      <span className="flex items-center gap-1.5"><span className="w-[22px] text-center text-ok">★</span> entry point</span>
      <span className="flex items-center gap-1.5"><span className="w-[22px] text-center text-warn">◎</span> in cycle</span>
      <span className="flex items-center gap-1.5"><span className="w-[22px] text-center">◌</span> unused (review)</span>
      <span className="flex items-center gap-1.5"><span className="w-[22px] text-center text-nav">→</span><span className="text-accent">←</span> out / in</span>
    </div>
  );
}
