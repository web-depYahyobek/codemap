import { useCallback, useEffect, useState, type KeyboardEvent } from "react";

export interface ListNavOptions {
  count: number;
  onOpen(index: number): void;
  /** Extra keys (e.g. ArrowLeft/Right in a tree). Return true if handled. */
  onKey?(key: string, index: number): boolean;
  /** DOM id prefix of the items, used to scroll the active one into view. */
  idPrefix: string;
}

/** Roving "active item" for a listbox: ArrowUp/Down, j/k, Home/End, Enter. */
export function useListNav({ count, onOpen, onKey, idPrefix }: ListNavOptions) {
  const [active, setActive] = useState(0);

  useEffect(() => {
    if (active >= count) setActive(Math.max(0, count - 1));
  }, [count, active]);

  useEffect(() => {
    const el = document.getElementById(`${idPrefix}-${active}`);
    if (el && typeof el.scrollIntoView === "function") el.scrollIntoView({ block: "nearest" });
  }, [active, idPrefix]);

  const onKeyDown = useCallback(
    (e: KeyboardEvent) => {
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      let handled = true;
      switch (e.key) {
        case "ArrowDown":
        case "j":
          setActive((a) => Math.min(count - 1, a + 1));
          break;
        case "ArrowUp":
        case "k":
          setActive((a) => Math.max(0, a - 1));
          break;
        case "Home":
          setActive(0);
          break;
        case "End":
          setActive(Math.max(0, count - 1));
          break;
        case "Enter":
          if (count > 0) onOpen(active);
          break;
        default:
          handled = onKey ? onKey(e.key, active) : false;
      }
      if (handled) {
        e.preventDefault();
        e.stopPropagation();
      }
    },
    [count, onOpen, onKey, active],
  );

  return { active, setActive, onKeyDown };
}
