// Pure conversion of a contract GraphResponse into Cytoscape element definitions.
import type { Confidence, EdgeKind, GraphResponse, NodeFlag } from "../api/types";
import { langInfo } from "../lib/languages";

export interface GraphFilters {
  /** Languages to show; `null` = all. */
  languages: string[] | null;
  edgeKinds: EdgeKind[];
  confidence: Confidence[];
  showExternal: boolean;
}

export const DEFAULT_FILTERS: GraphFilters = {
  languages: null,
  edgeKinds: ["imports", "calls", "extends", "contains"],
  confidence: ["parsed", "heuristic"],
  showExternal: false,
};

export interface CyNodeData {
  id: string;
  label: string;
  kind: string;
  parent?: string;
  path: string;
  language: string;
  color: string;
  lines: number;
  fanIn: number;
  fanOut: number;
  flags: string;
}

export interface CyEdgeData {
  id: string;
  source: string;
  target: string;
  kind: EdgeKind;
  confidence: Confidence;
  weight: number;
  detail: string;
}

export interface CyNodeElement {
  group: "nodes";
  data: CyNodeData;
  classes: string;
  position?: { x: number; y: number };
}

export interface CyEdgeElement {
  group: "edges";
  data: CyEdgeData;
  classes: string;
}

export interface CyElements {
  nodes: CyNodeElement[];
  edges: CyEdgeElement[];
  /** Number of non-compound (leaf) nodes. */
  leafCount: number;
}

const FLAG_CLASS: Record<NodeFlag, string> = {
  entry_point: "entry",
  in_cycle: "cycle",
  unused: "unused",
  has_secrets: "secrets",
  generated: "generated",
  parse_errors: "errors",
};

export function toCyElements(graph: GraphResponse, filters: GraphFilters = DEFAULT_FILTERS): CyElements {
  const langs = filters.languages ? new Set(filters.languages) : null;
  const byId = new Map(graph.nodes.map((n) => [n.id, n]));
  const kept = new Set<string>();

  // 1. leaves (non-directory nodes) that pass the filters
  for (const n of graph.nodes) {
    if (n.kind === "directory") continue;
    if (n.kind === "module") {
      if (!filters.showExternal) continue;
      if (langs && n.language && !langs.has(n.language)) continue;
      kept.add(n.id);
      continue;
    }
    if (langs && (!n.language || !langs.has(n.language))) continue;
    kept.add(n.id);
  }
  // 2. directories (and any other ancestors present in the response) that contain a kept node
  for (const id of [...kept]) {
    let p = byId.get(id)?.parent ?? null;
    while (p && byId.has(p) && !kept.has(p)) {
      kept.add(p);
      p = byId.get(p)!.parent;
    }
  }

  const hasChild = new Set<string>();
  for (const id of kept) {
    const p = byId.get(id)!.parent;
    if (p && kept.has(p)) hasChild.add(p);
  }

  const nodes: CyNodeElement[] = [];
  let leafCount = 0;
  for (const n of graph.nodes) {
    if (!kept.has(n.id)) continue;
    const parent = n.parent && kept.has(n.parent) ? n.parent : undefined;
    const compound = hasChild.has(n.id);
    if (!compound) leafCount++;
    const classes: string[] = [n.kind];
    if (compound) classes.push("compound");
    if (n.kind === "module" && n.attrs.external) classes.push("external");
    for (const f of n.flags) if (FLAG_CLASS[f]) classes.push(FLAG_CLASS[f]);
    const data: CyNodeData = {
      id: n.id,
      label: n.label,
      kind: n.kind,
      path: n.path ?? n.label,
      language: n.language ?? "",
      color: langInfo(n.language).color,
      lines: n.attrs.lines ?? 0,
      fanIn: n.metrics?.fan_in ?? 0,
      fanOut: n.metrics?.fan_out ?? 0,
      flags: n.flags.join(" "),
    };
    if (parent) data.parent = parent;
    nodes.push({ group: "nodes", data, classes: classes.join(" ") });
  }

  const kinds = new Set(filters.edgeKinds);
  const conf = new Set(filters.confidence);
  const edges: CyEdgeElement[] = [];
  for (const e of graph.edges) {
    if (!kinds.has(e.kind) || !conf.has(e.confidence)) continue;
    if (!kept.has(e.source) || !kept.has(e.target)) continue;
    // `contains` between a compound parent and its child is already expressed by nesting
    if (e.kind === "contains" && byId.get(e.target)?.parent === e.source) continue;
    edges.push({
      group: "edges",
      data: { id: e.id, source: e.source, target: e.target, kind: e.kind, confidence: e.confidence, weight: e.weight, detail: e.detail ?? "" },
      classes: `${e.kind} ${e.confidence}`,
    });
  }
  return { nodes, edges, leafCount };
}

/** Languages present among non-directory nodes, sorted. */
export function graphLanguages(graph: GraphResponse): string[] {
  const s = new Set<string>();
  for (const n of graph.nodes) if (n.kind !== "directory" && n.kind !== "module" && n.language) s.add(n.language);
  return [...s].sort();
}
