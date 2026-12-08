import type { ReactNode } from "react";
import type { Confidence, EdgeKind } from "../../api/types";
import { LARGE_GRAPH_THRESHOLD } from "../../graph/layout";
import { formatNumber } from "../../lib/languages";
import { LangBadge } from "../Badges";
import type { MapSettings, MapStats } from "./CodeMap";

const EDGE_KINDS: { kind: EdgeKind; label: string; levels: string[] }[] = [
  { kind: "imports", label: "imports", levels: ["file", "symbol"] },
  { kind: "calls", label: "calls", levels: ["symbol"] },
  { kind: "extends", label: "extends", levels: ["symbol"] },
  { kind: "contains", label: "contains", levels: ["symbol"] },
];

function Check({ checked, onChange, children }: { checked: boolean; onChange(v: boolean): void; children: ReactNode }) {
  return (
    <label className="flex h-6 cursor-pointer items-center gap-2 rounded px-1 text-[12.5px] hover:bg-bg-3">
      <input type="checkbox" className="accent-[var(--color-accent)]" checked={checked} onChange={(e) => onChange(e.target.checked)} />
      {children}
    </label>
  );
}

function toggle<T>(list: T[], v: T, on: boolean): T[] {
  return on ? (list.includes(v) ? list : [...list, v]) : list.filter((x) => x !== v);
}

export function MapPanel({ settings, onSettings, languages, stats }: { settings: MapSettings; onSettings(s: MapSettings): void; languages: string[]; stats: MapStats | null }) {
  const { filters, level } = settings;
  const setFilters = (f: Partial<MapSettings["filters"]>) => onSettings({ ...settings, filters: { ...filters, ...f } });
  const activeLangs = filters.languages ?? languages;
  return (
    <section className="flex h-full min-h-0 flex-col overflow-auto" aria-label="Code map filters">
      <div className="panel-title">Code Map</div>
      <div className="flex flex-col gap-4 px-3 pb-4">
        <fieldset>
          <legend className="mb-1 text-[11px] font-semibold tracking-wide text-fg-muted uppercase">Level</legend>
          <div className="flex gap-1">
            {(["file", "symbol"] as const).map((l) => (
              <button key={l} type="button" className="chip" aria-pressed={level === l} onClick={() => onSettings({ ...settings, level: l })}>
                {l === "file" ? "File graph" : "Symbol graph"}
              </button>
            ))}
          </div>
        </fieldset>
        <fieldset>
          <legend className="mb-1 flex w-full items-center text-[11px] font-semibold tracking-wide text-fg-muted uppercase">Languages</legend>
          {languages.length === 0 && <p className="text-[12px] text-fg-muted">No languages.</p>}
          {languages.map((l) => (
            <Check
              key={l}
              checked={activeLangs.includes(l)}
              onChange={(on) => {
                const next = toggle(activeLangs, l, on);
                setFilters({ languages: next.length === languages.length ? null : next });
              }}
            >
              <LangBadge language={l} /> {l}
            </Check>
          ))}
          {filters.languages && (
            <button type="button" className="link mt-1 text-[11.5px]" onClick={() => setFilters({ languages: null })}>
              Show all languages
            </button>
          )}
        </fieldset>
        <fieldset>
          <legend className="mb-1 text-[11px] font-semibold tracking-wide text-fg-muted uppercase">Edge kinds</legend>
          {EDGE_KINDS.filter((k) => k.levels.includes(level)).map((k) => (
            <Check key={k.kind} checked={filters.edgeKinds.includes(k.kind)} onChange={(on) => setFilters({ edgeKinds: toggle(filters.edgeKinds, k.kind, on) })}>
              {k.label}
            </Check>
          ))}
        </fieldset>
        <fieldset>
          <legend className="mb-1 text-[11px] font-semibold tracking-wide text-fg-muted uppercase">Confidence</legend>
          {(["parsed", "heuristic"] as Confidence[]).map((c) => (
            <Check key={c} checked={filters.confidence.includes(c)} onChange={(on) => setFilters({ confidence: toggle(filters.confidence, c, on) })}>
              <svg width="22" height="6" aria-hidden="true">
                <line x1="0" y1="3" x2="22" y2="3" stroke="currentColor" strokeWidth="2" strokeDasharray={c === "heuristic" ? "4 3" : undefined} />
              </svg>
              {c === "parsed" ? "parsed (solid)" : "heuristic (dashed)"}
            </Check>
          ))}
        </fieldset>
        <fieldset>
          <legend className="mb-1 text-[11px] font-semibold tracking-wide text-fg-muted uppercase">External</legend>
          <Check checked={filters.showExternal} onChange={(on) => setFilters({ showExternal: on })}>
            Show external modules
          </Check>
        </fieldset>
        {stats && (
          <div className="rounded border border-line bg-bg-0 p-2 text-[11.5px] leading-5 text-fg-muted">
            <div>{formatNumber(stats.nodes)} nodes · {formatNumber(stats.edges)} edges shown</div>
            <div>
              Layout: {stats.large ? `fast folder grid (over ${LARGE_GRAPH_THRESHOLD} nodes)` : "force-directed"}
            </div>
            {stats.truncated && <div className="text-warn">⚠ Truncated: {formatNumber(stats.totalNodes)} nodes in total</div>}
          </div>
        )}
        <div className="text-[11.5px] leading-5 text-fg-muted">
          <div className="mb-1 font-semibold tracking-wide uppercase">Keys</div>
          <div><kbd className="kbd">Tab</kbd> / <kbd className="kbd">←→</kbd> step through neighbours</div>
          <div><kbd className="kbd">Enter</kbd> open · <kbd className="kbd">Esc</kbd> clear</div>
          <div><kbd className="kbd">f</kbd> fit · <kbd className="kbd">+</kbd> <kbd className="kbd">-</kbd> zoom</div>
        </div>
      </div>
    </section>
  );
}
