import { useCallback, useImperativeHandle, useRef, useState, type Ref } from "react";
import type { SearchKind, SearchResult } from "../api/types";
import { useApp } from "../state/AppContext";
import { useAsync, useDebounced } from "../state/hooks";
import { useListNav } from "../state/useListNav";
import { ErrorNote, LangBadge, Spinner } from "./Badges";

export interface SearchHandle {
  focusResults(): void;
  openActive(): void;
}

const KINDS: { kind: SearchKind; label: string; glyph: string }[] = [
  { kind: "file", label: "Files", glyph: "F" },
  { kind: "symbol", label: "Symbols", glyph: "S" },
  { kind: "import", label: "Imports", glyph: "I" },
];

export function SearchPanel({ query, languages, handle }: { query: string; languages: string[]; handle?: Ref<SearchHandle> }) {
  const { api, projectId, dataVersion, select } = useApp();
  const [kinds, setKinds] = useState<SearchKind[]>(["file", "symbol", "import"]);
  const [language, setLanguage] = useState("");
  const q = useDebounced(query.trim(), 150);
  const listRef = useRef<HTMLDivElement>(null);

  const res = useAsync(
    () => (projectId === null || !q ? null : api.search(projectId, { q, kind: kinds, language: language ? [language] : undefined, limit: 100 })),
    [api, projectId, dataVersion, q, kinds.join(","), language],
  );
  const results: SearchResult[] = res.data?.results ?? [];

  const open = useCallback((i: number) => {
    const r = results[i];
    if (r) select(r.id);
  }, [results, select]);
  const nav = useListNav({ count: results.length, onOpen: open, idPrefix: "search-row" });

  useImperativeHandle(handle, () => ({
    focusResults: () => listRef.current?.focus(),
    openActive: () => open(nav.active),
  }), [open, nav.active]);

  const toggleKind = (k: SearchKind) =>
    setKinds((prev) => (prev.includes(k) ? (prev.length > 1 ? prev.filter((x) => x !== k) : prev) : [...prev, k]));

  return (
    <section className="flex h-full min-h-0 flex-col" aria-label="Search">
      <div className="panel-title">
        <span>Search</span>
        {res.data && <span className="font-normal normal-case tracking-normal text-fg-faint">{res.data.total} results</span>}
      </div>
      <div className="flex flex-wrap items-center gap-1 px-2 pb-2">
        {KINDS.map((k) => (
          <button key={k.kind} type="button" className="chip" aria-pressed={kinds.includes(k.kind)} onClick={() => toggleKind(k.kind)}>
            {k.label}
          </button>
        ))}
        <select className="input ml-auto h-6 py-0 text-[11px]" aria-label="Language filter" value={language} onChange={(e) => setLanguage(e.target.value)}>
          <option value="">All languages</option>
          {languages.map((l) => (
            <option key={l} value={l}>
              {l}
            </option>
          ))}
        </select>
      </div>
      {!q && (
        <p className="px-3 text-[12px] leading-5 text-fg-muted">
          Type in the search box (<kbd className="kbd">/</kbd> or <kbd className="kbd">Ctrl K</kbd>) to find files, symbols and imports. Use <kbd className="kbd">↓</kbd> to move into the results, <kbd className="kbd">Enter</kbd> to open.
        </p>
      )}
      {res.loading && <div className="px-3"><Spinner label="Searching" /></div>}
      {res.error && <ErrorNote message={res.error} />}
      <div
        ref={listRef}
        role="listbox"
        aria-label="Search results"
        tabIndex={0}
        aria-activedescendant={results.length ? `search-row-${nav.active}` : undefined}
        onKeyDown={nav.onKeyDown}
        className="min-h-0 flex-1 overflow-auto pb-2 focus-visible:outline-offset-[-2px]"
      >
        {results.map((r, i) => {
          const k = KINDS.find((x) => x.kind === r.type)!;
          return (
            <div
              key={`${r.type}:${r.id}:${r.line ?? ""}:${r.label}`}
              id={`search-row-${i}`}
              role="option"
              aria-selected={i === nav.active}
              className="row flex-col items-stretch gap-0 py-1"
              onClick={() => {
                nav.setActive(i);
                open(i);
              }}
            >
              <span className="flex items-center gap-1.5">
                <span className="inline-flex h-4 w-4 shrink-0 items-center justify-center rounded-sm bg-bg-4 font-mono text-[9.5px] font-bold text-fg-muted" title={k.label}>
                  {k.glyph}
                </span>
                <span className="mono truncate text-[12px] text-fg">{r.label}</span>
                {r.symbol_kind && <span className="text-[10.5px] text-fg-faint">{r.symbol_kind}</span>}
                <span className="ml-auto"><LangBadge language={r.language} /></span>
              </span>
              <span className="mono truncate pl-[22px] text-[11px] text-fg-muted">
                {r.path}
                {r.line !== null ? `:${r.line}` : ""}
              </span>
              {r.context && <span className="mono truncate pl-[22px] text-[11px] text-fg-faint">{r.context}</span>}
            </div>
          );
        })}
        {q && res.data && results.length === 0 && <p className="px-3 py-2 text-[12px] text-fg-muted">No matches for “{q}”.</p>}
      </div>
    </section>
  );
}
