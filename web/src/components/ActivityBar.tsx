import type { ComponentType } from "react";
import { IconDeps, IconExplorer, IconMap, IconOverview, IconSearch } from "./Icons";

export type View = "overview" | "explorer" | "map" | "search" | "deps";

export const VIEWS: { id: View; label: string; Icon: ComponentType<{ size?: number }> }[] = [
  { id: "overview", label: "Overview", Icon: IconOverview },
  { id: "explorer", label: "Explorer", Icon: IconExplorer },
  { id: "map", label: "Code Map", Icon: IconMap },
  { id: "search", label: "Search", Icon: IconSearch },
  { id: "deps", label: "Dependencies", Icon: IconDeps },
];

export function ActivityBar({ view, sideOpen, onView }: { view: View; sideOpen: boolean; onView(v: View): void }) {
  return (
    <nav className="flex w-12 shrink-0 flex-col items-center gap-1 border-r border-line bg-bg-0 py-2" aria-label="Views">
      {VIEWS.map(({ id, label, Icon }, i) => {
        const active = view === id;
        return (
          <button
            key={id}
            type="button"
            onClick={() => onView(id)}
            aria-label={`${label} (${i + 1})`}
            aria-current={active ? "page" : undefined}
            title={`${label}  ·  ${i + 1}`}
            className={`group relative flex h-10 w-10 items-center justify-center rounded-md ${active ? "text-fg" : "text-fg-faint hover:text-fg-muted"}`}
          >
            {active && <span className={`absolute top-1.5 bottom-1.5 -left-1 w-[2px] rounded-full ${sideOpen || id === "overview" ? "bg-accent" : "bg-fg-faint"}`} aria-hidden="true" />}
            <Icon size={20} />
            <span
              role="tooltip"
              className="pointer-events-none absolute left-11 z-50 hidden rounded border border-line-strong bg-bg-0 px-2 py-1 text-[11.5px] whitespace-nowrap text-fg shadow-lg group-hover:block group-focus-visible:block"
            >
              {label} <span className="kbd ml-1">{i + 1}</span>
            </span>
          </button>
        );
      })}
    </nav>
  );
}
