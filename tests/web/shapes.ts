// Shared contract-shape assertions (docs/api-contract.md).
import { expect } from "vitest";
import type { GraphEdge, GraphNode } from "../../web/src/api/types";

export type Spec = Record<string, string>; // field -> "string" | "number" | "boolean" | "array" | "object" | "string|null" ...

export function checkShape(obj: unknown, spec: Spec, where: string) {
  expect(obj, where).toBeTypeOf("object");
  const o = obj as Record<string, unknown>;
  expect(Object.keys(o).sort(), `${where} keys`).toEqual(Object.keys(spec).sort());
  for (const [key, types] of Object.entries(spec)) {
    const v = o[key];
    const actual = v === null ? "null" : Array.isArray(v) ? "array" : typeof v;
    expect(types.split("|"), `${where}.${key} is ${actual}`).toContain(actual);
  }
}

export const NODE: Spec = { id: "string", kind: "string", label: "string", path: "string|null", language: "string|null", parent: "string|null", attrs: "object", metrics: "object|null", flags: "array" };
export const EDGE: Spec = { id: "string", source: "string", target: "string", kind: "string", confidence: "string", evidence: "object", detail: "string|null", weight: "number" };
const EVIDENCE: Spec = { file: "string", start_line: "number|null", end_line: "number|null" };
const NODE_KINDS = ["directory", "file", "symbol", "module"];
const EDGE_KINDS = ["imports", "calls", "contains", "extends"];
const FLAGS = ["entry_point", "unused", "in_cycle", "has_secrets", "generated", "parse_errors"];

export function checkNode(n: GraphNode, where: string) {
  checkShape(n, NODE, where);
  expect(NODE_KINDS).toContain(n.kind);
  for (const f of n.flags) expect(FLAGS).toContain(f);
  const prefix = { directory: "dir:", file: "file:", symbol: "sym:", module: "mod:" }[n.kind];
  expect(n.id.startsWith(prefix)).toBe(true);
  if (n.kind === "file") checkShape(n.metrics, { fan_in: "number", fan_out: "number" }, `${where}.metrics`);
  if (n.kind === "symbol") {
    expect(n.id).toMatch(/^sym:[^#]+#[^@]+@\d+$/);
    for (const k of ["symbol_kind", "qualified_name", "start_line", "end_line"]) expect(n.attrs).toHaveProperty(k);
  }
  if (n.kind === "module") expect(n.attrs).toHaveProperty("external");
}

export function checkEdge(e: GraphEdge, where: string) {
  checkShape(e, EDGE, where);
  checkShape(e.evidence, EVIDENCE, `${where}.evidence`);
  expect(EDGE_KINDS).toContain(e.kind);
  expect(["parsed", "heuristic"]).toContain(e.confidence);
  if (e.kind === "calls") expect(e.confidence).toBe("heuristic");
}

