import { useState, type FormEvent, type KeyboardEvent, type Ref } from "react";
import type { ProjectSummary, ScanStatus } from "../api/types";
import { IconLogo, IconSearch } from "./Icons";

export interface ScanUi {
  running: boolean;
  status: ScanStatus | null;
  error: string | null;
}

interface Props {
  projects: ProjectSummary[];
  projectId: number | null;
  onProject(id: number): void;
  onScan(path: string, full: boolean): void;
  scan: ScanUi;
  query: string;
  onQuery(q: string): void;
  onSearchKey(e: KeyboardEvent<HTMLInputElement>): void;
  onSearchFocus(): void;
  searchRef: Ref<HTMLInputElement>;
}

export function TopBar({ projects, projectId, onProject, onScan, scan, query, onQuery, onSearchKey, onSearchFocus, searchRef }: Props) {
  const [path, setPath] = useState("");
  const [full, setFull] = useState(false);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (path.trim()) onScan(path.trim(), full);
  };
  const p = scan.status?.progress;
  const pct = p && p.total > 0 ? Math.round((p.done / p.total) * 100) : 0;

  return (
    <header className="flex h-11 shrink-0 items-center gap-3 border-b border-line bg-bg-0 px-3">
      <div className="flex items-center gap-2 pr-1 text-accent">
        <IconLogo size={20} />
        <span className="text-[13px] font-bold tracking-[0.14em] text-fg">CODEMAP</span>
      </div>
      <select
        className="input h-7 max-w-[220px] min-w-[150px]"
        aria-label="Project"
        value={projectId ?? ""}
        onChange={(e) => onProject(Number(e.target.value))}
        disabled={!projects.length}
      >
        {!projects.length && <option value="">No projects</option>}
        {projects.map((pr) => (
          <option key={pr.id} value={pr.id}>
            {pr.name} ({pr.files} files)
          </option>
        ))}
      </select>

      <form className="flex min-w-0 items-center gap-1.5" onSubmit={submit} aria-label="Scan a folder">
        <input
          className="input mono w-[260px] min-w-0"
          placeholder="Folder path, e.g. D:/code/my-app"
          aria-label="Folder path to scan"
          value={path}
          onChange={(e) => setPath(e.target.value)}
        />
        <label className="flex items-center gap-1 text-[11.5px] text-fg-muted" title="Re-parse every file instead of only changed ones">
          <input type="checkbox" className="accent-[var(--color-accent)]" checked={full} onChange={(e) => setFull(e.target.checked)} />
          full
        </label>
        <button type="submit" className="btn-primary" disabled={scan.running || !path.trim()}>
          {scan.running ? "Scanning…" : "Scan folder"}
        </button>
      </form>
      {scan.running && p && (
        <div className="flex items-center gap-2 text-[11.5px] text-fg-muted" role="status" aria-live="polite">
          <div className="h-1.5 w-28 overflow-hidden rounded-full bg-bg-4" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100} aria-label="Scan progress">
            <div className="h-full bg-accent transition-[width]" style={{ width: `${pct}%` }} />
          </div>
          <span>
            {p.phase} {p.done}/{p.total}
          </span>
        </div>
      )}
      {scan.error && !scan.running && (
        <span className="truncate text-[11.5px] text-danger" role="alert" title={scan.error}>
          ✕ {scan.error}
        </span>
      )}

      <div className="relative ml-auto w-[320px] min-w-[180px]">
        <IconSearch size={14} className="pointer-events-none absolute top-1/2 left-2 -translate-y-1/2 text-fg-faint" />
        <input
          ref={searchRef}
          type="search"
          className="input w-full pr-14 pl-7"
          placeholder="Search files, symbols, imports"
          aria-label="Search"
          value={query}
          onChange={(e) => onQuery(e.target.value)}
          onKeyDown={onSearchKey}
          onFocus={onSearchFocus}
        />
        <span className="pointer-events-none absolute top-1/2 right-2 flex -translate-y-1/2 gap-1">
          <kbd className="kbd">/</kbd>
          <kbd className="kbd">Ctrl K</kbd>
        </span>
      </div>
    </header>
  );
}
