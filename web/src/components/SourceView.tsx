import { useEffect, useMemo, useRef } from "react";
import { useApp } from "../state/AppContext";
import { useAsync } from "../state/hooks";
import { ErrorNote, Spinner } from "./Badges";

const LH = 18; // px per line; overlays are positioned with it

/**
 * Source preview: a gutter and the code as two <pre> blocks (cheap even for 20k lines), with
 * absolutely positioned overlays for the highlighted range and redacted lines.
 */
export function SourceView({ path, highlight }: { path: string; highlight?: { start: number; end: number } | null }) {
  const { api, projectId, dataVersion } = useApp();
  const src = useAsync(() => (projectId === null ? null : api.getSource(projectId, path)), [api, projectId, dataVersion, path]);
  const scrollRef = useRef<HTMLDivElement>(null);

  const lineCount = useMemo(() => (src.data ? src.data.content.split("\n").length : 0), [src.data]);
  const gutter = useMemo(() => Array.from({ length: lineCount }, (_, i) => i + 1).join("\n"), [lineCount]);

  const hlStart = highlight?.start ?? null;
  useEffect(() => {
    if (!src.data || !scrollRef.current) return;
    scrollRef.current.scrollTop = hlStart ? Math.max(0, (hlStart - 3) * LH) : 0;
  }, [src.data, hlStart]);

  if (src.error) return <ErrorNote message={src.error} />;
  if (!src.data) return <div className="p-2"><Spinner label="Loading source" /></div>;

  return (
    <div className="rounded border border-line bg-bg-0">
      <div className="flex items-center gap-2 border-b border-line px-2 py-1 text-[11px] text-fg-muted">
        <span className="mono truncate">{src.data.path}</span>
        <span className="ml-auto shrink-0">{src.data.lines} lines</span>
        {src.data.redacted_lines.length > 0 && (
          <span className="shrink-0 text-danger" title="Lines with possible secrets are redacted by the server">⚠ {src.data.redacted_lines.length} redacted</span>
        )}
        {src.data.truncated && <span className="shrink-0 text-warn">truncated</span>}
      </div>
      <div ref={scrollRef} className="relative max-h-[340px] overflow-auto" tabIndex={0} aria-label={`Source of ${src.data.path}`}>
        <div className="relative flex min-w-max">
          {highlight && (
            <div
              className="pointer-events-none absolute right-0 left-0 border-l-2 border-accent bg-accent/10"
              style={{ top: (highlight.start - 1) * LH + 4, height: (highlight.end - highlight.start + 1) * LH }}
              aria-hidden="true"
            />
          )}
          {src.data.redacted_lines.map((l) => (
            <div key={l} className="pointer-events-none absolute right-0 left-0 bg-danger/10" style={{ top: (l - 1) * LH + 4, height: LH }} aria-hidden="true" />
          ))}
          <pre className="sticky left-0 m-0 select-none bg-bg-0 py-1 pr-2 pl-2 text-right font-mono text-[11.5px] text-fg-faint" style={{ lineHeight: `${LH}px` }} aria-hidden="true">
            {gutter}
          </pre>
          <pre className="m-0 py-1 pr-4 font-mono text-[11.5px] text-fg" style={{ lineHeight: `${LH}px` }}>
            <code>{src.data.content}</code>
          </pre>
        </div>
      </div>
    </div>
  );
}
