import type { ReactNode } from "react";
import type { Coverage } from "../api/types";
import { formatNumber, langInfo } from "../lib/languages";
import { useApp } from "../state/AppContext";
import { useAsync } from "../state/hooks";
import { ErrorNote, LangBadge, Spinner } from "./Badges";

const COVERAGE: Record<Coverage, { glyph: string; cls: string; text: string }> = {
  parsed: { glyph: "●", cls: "text-ok", text: "parsed" },
  partial: { glyph: "◐", cls: "text-warn", text: "partial" },
  unsupported: { glyph: "○", cls: "text-fg-muted", text: "counted only" },
};

function Stat({ label, value }: { label: string; value: number }) {
  return (
    <div className="card flex flex-col gap-0.5">
      <span className="text-[11px] tracking-wide text-fg-muted uppercase">{label}</span>
      <span className="font-mono text-[20px] font-semibold text-fg">{formatNumber(value)}</span>
    </div>
  );
}

function Health({ label, value, tone, glyph, hint }: { label: string; value: number; tone: "ok" | "warn" | "danger"; glyph: string; hint: string }) {
  const zero = value === 0;
  const cls = zero ? "text-ok border-ok/30" : tone === "danger" ? "text-danger border-danger/40" : "text-warn border-warn/40";
  return (
    <div className={`card flex items-center gap-3 border ${cls}`} title={hint}>
      <span className="text-[18px]" aria-hidden="true">{zero ? "✓" : glyph}</span>
      <div className="flex flex-col">
        <span className="font-mono text-[18px] font-semibold">{formatNumber(value)}</span>
        <span className="text-[11.5px] text-fg-muted">{label}</span>
      </div>
    </div>
  );
}

function Panel({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="card min-w-0">
      <h2 className="mb-2 text-[11px] font-semibold tracking-wider text-fg-muted uppercase">{title}</h2>
      {children}
    </section>
  );
}

function FileLink({ id, path, right }: { id: string; path: string; right?: ReactNode }) {
  const { select } = useApp();
  return (
    <li>
      <button type="button" className="flex w-full items-center gap-2 rounded px-1 py-0.5 text-left hover:bg-bg-3" onClick={() => select(id)}>
        <span className="mono truncate text-[12px] text-nav">{path}</span>
        {right && <span className="ml-auto shrink-0 font-mono text-[11px] text-fg-muted">{right}</span>}
      </button>
    </li>
  );
}

export function OverviewPage() {
  const { api, projectId, dataVersion } = useApp();
  const ov = useAsync(() => (projectId === null ? null : api.getOverview(projectId)), [api, projectId, dataVersion]);
  if (projectId === null) return <EmptyState />;
  if (ov.error) return <ErrorNote message={ov.error} />;
  if (!ov.data) return <div className="p-6"><Spinner label="Loading overview" /></div>;
  const d = ov.data;
  const maxFiles = Math.max(1, ...d.languages.map((l) => l.files));
  return (
    <div className="h-full overflow-auto">
      <div className="mx-auto flex max-w-[1180px] flex-col gap-4 p-5">
        <header className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
          <h1 className="text-[20px] font-semibold text-fg">{d.project.name}</h1>
          <span className="mono text-[12px] text-fg-muted">{d.project.root_path}</span>
          {d.project.last_scanned_at && <span className="ml-auto text-[11.5px] text-fg-faint">Last scan {new Date(d.project.last_scanned_at).toLocaleString()}</span>}
        </header>

        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 xl:grid-cols-7">
          <Stat label="Files" value={d.counts.files} />
          <Stat label="Parsed" value={d.counts.parsed_files} />
          <Stat label="Directories" value={d.counts.directories} />
          <Stat label="Symbols" value={d.counts.symbols} />
          <Stat label="Edges" value={d.counts.edges} />
          <Stat label="External" value={d.counts.external_modules} />
          <Stat label="Lines" value={d.counts.lines} />
        </div>

        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          <Health label="Import cycles" value={d.health.cycles} tone="warn" glyph="↻" hint="Strongly connected components in the file import graph" />
          <Health label="Unused files (review)" value={d.health.unused_files} tone="warn" glyph="○" hint="Parsed files no project file imports (heuristic)" />
          <Health label="Secret warnings" value={d.health.secrets} tone="danger" glyph="⚠" hint="Possible secrets; values are never shown" />
          <Health label="Files with parse errors" value={d.health.parse_error_files} tone="danger" glyph="✕" hint="Files that could not be fully parsed" />
        </div>

        <div className="grid gap-3 lg:grid-cols-2">
          <Panel title="Languages">
            <table className="w-full text-[12px]">
              <thead>
                <tr className="text-left text-[10.5px] text-fg-faint uppercase">
                  <th className="pb-1 font-medium">Language</th>
                  <th className="pb-1 font-medium">Files</th>
                  <th className="pb-1 text-right font-medium">Lines</th>
                  <th className="pb-1 text-right font-medium">Symbols</th>
                  <th className="pb-1 pl-3 font-medium">Coverage</th>
                </tr>
              </thead>
              <tbody>
                {d.languages.map((l) => {
                  const c = COVERAGE[l.coverage] ?? COVERAGE.unsupported;
                  return (
                    <tr key={l.language} className="border-t border-line">
                      <td className="py-1">
                        <span className="flex items-center gap-1.5"><LangBadge language={l.language} /> {langInfo(l.language).name}</span>
                      </td>
                      <td className="py-1">
                        <span className="flex items-center gap-2">
                          <span className="h-1.5 rounded-full" style={{ width: `${Math.max(4, (l.files / maxFiles) * 80)}px`, backgroundColor: langInfo(l.language).color }} aria-hidden="true" />
                          <span className="font-mono">{formatNumber(l.files)}</span>
                        </span>
                      </td>
                      <td className="py-1 text-right font-mono">{formatNumber(l.lines)}</td>
                      <td className="py-1 text-right font-mono">{formatNumber(l.symbols)}</td>
                      <td className={`py-1 pl-3 ${c.cls}`}>
                        <span aria-hidden="true">{c.glyph}</span> {c.text}
                        {l.parse_errors > 0 && <span className="text-fg-muted"> · {l.parse_errors} err</span>}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </Panel>
          <Panel title="Entry points">
            {d.entry_points.length === 0 ? (
              <p className="text-[12px] text-fg-muted">No entry points detected.</p>
            ) : (
              <ul>
                {d.entry_points.map((e) => (
                  <FileLink key={e.id} id={e.id} path={e.path} right={<span className="text-ok">▶ {e.reason}</span>} />
                ))}
              </ul>
            )}
          </Panel>
          <Panel title="Most depended-on (fan-in)">
            <ul>
              {d.health.top_fan_in.map((f) => (
                <FileLink key={f.id} id={f.id} path={f.path} right={`${f.fan_in} importers`} />
              ))}
            </ul>
          </Panel>
          <Panel title="Largest files">
            <ul>
              {d.health.largest_files.map((f) => (
                <FileLink key={f.id} id={f.id} path={f.path} right={`${formatNumber(f.lines)} lines`} />
              ))}
            </ul>
          </Panel>
        </div>
        <p className="text-[11px] text-fg-faint">
          Static analysis only: no code is executed. Edges are labelled <span className="text-fg-muted">parsed</span> (resolved deterministically) or <span className="text-fg-muted">heuristic</span> (best guess). Secret values are never displayed.
        </p>
      </div>
    </div>
  );
}

function EmptyState() {
  return (
    <div className="flex h-full items-center justify-center p-8 text-center">
      <div className="max-w-md">
        <h1 className="mb-2 text-[18px] font-semibold">No project yet</h1>
        <p className="text-[13px] text-fg-muted">Enter a folder path in “Scan folder” at the top to index a codebase. Everything stays on this machine.</p>
      </div>
    </div>
  );
}
