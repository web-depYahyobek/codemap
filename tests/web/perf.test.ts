// Performance guards: a 1500-file project must convert and lay out quickly (no force layout).
import { describe, expect, it } from "vitest";
import { DEFAULT_FILTERS, toCyElements } from "../../web/src/graph/elements";
import { chooseLayout, withPositions } from "../../web/src/graph/layout";
import { generateGraph } from "../../web/src/mocks/generator";
import { MockApi } from "../../web/src/mocks/mockApi";

describe("large graph performance", () => {
  it("converts a 1500-node synthetic graph to Cytoscape elements quickly", () => {
    const graph = generateGraph(1500);
    const t0 = performance.now();
    const els = toCyElements(graph, DEFAULT_FILTERS);
    const t1 = performance.now();
    withPositions(els);
    const t2 = performance.now();
    expect(els.leafCount).toBe(1500);
    expect(els.edges.length).toBeGreaterThan(1500);
    expect(t1 - t0).toBeLessThan(250);
    expect(t2 - t1).toBeLessThan(250);
    expect(chooseLayout(els.leafCount)).toEqual({ name: "preset", large: true });
  });

  it("serves the 1500-file mock project (dataset build + graph + tree) fast", async () => {
    const api = new MockApi();
    const t0 = performance.now();
    const graph = await api.getGraph(2, {});
    const tree = await api.getTree(2);
    const els = withPositions(toCyElements(graph, DEFAULT_FILTERS));
    const elapsed = performance.now() - t0;
    expect(graph.nodes.filter((n) => n.kind === "file")).toHaveLength(1500);
    expect(tree.children.length).toBeGreaterThan(0);
    expect(els.nodes.every((n) => n.classes.includes("compound") || n.position)).toBe(true);
    expect(elapsed).toBeLessThan(2000);
  });

  it("truncates the symbol-level graph at the node limit", async () => {
    const g = await new MockApi().getGraph(2, { level: "symbol" });
    expect(g.nodes.length).toBe(5000);
    expect(g.truncated).toBe(true);
    expect(g.total_nodes).toBeGreaterThan(5000);
  });
});
