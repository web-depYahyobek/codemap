import type { CyElements } from "./elements";

export interface Neighbour {
  id: string;
  label: string;
  direction: "out" | "in";
}

/** Neighbours of `id` in the visible graph: outgoing targets first, then incoming sources, each sorted by label. */
export function orderedNeighbours(elements: CyElements, id: string): Neighbour[] {
  const labels = new Map(elements.nodes.map((n) => [n.data.id, n.data.label]));
  const out = new Map<string, Neighbour>();
  const inc = new Map<string, Neighbour>();
  for (const e of elements.edges) {
    const { source, target } = e.data;
    if (source === id && target !== id && !out.has(target)) out.set(target, { id: target, label: labels.get(target) ?? target, direction: "out" });
    if (target === id && source !== id && !inc.has(source) && !out.has(source)) inc.set(source, { id: source, label: labels.get(source) ?? source, direction: "in" });
  }
  for (const k of out.keys()) inc.delete(k);
  const byLabel = (a: Neighbour, b: Neighbour) => a.label.localeCompare(b.label) || a.id.localeCompare(b.id);
  return [...[...out.values()].sort(byLabel), ...[...inc.values()].sort(byLabel)];
}
