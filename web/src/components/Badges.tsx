import type { Confidence, NodeFlag } from "../api/types";
import { langInfo } from "../lib/languages";

export function LangBadge({ language }: { language: string | null | undefined }) {
  const info = langInfo(language);
  return (
    <span
      className="inline-flex h-4 min-w-[22px] shrink-0 items-center justify-center rounded-sm px-1 font-mono text-[9.5px] font-semibold uppercase"
      style={{ color: info.color, backgroundColor: `${info.color}22` }}
      title={info.name}
    >
      {info.short}
    </span>
  );
}

const FLAG_META: Record<NodeFlag, { glyph: string; text: string; cls: string; title: string }> = {
  entry_point: { glyph: "▶", text: "entry", cls: "text-ok border-ok/40", title: "Entry point" },
  in_cycle: { glyph: "↻", text: "cycle", cls: "text-warn border-warn/40", title: "Part of an import cycle" },
  unused: { glyph: "○", text: "unused?", cls: "text-fg-muted border-line-strong", title: "No project file imports it (review candidate)" },
  has_secrets: { glyph: "⚠", text: "secret", cls: "text-danger border-danger/40", title: "Possible secret detected (value hidden)" },
  generated: { glyph: "⚙", text: "generated", cls: "text-fg-muted border-line-strong", title: "Generated file" },
  parse_errors: { glyph: "✕", text: "parse err", cls: "text-danger border-danger/40", title: "File had parse errors" },
};

export function FlagBadge({ flag, compact = false }: { flag: NodeFlag; compact?: boolean }) {
  const m = FLAG_META[flag];
  if (!m) return null;
  return (
    <span className={`inline-flex shrink-0 items-center gap-0.5 rounded border px-1 text-[10px] leading-4 ${m.cls}`} title={m.title} aria-label={m.title}>
      <span aria-hidden="true">{m.glyph}</span>
      {!compact && <span>{m.text}</span>}
    </span>
  );
}

export function Flags({ flags, compact = false }: { flags: NodeFlag[]; compact?: boolean }) {
  if (!flags.length) return null;
  return (
    <span className="inline-flex flex-wrap gap-1">
      {flags.map((f) => (
        <FlagBadge key={f} flag={f} compact={compact} />
      ))}
    </span>
  );
}

/** Line glyph mirrors the map: solid for parsed, dashed for heuristic. */
export function ConfidenceBadge({ confidence }: { confidence: Confidence }) {
  const parsed = confidence === "parsed";
  return (
    <span
      className={`inline-flex shrink-0 items-center gap-1 rounded px-1 text-[10px] leading-4 ${parsed ? "bg-bg-4 text-fg" : "border border-dashed border-warn/50 text-warn"}`}
      title={parsed ? "Parsed: read from the syntax tree and resolved deterministically" : "Heuristic: found syntactically but resolved by guessing"}
    >
      <svg width="14" height="4" aria-hidden="true">
        <line x1="0" y1="2" x2="14" y2="2" stroke="currentColor" strokeWidth="2" strokeDasharray={parsed ? undefined : "3 2"} />
      </svg>
      {confidence}
    </span>
  );
}

export function Spinner({ label = "Loading" }: { label?: string }) {
  return (
    <span role="status" className="inline-flex items-center gap-2 text-[12px] text-fg-muted">
      <span className="h-3 w-3 animate-spin rounded-full border-2 border-line-strong border-t-accent" aria-hidden="true" />
      {label}…
    </span>
  );
}

export function ErrorNote({ message }: { message: string }) {
  return (
    <div role="alert" className="m-2 rounded border border-danger/40 bg-danger/10 px-2 py-1.5 text-[12px] text-danger">
      <span aria-hidden="true">✕ </span>
      {message}
    </div>
  );
}
