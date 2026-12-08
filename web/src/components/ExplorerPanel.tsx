import { useCallback, useMemo, useRef, useState } from "react";
import type { TreeDirectory, TreeEntry } from "../api/types";
import { formatNumber } from "../lib/languages";
import { useApp } from "../state/AppContext";
import { useAsync } from "../state/hooks";
import { useListNav } from "../state/useListNav";
import { ErrorNote, Flags, LangBadge, Spinner } from "./Badges";
import { IconChevron, IconFolder } from "./Icons";

export interface TreeRow {
  entry: TreeEntry;
  depth: number;
  expanded: boolean;
}

export const MAX_TREE_ROWS = 600;

/**
 * Flattens the visible part of the tree. With a filter, shows every file whose path contains it
 * (case-insensitive) plus its ancestor directories, all expanded.
 */
export function flattenTree(root: TreeDirectory, expanded: Set<string>, filter: string): TreeRow[] {
  const rows: TreeRow[] = [];
  const q = filter.trim().toLowerCase();
  if (q) {
    const walk = (dir: TreeDirectory, depth: number): TreeRow[] => {
      const out: TreeRow[] = [];
      for (const c of dir.children) {
        if (c.type === "directory") {
          const sub = walk(c, depth + 1);
          if (sub.length || c.path.toLowerCase().includes(q)) out.push({ entry: c, depth, expanded: true }, ...sub);
        } else if (c.path.toLowerCase().includes(q)) out.push({ entry: c, depth, expanded: false });
      }
      return out;
    };
    return walk(root, 0);
  }
  const walk = (dir: TreeDirectory, depth: number) => {
    for (const c of dir.children) {
      const isOpen = c.type === "directory" && expanded.has(c.id);
      rows.push({ entry: c, depth, expanded: isOpen });
      if (c.type === "directory" && isOpen) walk(c, depth + 1);
    }
  };
  walk(root, 0);
  return rows;
}

function countFiles(dir: TreeDirectory): number {
  let n = 0;
  for (const c of dir.children) n += c.type === "file" ? 1 : countFiles(c);
  return n;
}

export function ExplorerPanel() {
  const { api, projectId, dataVersion, select, selectedId } = useApp();
  const tree = useAsync(() => (projectId === null ? null : api.getTree(projectId)), [api, projectId, dataVersion]);
  const [filter, setFilter] = useState("");
  const [expanded, setExpanded] = useState<Set<string>>(() => new Set());
  const [seeded, setSeeded] = useState<TreeDirectory | null>(null);
  const listRef = useRef<HTMLDivElement>(null);

  // Expand the first level once per loaded tree.
  if (tree.data && seeded !== tree.data) {
    setSeeded(tree.data);
    setExpanded(new Set(tree.data.children.filter((c) => c.type === "directory").map((c) => c.id)));
  }

  const allRows = useMemo(() => (tree.data ? flattenTree(tree.data, expanded, filter) : []), [tree.data, expanded, filter]);
  const rows = allRows.length > MAX_TREE_ROWS ? allRows.slice(0, MAX_TREE_ROWS) : allRows;

  const toggle = useCallback((id: string, open?: boolean) => {
    setExpanded((prev) => {
      const next = new Set(prev);
      const isOpen = next.has(id);
      if (open === undefined ? isOpen : !open) next.delete(id);
      else next.add(id);
      return next;
    });
  }, []);

  const open = useCallback(
    (i: number) => {
      const r = rows[i];
      if (!r) return;
      if (r.entry.type === "directory") {
        if (!filter) toggle(r.entry.id);
      } else select(r.entry.id);
    },
    [rows, filter, toggle, select],
  );

  const nav = useListNav({
    count: rows.length,
    onOpen: open,
    idPrefix: "tree-row",
    onKey: (key, i) => {
      const r = rows[i];
      if (!r || filter) return false;
      if (key === "ArrowRight" && r.entry.type === "directory") {
        toggle(r.entry.id, true);
        return true;
      }
      if (key === "ArrowLeft") {
        if (r.entry.type === "directory" && r.expanded) toggle(r.entry.id, false);
        else {
          for (let k = i - 1; k >= 0; k--) {
            if (rows[k].depth < r.depth) {
              nav.setActive(k);
              break;
            }
          }
        }
        return true;
      }
      return false;
    },
  });

  return (
    <section className="flex h-full min-h-0 flex-col" aria-label="Explorer">
      <div className="panel-title">
        <span>Explorer</span>
        {tree.data && <span className="font-normal normal-case tracking-normal text-fg-faint">{formatNumber(countFiles(tree.data))} files</span>}
      </div>
      <div className="px-2 pb-2">
        <input
          className="input w-full"
          placeholder="Filter files…"
          aria-label="Filter files"
          value={filter}
          onChange={(e) => {
            setFilter(e.target.value);
            nav.setActive(0);
          }}
          onKeyDown={(e) => {
            if (e.key === "ArrowDown") {
              e.preventDefault();
              listRef.current?.focus();
            } else if (e.key === "Enter") {
              e.preventDefault();
              const firstFile = rows.findIndex((r) => r.entry.type === "file");
              if (firstFile >= 0) {
                nav.setActive(firstFile);
                open(firstFile);
              }
            }
          }}
        />
      </div>
      {tree.loading && !tree.data && <div className="px-3"><Spinner /></div>}
      {tree.error && <ErrorNote message={tree.error} />}
      <div
        ref={listRef}
        role="tree"
        aria-label="Project files"
        tabIndex={0}
        aria-activedescendant={rows.length ? `tree-row-${nav.active}` : undefined}
        onKeyDown={nav.onKeyDown}
        className="min-h-0 flex-1 overflow-auto pb-2 focus-visible:outline-offset-[-2px]"
      >
        {rows.map((r, i) => {
          const e = r.entry;
          const isDir = e.type === "directory";
          return (
            <div
              key={e.id}
              id={`tree-row-${i}`}
              role="treeitem"
              aria-level={r.depth + 1}
              aria-expanded={isDir ? r.expanded : undefined}
              aria-selected={i === nav.active}
              aria-current={e.id === selectedId ? "true" : undefined}
              className={`row h-[22px] ${e.id === selectedId ? "shadow-[inset_2px_0_0_var(--color-accent)] text-accent" : ""}`}
              style={{ paddingLeft: 6 + r.depth * 12 }}
              onClick={() => {
                nav.setActive(i);
                open(i);
              }}
              title={e.path}
            >
              {isDir ? (
                <>
                  <IconChevron className={`shrink-0 text-fg-faint transition-transform ${r.expanded ? "rotate-90" : ""}`} />
                  <IconFolder className="shrink-0 text-fg-muted" />
                  <span className="truncate">{e.name}</span>
                </>
              ) : (
                <>
                  <span className="w-[14px] shrink-0" />
                  <LangBadge language={e.language} />
                  <span className={`truncate ${e.status !== "parsed" ? "text-fg-muted" : ""}`}>{e.name}</span>
                  <Flags flags={e.flags} compact />
                  <span className="ml-auto shrink-0 pl-1 font-mono text-[10.5px] text-fg-faint" title={`${e.lines} lines`}>
                    {formatNumber(e.lines)}
                  </span>
                </>
              )}
            </div>
          );
        })}
        {allRows.length > MAX_TREE_ROWS && (
          <p className="px-3 py-2 text-[11px] text-fg-muted">
            Showing {MAX_TREE_ROWS} of {formatNumber(allRows.length)} rows. Refine the filter to see more.
          </p>
        )}
        {tree.data && filter && rows.length === 0 && <p className="px-3 py-2 text-[12px] text-fg-muted">No files match “{filter}”.</p>}
      </div>
    </section>
  );
}
