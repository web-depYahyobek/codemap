import { useMemo, useState, type ReactNode } from "react";
import { useApp } from "../state/AppContext";
import { useAsync } from "../state/hooks";
import { ErrorNote, Spinner } from "./Badges";
import { IconChevron } from "./Icons";

function Section({ title, count, children, defaultOpen = true }: { title: string; count: number; children: ReactNode; defaultOpen?: boolean }) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <div className="border-t border-line">
      <button type="button" className="flex h-7 w-full items-center gap-1 px-2 text-[11px] font-semibold tracking-wide text-fg-muted uppercase hover:text-fg" aria-expanded={open} onClick={() => setOpen(!open)}>
        <IconChevron className={`transition-transform ${open ? "rotate-90" : ""}`} />
        {title}
        <span className="ml-auto rounded-full bg-bg-4 px-1.5 font-mono text-[10px] font-normal">{count}</span>
      </button>
      {open && <div className="pb-2">{children}</div>}
    </div>
  );
}

function PathButton({ id, path, extra }: { id: string; path: string; extra?: ReactNode }) {
  const { select, selectedId } = useApp();
  return (
    <button
      type="button"
      className={`row h-[22px] ${selectedId === id ? "bg-accent-soft" : ""}`}
      onClick={() => select(id)}
      title={path}
    >
      <span className="mono truncate text-[11.5px] text-nav">{path}</span>
      {extra && <span className="ml-auto shrink-0 pl-1">{extra}</span>}
    </button>
  );
}

export function DependenciesPanel() {
  const { api, projectId, dataVersion } = useApp();
  const m = useAsync(() => (projectId === null ? null : api.getMetrics(projectId)), [api, projectId, dataVersion]);
  const [sort, setSort] = useState<"fan_in" | "fan_out">("fan_in");
  const files = useMemo(() => {
    if (!m.data) return [];
    return [...m.data.files].sort((a, b) => b[sort] - a[sort] || a.path.localeCompare(b.path)).slice(0, 60);
  }, [m.data, sort]);

  return (
    <section className="flex h-full min-h-0 flex-col" aria-label="Dependencies">
      <div className="panel-title">Dependencies</div>
      {m.loading && !m.data && <div className="px-3"><Spinner /></div>}
      {m.error && <ErrorNote message={m.error} />}
      {m.data && (
        <div className="min-h-0 flex-1 overflow-auto">
          <Section title="Entry points" count={m.data.entry_points.length}>
            {m.data.entry_points.map((e) => (
              <PathButton key={e.id} id={e.id} path={e.path} extra={<span className="text-[10px] text-ok" title="Entry point rule">▶ {e.reason}</span>} />
            ))}
          </Section>
          <Section title="Cycles" count={m.data.cycles.length}>
            {m.data.cycles.length === 0 && <p className="px-3 text-[12px] text-fg-muted">No import cycles.</p>}
            {m.data.cycles.map((c, i) => (
              <div key={i} className="mx-2 mb-1.5 rounded border border-warn/30 bg-warn/5 py-1">
                <div className="px-2 text-[10.5px] text-warn">↻ cycle {i + 1} · {c.nodes.length} files</div>
                {c.nodes.map((id) => (
                  <PathButton key={id} id={id} path={id.replace(/^file:/, "")} />
                ))}
              </div>
            ))}
          </Section>
          <Section title="Unused files (review)" count={m.data.unused_files.length}>
            {m.data.unused_files.length === 0 && <p className="px-3 text-[12px] text-fg-muted">None found.</p>}
            {m.data.unused_files.map((u) => (
              <PathButton key={u.id} id={u.id} path={u.path} extra={<span className="text-[10px] text-fg-faint" title={u.reason}>○</span>} />
            ))}
          </Section>
          <Section title="Fan-in / fan-out" count={m.data.files.length}>
            <div className="flex items-center gap-1 px-2 pb-1" role="group" aria-label="Sort by">
              <button type="button" className="chip" aria-pressed={sort === "fan_in"} onClick={() => setSort("fan_in")}>by fan-in</button>
              <button type="button" className="chip" aria-pressed={sort === "fan_out"} onClick={() => setSort("fan_out")}>by fan-out</button>
            </div>
            <div className="flex px-2 pb-0.5 text-[10px] text-fg-faint uppercase">
              <span>file</span>
              <span className="ml-auto w-9 text-right" title="Files importing this file">in</span>
              <span className="w-9 text-right" title="Project files this file imports">out</span>
            </div>
            {files.map((f) => (
              <PathButton
                key={f.id}
                id={f.id}
                path={f.path}
                extra={
                  <span className="flex font-mono text-[10.5px]">
                    <span className={`w-9 text-right ${sort === "fan_in" ? "text-fg" : "text-fg-muted"}`}>{f.fan_in}</span>
                    <span className={`w-9 text-right ${sort === "fan_out" ? "text-fg" : "text-fg-muted"}`}>{f.fan_out}</span>
                  </span>
                }
              />
            ))}
          </Section>
        </div>
      )}
    </section>
  );
}
