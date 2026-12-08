// Deterministic folder-grouped layout + layout/render option choice by graph size.
import type { CyElements } from "./elements";

/** Above this many leaf nodes no force-directed layout is run. */
export const LARGE_GRAPH_THRESHOLD = 300;

export const CELL_W = 130;
export const CELL_H = 56;
const GAP = 28; // space between packed blocks
const PAD = 18; // inner padding of a group (compound padding is 12px in the stylesheet)
const LABEL = 22; // room for the compound label

export interface Point {
  x: number;
  y: number;
}

interface Block {
  w: number;
  h: number;
  /** Places the block with its top-left corner at (x, y). */
  place(x: number, y: number, out: Map<string, Point>): void;
}

function gridBlock(ids: string[]): Block {
  const cols = Math.max(1, Math.ceil(Math.sqrt(ids.length * 1.8)));
  const rows = Math.ceil(ids.length / cols);
  return {
    w: cols * CELL_W,
    h: rows * CELL_H,
    place(x, y, out) {
      ids.forEach((id, i) => {
        out.set(id, { x: x + (i % cols) * CELL_W + CELL_W / 2, y: y + Math.floor(i / cols) * CELL_H + CELL_H / 2 });
      });
    },
  };
}

/** Shelf-packs blocks into rows close to a square overall shape. */
function packBlocks(blocks: Block[]): Block {
  if (blocks.length === 1) return blocks[0];
  const area = blocks.reduce((s, b) => s + (b.w + GAP) * (b.h + GAP), 0);
  const maxW = blocks.reduce((m, b) => Math.max(m, b.w), 0);
  const target = Math.max(maxW, Math.sqrt(area) * 1.4);
  const placed: { b: Block; x: number; y: number }[] = [];
  let x = 0;
  let y = 0;
  let rowH = 0;
  let width = 0;
  for (const b of blocks) {
    if (x > 0 && x + b.w > target) {
      y += rowH + GAP;
      x = 0;
      rowH = 0;
    }
    placed.push({ b, x, y });
    x += b.w + GAP;
    rowH = Math.max(rowH, b.h);
    width = Math.max(width, x - GAP);
  }
  return {
    w: width,
    h: y + rowH,
    place(ox, oy, out) {
      for (const p of placed) p.b.place(ox + p.x, oy + p.y, out);
    },
  };
}

function framed(inner: Block): Block {
  return {
    w: inner.w + PAD * 2,
    h: inner.h + PAD * 2 + LABEL,
    place(x, y, out) {
      inner.place(x + PAD, y + PAD + LABEL, out);
    },
  };
}

/**
 * Positions every leaf node so that each compound parent (directory) occupies its own
 * non-overlapping rectangle. Runs in O(n log n); deterministic for the same input.
 */
export function folderLayout(elements: Pick<CyElements, "nodes">): Map<string, Point> {
  const children = new Map<string, string[]>();
  const roots: string[] = [];
  for (const n of elements.nodes) {
    const p = n.data.parent;
    if (p) {
      if (!children.has(p)) children.set(p, []);
      children.get(p)!.push(n.data.id);
    } else roots.push(n.data.id);
  }
  const kindOf = new Map(elements.nodes.map((n) => [n.data.id, n.data.kind]));
  const labelOf = new Map(elements.nodes.map((n) => [n.data.id, n.data.label]));
  const byLabel = (a: string, b: string) => (labelOf.get(a) ?? a).localeCompare(labelOf.get(b) ?? b);

  const groupBlock = (ids: string[]): Block | null => {
    const leaves: string[] = [];
    const externals: string[] = [];
    const subs: Block[] = [];
    for (const id of [...ids].sort(byLabel)) {
      const kids = children.get(id);
      if (kids && kids.length) {
        const inner = groupBlock(kids);
        if (inner) subs.push(framed(inner));
      } else if (kindOf.get(id) === "module") externals.push(id);
      else leaves.push(id);
    }
    const blocks: Block[] = [];
    if (leaves.length) blocks.push(gridBlock(leaves));
    // larger groups first gives tighter shelves
    subs.sort((a, b) => b.h - a.h || b.w - a.w);
    blocks.push(...subs);
    if (externals.length) blocks.push(gridBlock(externals));
    if (!blocks.length) return null;
    return packBlocks(blocks);
  };

  const out = new Map<string, Point>();
  const root = groupBlock(roots);
  if (root) root.place(-root.w / 2, -root.h / 2, out);
  return out;
}

export type LayoutPlan =
  | { name: "preset"; large: true }
  | { name: "cose"; large: false };

export function chooseLayout(leafCount: number, threshold = LARGE_GRAPH_THRESHOLD): LayoutPlan {
  return leafCount > threshold ? { name: "preset", large: true } : { name: "cose", large: false };
}

/** Cytoscape layout options for the plan. Initial positions always come from `folderLayout`. */
export function layoutOptions(plan: LayoutPlan): Record<string, unknown> {
  if (plan.name === "preset") return { name: "preset", fit: true, padding: 30, animate: false };
  return {
    name: "cose",
    animate: false,
    randomize: false,
    fit: true,
    padding: 30,
    nodeDimensionsIncludeLabels: true,
    numIter: 800,
    idealEdgeLength: () => 70,
    nodeRepulsion: () => 9000,
    nestingFactor: 1.1,
    componentSpacing: 60,
  };
}

/** Renderer options passed at Cytoscape construction. Large graphs trade fidelity for speed. */
export function rendererOptions(large: boolean) {
  return large
    ? { textureOnViewport: true, hideEdgesOnViewport: true, pixelRatio: 1, motionBlur: false, minZoom: 0.02, maxZoom: 4 }
    : { textureOnViewport: false, hideEdgesOnViewport: false, pixelRatio: "auto" as const, motionBlur: false, minZoom: 0.05, maxZoom: 4 };
}

/** Attaches folderLayout positions to the node elements (mutates and returns them). */
export function withPositions(elements: CyElements): CyElements {
  const pos = folderLayout(elements);
  for (const n of elements.nodes) {
    const p = pos.get(n.data.id);
    if (p) n.position = p;
  }
  return elements;
}
