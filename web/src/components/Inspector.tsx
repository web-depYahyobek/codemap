import { useState, type ReactNode } from "react";
import type { DependenciesResponse, EdgeWithNode, GraphNode } from "../api/types";
import { formatBytes, formatNumber } from "../lib/languages";
import { useApp } from "../state/AppContext";
import { useAsync } from "../state/hooks";
import { ConfidenceBadge, ErrorNote, Flags, LangBadge, Spinner } from "./Badges";
import { IconClose, IconTarget } from "./Icons";
import { SourceView } from "./SourceView";

function Section({ title, count, children, open = true }: { title: string; count?: number; children: ReactNode; open?: boolean }) {
  return (
    <details open={open} className="group border-t border-line">
      <summary className="flex h-7 cursor-pointer list-none items-center gap-1 px-3 text-[11px] font-semibold tracking-wide text-fg-muted uppercase select-none hover:text-fg">
        <span className="inline-block transition-transform group-open:rotate-90" aria-hidden="true">›</span>
        {title}
        {count !== undefined && <span className="ml-auto rounded-full bg-bg-4 px-1.5 font-mono text-[10px] font-normal">{count}</span>}
      </summary>
      <div className="px-3 pb-3">{children}</div>
    </details>
  );
}

function nodeTitle(n: GraphNode): string {
  if (n.kind === "symbol") return `${n.attrs.qualified_name ?? n.label} · ${n.path}`;
  return n.path ?? n.label;
}

const LIST_CAP = 150;

function EdgeList({ items, direction }: { items: EdgeWithNode[]; direction: "in" | "out" }) {
  const { select } = useApp();
  const [all, setAll] = useState(false);
  if (!items.length) return <p className="text-[12px] text-fg-muted">{direction === "in" ? "Nothing depends on this." : "No outgoing dependencies."}</p>;
  const shown = all ? items : items.slice(0, LIST_CAP);
  return (
    <ul className="flex flex-col">
      {shown.map(({ edge, node }) => (
        <li key={edge.id}>
          <button
            type="button"
            className="flex w-full items-center gap-1.5 rounded px-1 py-[3px] text-left hover:bg-bg-3"
            onClick={() => select(node.id)}
            title={`${edge.kind}${edge.detail ? `: ${edge.detail}` : ""} (${edge.evidence.file}${edge.evidence.start_line ? `:${edge.evidence.start_line}` : ""})`}
          >
            <span className={`shrink-0 font-mono text-[11px] ${direction === "in" ? "text-accent" : "text-nav"}`} aria-label={direction === "in" ? "incoming" : "outgoing"}>
              {direction === "in" ? "←" : "→"}
            </span>
            {node.kind === "module" ? <span className="shrink-0 text-[10px] text-fg-faint">ext</span> : <LangBadge language={node.language} />}
            <span className={`mono min-w-0 truncate text-[11.5px] ${node.kind === "module" ? "text-fg-muted" : "text-nav"}`}>{node.kind === "symbol" ? node.attrs.qualified_name ?? node.label : node.path ?? node.label}</span>
            <span className="ml-auto flex shrink-0 items-center gap-1">
              <span className="text-[10px] text-fg-faint">{edge.kind}</span>
              <ConfidenceBadge confidence={edge.confidence} />
              {edge.evidence.start_line !== null && <span className="font-mono text-[10px] text-fg-faint">L{edge.evidence.start_line}</span>}
            </span>
          </button>
        </li>
      ))}
      {items.length > LIST_CAP && !all && (
        <li>
          <button type="button" className="link px-1 text-[11.5px]" onClick={() => setAll(true)}>
            Show all {items.length}
          </button>
        </li>
      )}
    </ul>
  );
}

function ImpactSection({ node }: { node: GraphNode }) {
  const { api, projectId, select, setImpact } = useApp();
  const [depth, setDepth] = useState(2);
  const [result, setResult] = useState<DependenciesResponse | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const run = async () => {
    if (projectId === null) return;
    setBusy(true);
    setError(null);
    try {
      const r = await api.getDependencies(projectId, node.id, "in", depth);
      setResult(r);
      setImpact(node.id, r.nodes.map((n) => n.node.id));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };
  const byDistance = new Map<number, GraphNode[]>();
  for (const n of result?.nodes ?? []) {
    if (!byDistance.has(n.distance)) byDistance.set(n.distance, []);
    byDistance.get(n.distance)!.push(n.node);
  }
  return (
    <Section title="Change impact" count={result ? result.nodes.length : undefined}>
      <p className="mb-2 text-[11.5px] text-fg-muted">What depends on this {node.kind}, directly or transitively (static analysis).</p>
      <div className="flex items-center gap-2">
        <label className="flex items-center gap-1 text-[12px] text-fg-muted">
          Depth
          <select className="input h-6 py-0" value={depth} onChange={(e) => setDepth(Number(e.target.value))} aria-label="Impact depth">
            {[1, 2, 3, 4, 5, 10].map((d) => (
              <option key={d} value={d}>
                {d}
              </option>
            ))}
          </select>
        </label>
        <button type="button" className="btn-primary" onClick={run} disabled={busy}>
          {busy ? "Analysing…" : "Show change impact"}
        </button>
        {result && (
          <button type="button" className="btn" onClick={() => { setResult(null); setImpact(null, []); }}>
            Clear
          </button>
        )}
      </div>
      {error && <ErrorNote message={error} />}
      {result && (
        <div className="mt-2">
          {result.nodes.length === 0 && <p className="text-[12px] text-ok">✓ Nothing depends on this. Changes stay local.</p>}
          {[...byDistance.entries()].map(([d, nodes]) => (
            <div key={d} className="mb-1.5">
              <div className="text-[10.5px] text-fg-faint uppercase">{d === 1 ? "Direct dependants" : `${d} hops away`} · {nodes.length}</div>
              <ul>
                {nodes.slice(0, LIST_CAP).map((n) => (
                  <li key={n.id}>
                    <button type="button" className="mono w-full truncate rounded px-1 text-left text-[11.5px] text-nav hover:bg-bg-3" onClick={() => select(n.id)}>
                      {nodeTitle(n)}
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          ))}
          {result.nodes.length > 0 && <p className="text-[11px] text-fg-faint">Affected nodes are outlined in the Code Map.</p>}
        </div>
      )}
    </Section>
  );
}

export function Inspector({ nodeId, onClose }: { nodeId: string; onClose(): void }) {
  const { api, projectId, dataVersion, select, showInMap } = useApp();
  const res = useAsync(() => (projectId === null ? null : api.getNode(projectId, nodeId)), [api, projectId, dataVersion, nodeId]);
  const [hl, setHl] = useState<{ id: string; start: number; end: number } | null>(null);
  const d = res.data;
  const n = d?.node;
  const highlight = hl && hl.id.startsWith(`sym:${n?.path}#`) ? hl : n?.kind === "symbol" && n.attrs.start_line ? { id: n.id, start: n.attrs.start_line, end: n.attrs.end_line ?? n.attrs.start_line } : null;

  return (
    <aside className="flex h-full min-h-0 flex-col bg-bg-1" aria-label="Inspector">
      <div className="flex h-9 shrink-0 items-center gap-2 border-b border-line px-3">
        <span className="text-[11px] font-semibold tracking-wider text-fg-muted uppercase">Inspector</span>
        <span className="ml-auto" />
        {n && n.kind !== "directory" && (
          <button type="button" className="icon-btn" onClick={() => showInMap(n.id)} title="Show in Code Map" aria-label="Show in Code Map">
            <IconTarget />
          </button>
        )}
        <button type="button" className="icon-btn" onClick={onClose} title="Close (Esc)" aria-label="Close inspector">
          <IconClose />
        </button>
      </div>
      <div className="min-h-0 flex-1 overflow-auto">
        {res.error && <ErrorNote message={res.error} />}
        {!d && !res.error && <div className="p-3"><Spinner /></div>}
        {d && n && (
          <>
            <div className="px-3 py-3">
              <div className="flex items-center gap-2">
                {n.kind !== "directory" && n.kind !== "module" && <LangBadge language={n.language} />}
                <h2 className="mono min-w-0 truncate text-[14px] font-semibold text-fg" title={n.label}>{n.label}</h2>
                <span className="shrink-0 rounded bg-bg-4 px-1.5 text-[10.5px] text-fg-muted">{n.kind === "symbol" ? n.attrs.symbol_kind ?? "symbol" : n.kind}</span>
              </div>
              {n.path && <div className="mono mt-1 text-[11.5px] break-all text-fg-muted">{n.path}{n.kind === "symbol" && n.attrs.start_line ? `:${n.attrs.start_line}-${n.attrs.end_line}` : ""}</div>}
              {n.kind === "symbol" && n.attrs.signature && <pre className="mono mt-2 overflow-x-auto rounded bg-bg-0 px-2 py-1 text-[11.5px] text-fg">{n.attrs.signature}</pre>}
              <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 text-[12px]">
                {n.language && (<><dt className="text-fg-muted">Language</dt><dd>{n.language}</dd></>)}
                {n.kind === "file" && (
                  <>
                    <dt className="text-fg-muted">Lines</dt><dd className="font-mono">{formatNumber(n.attrs.lines)}</dd>
                    <dt className="text-fg-muted">Size</dt><dd className="font-mono">{formatBytes(n.attrs.size_bytes)}</dd>
                    <dt className="text-fg-muted">Status</dt><dd>{n.attrs.status}</dd>
                  </>
                )}
                {n.metrics && (
                  <>
                    <dt className="text-fg-muted">Fan-in</dt><dd className="font-mono">{n.metrics.fan_in} <span className="font-sans text-fg-faint">files import this</span></dd>
                    <dt className="text-fg-muted">Fan-out</dt><dd className="font-mono">{n.metrics.fan_out} <span className="font-sans text-fg-faint">project files imported</span></dd>
                  </>
                )}
                {n.kind === "module" && (<><dt className="text-fg-muted">Origin</dt><dd>{n.attrs.external ? "external / unresolved" : "module"}</dd></>)}
                {n.kind === "directory" && (<><dt className="text-fg-muted">Files</dt><dd className="font-mono">{n.attrs.files ?? 0}</dd></>)}
              </dl>
              {n.flags.length > 0 && <div className="mt-2"><Flags flags={n.flags} /></div>}
              {n.parent && n.parent.startsWith("file:") && (
                <button type="button" className="link mt-2 text-[12px]" onClick={() => select(n.parent!)}>↑ {n.parent.slice(5)}</button>
              )}
            </div>

            <Section title="Incoming (used by)" count={d.incoming.length}>
              <EdgeList items={d.incoming} direction="in" />
            </Section>
            <Section title="Outgoing (depends on)" count={d.outgoing.length}>
              <EdgeList items={d.outgoing} direction="out" />
            </Section>

            {n.kind === "file" && (
              <Section title="Symbols" count={d.symbols.length}>
                {d.symbols.length === 0 ? (
                  <p className="text-[12px] text-fg-muted">No symbols.</p>
                ) : (
                  <ul>
                    {d.symbols.map((s) => {
                      const depth = (s.attrs.qualified_name ?? s.label).split(".").length - 1;
                      return (
                        <li key={s.id}>
                          <button
                            type="button"
                            className={`flex w-full items-center gap-1.5 rounded px-1 py-[2px] text-left hover:bg-bg-3 ${hl?.id === s.id ? "bg-accent-soft" : ""}`}
                            style={{ paddingLeft: 4 + depth * 14 }}
                            onClick={() => setHl({ id: s.id, start: s.attrs.start_line ?? 1, end: s.attrs.end_line ?? s.attrs.start_line ?? 1 })}
                            onDoubleClick={() => select(s.id)}
                            title="Click: highlight in source · Double-click: inspect symbol"
                          >
                            <span className="w-12 shrink-0 text-[10px] text-fg-faint">{s.attrs.symbol_kind}</span>
                            <span className="mono truncate text-[11.5px] text-fg">{s.label}</span>
                            <span className="ml-auto shrink-0 font-mono text-[10.5px] text-fg-faint">
                              {s.attrs.start_line}–{s.attrs.end_line}
                            </span>
                          </button>
                        </li>
                      );
                    })}
                  </ul>
                )}
              </Section>
            )}

            {n.kind === "file" && (
              <Section title="Imports" count={d.imports.length}>
                {d.imports.length === 0 ? (
                  <p className="text-[12px] text-fg-muted">No imports.</p>
                ) : (
                  <ul className="flex flex-col gap-0.5">
                    {d.imports.map((imp, i) => {
                      const internal = imp.resolved?.startsWith("file:");
                      return (
                        <li key={i} className="flex items-center gap-1.5 text-[11.5px]">
                          <span className="w-8 shrink-0 font-mono text-[10px] text-fg-faint">L{imp.line}</span>
                          <span className="mono min-w-0 truncate" title={imp.names.length ? `${imp.module}: ${imp.names.join(", ")}` : imp.module}>
                            {imp.module}
                            {imp.names.length > 0 && <span className="text-fg-faint"> {"{"}{imp.names.join(", ")}{"}"}</span>}
                          </span>
                          <span className="ml-auto flex shrink-0 items-center gap-1">
                            {imp.resolved ? (
                              internal ? (
                                <button type="button" className="link mono max-w-[140px] truncate text-[11px]" onClick={() => select(imp.resolved!)} title={imp.resolved.slice(5)}>
                                  → {imp.resolved.slice(5).split("/").pop()}
                                </button>
                              ) : (
                                <span className="text-[10.5px] text-fg-muted" title={imp.resolved}>external</span>
                              )
                            ) : (
                              <span className="text-[10.5px] text-warn">unresolved</span>
                            )}
                            <ConfidenceBadge confidence={imp.confidence} />
                          </span>
                        </li>
                      );
                    })}
                  </ul>
                )}
              </Section>
            )}

            {d.findings.length > 0 && (
              <Section title="Findings" count={d.findings.length}>
                <ul className="flex flex-col gap-0.5">
                  {d.findings.map((f) => (
                    <li key={f.id} className="flex items-center gap-2 text-[12px]">
                      <span className={f.category === "secret" ? "text-danger" : "text-warn"} aria-hidden="true">{f.category === "secret" ? "⚠" : "•"}</span>
                      <span className="mono">{f.kind}</span>
                      <span className="text-fg-faint">{f.category}</span>
                      <span className="ml-auto font-mono text-[11px] text-fg-muted">{f.line !== null ? `line ${f.line}` : "file"}</span>
                    </li>
                  ))}
                </ul>
                {d.findings.some((f) => f.category === "secret") && <p className="mt-1 text-[11px] text-fg-faint">Secret values are never shown.</p>}
              </Section>
            )}

            {(n.kind === "file" || n.kind === "symbol") && <ImpactSection key={n.id} node={n} />}

            {(n.kind === "file" || n.kind === "symbol") && n.path && (
              <Section title="Source preview">
                <SourceView path={n.path} highlight={highlight} />
              </Section>
            )}
          </>
        )}
      </div>
    </aside>
  );
}
