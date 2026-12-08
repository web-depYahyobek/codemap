import type { DataSource } from "../api/client";
import type { ProjectSummary } from "../api/types";
import { formatNumber } from "../lib/languages";
import type { MapStats } from "./map/CodeMap";
import type { ScanUi } from "./TopBar";

interface Props {
  source: DataSource | null;
  scan: ScanUi;
  project: ProjectSummary | null;
  mapStats: MapStats | null;
  selectedId: string | null;
}

export function StatusBar({ source, scan, project, mapStats, selectedId }: Props) {
  let scanText = "Idle";
  let scanGlyph = "●";
  let scanCls = "text-fg-muted";
  if (scan.running) {
    const p = scan.status?.progress;
    scanText = p ? `Scanning: ${p.phase} ${p.done}/${p.total}` : "Scanning…";
    scanGlyph = "◌";
    scanCls = "text-accent";
  } else if (scan.error) {
    scanText = "Scan failed";
    scanGlyph = "✕";
    scanCls = "text-danger";
  } else if (scan.status?.status === "completed") {
    const s = scan.status.summary;
    scanText = s ? `Scan complete: ${formatNumber(s.files_total)} files in ${formatNumber(s.duration_ms)} ms` : "Scan complete";
    scanGlyph = "✓";
    scanCls = "text-ok";
  } else if (project?.last_scanned_at) {
    scanText = `Indexed ${new Date(project.last_scanned_at).toLocaleString()}`;
  }

  return (
    <footer className="flex h-6 shrink-0 items-center gap-4 border-t border-line bg-bg-0 px-3 text-[11px] text-fg-muted" aria-label="Status bar">
      {source === "mock" ? (
        <span className="rounded bg-warn/15 px-1.5 font-semibold text-warn" title="The backend at /api is not reachable (or ?mock=1 is set); showing built-in sample data">
          ◆ Mock data
        </span>
      ) : source === "api" ? (
        <span className="rounded bg-ok/10 px-1.5 text-ok" title="Connected to the local CODEMAP API">
          ● API
        </span>
      ) : (
        <span>Connecting…</span>
      )}
      <span className={scanCls} role="status" aria-live="polite">
        <span aria-hidden="true">{scanGlyph}</span> {scanText}
      </span>
      {project && (
        <span>
          {formatNumber(project.files)} files · {formatNumber(project.symbols)} symbols
        </span>
      )}
      {mapStats && (
        <span>
          map {formatNumber(mapStats.nodes)} nodes / {formatNumber(mapStats.edges)} edges{mapStats.large ? " (fast mode)" : ""}
        </span>
      )}
      {selectedId && <span className="mono ml-auto max-w-[40%] truncate text-fg-faint">{selectedId}</span>}
      <span className={selectedId ? "" : "ml-auto"}>
        <kbd className="kbd">1</kbd>–<kbd className="kbd">5</kbd> views · <kbd className="kbd">/</kbd> search · <kbd className="kbd">Esc</kbd> close
      </span>
    </footer>
  );
}
