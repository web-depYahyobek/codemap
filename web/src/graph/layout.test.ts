import cytoscape from "cytoscape";
import { generateGraph } from "../mocks/generator";
import { MockApi } from "../mocks/mockApi";
import { DEFAULT_FILTERS, toCyElements } from "./elements";
import { chooseLayout, folderLayout, LARGE_GRAPH_THRESHOLD, layoutOptions, rendererOptions, withPositions } from "./layout";
import { minimapTransform, panToCenter, stepIndex, toMinimap, toModel } from "./minimap";
import { orderedNeighbours } from "./neighbours";

describe("layout choice", () => {
  it("uses force-directed layout only for small graphs", () => {
    expect(chooseLayout(50)).toEqual({ name: "cose", large: false });
    expect(chooseLayout(LARGE_GRAPH_THRESHOLD)).toEqual({ name: "cose", large: false });
    expect(chooseLayout(LARGE_GRAPH_THRESHOLD + 1)).toEqual({ name: "preset", large: true });
    expect(layoutOptions(chooseLayout(1500))).toMatchObject({ name: "preset", animate: false });
    expect(layoutOptions(chooseLayout(10))).toMatchObject({ name: "cose", animate: false });
  });

  it("uses cheap renderer settings for large graphs", () => {
    expect(rendererOptions(true)).toMatchObject({ textureOnViewport: true, hideEdgesOnViewport: true, pixelRatio: 1 });
    expect(rendererOptions(false).textureOnViewport).toBe(false);
  });

  it("selects the fast preset layout for a 1500-file graph", () => {
    const els = toCyElements(generateGraph(1500), DEFAULT_FILTERS);
    expect(els.leafCount).toBe(1500);
    expect(chooseLayout(els.leafCount).name).toBe("preset");
  });
});

describe("folderLayout", () => {
  it("positions every leaf and keeps sibling directories from overlapping", () => {
    const els = withPositions(toCyElements(generateGraph(600), DEFAULT_FILTERS));
    const leaves = els.nodes.filter((n) => !n.classes.includes("compound"));
    expect(leaves.every((n) => n.position && Number.isFinite(n.position.x))).toBe(true);

    // bounding box of each top-level package from its descendants
    const parentOf = new Map(els.nodes.map((n) => [n.data.id, n.data.parent]));
    const topOf = (id: string) => {
      let cur = id;
      while (parentOf.get(cur) && parentOf.get(cur) !== "dir:.") cur = parentOf.get(cur)!;
      return cur;
    };
    const boxes = new Map<string, { x1: number; y1: number; x2: number; y2: number }>();
    for (const n of leaves) {
      const t = topOf(n.data.id);
      const b = boxes.get(t) ?? { x1: Infinity, y1: Infinity, x2: -Infinity, y2: -Infinity };
      b.x1 = Math.min(b.x1, n.position!.x);
      b.y1 = Math.min(b.y1, n.position!.y);
      b.x2 = Math.max(b.x2, n.position!.x);
      b.y2 = Math.max(b.y2, n.position!.y);
      boxes.set(t, b);
    }
    const list = [...boxes.values()];
    expect(list.length).toBe(10);
    for (let i = 0; i < list.length; i++) {
      for (let j = i + 1; j < list.length; j++) {
        const a = list[i];
        const b = list[j];
        const overlap = a.x1 <= b.x2 && b.x1 <= a.x2 && a.y1 <= b.y2 && b.y1 <= a.y2;
        expect(overlap).toBe(false);
      }
    }
  });

  it("is deterministic", () => {
    const g = generateGraph(200);
    const a = folderLayout(toCyElements(g, DEFAULT_FILTERS));
    const b = folderLayout(toCyElements(g, DEFAULT_FILTERS));
    expect([...a.entries()]).toEqual([...b.entries()]);
  });

  it("loads into a headless Cytoscape instance with preset positions", async () => {
    const g = await new MockApi().getGraph(1, {});
    const els = withPositions(toCyElements(g, DEFAULT_FILTERS));
    const cy = cytoscape({ headless: true, elements: [...els.nodes, ...els.edges] as unknown as cytoscape.ElementDefinition[] });
    expect(cy.nodes().length).toBe(els.nodes.length);
    expect(cy.getElementById("file:src/app/main.py").parent().map((p) => p.id())).toEqual(["dir:src/app"]);
    expect(cy.getElementById("dir:src/app").isParent()).toBe(true);
    cy.destroy();
  });
});

describe("minimap math and neighbour stepping", () => {
  it("maps model coordinates to minimap pixels and back", () => {
    const t = minimapTransform({ x1: -500, y1: -200, x2: 500, y2: 200 }, 200, 132);
    const m = toMinimap(t, { x: 120, y: -40 });
    const back = toModel(t, m);
    expect(back.x).toBeCloseTo(120);
    expect(back.y).toBeCloseTo(-40);
    expect(toMinimap(t, { x: 0, y: 0 })).toEqual({ x: 100, y: 66 });
    expect(panToCenter({ x: 10, y: 20 }, 2, 400, 300)).toEqual({ x: 180, y: 110 });
  });

  it("wraps neighbour indices", () => {
    expect(stepIndex(3, -1, 1)).toBe(0);
    expect(stepIndex(3, -1, -1)).toBe(2);
    expect(stepIndex(3, 2, 1)).toBe(0);
    expect(stepIndex(3, 0, -1)).toBe(2);
    expect(stepIndex(0, -1, 1)).toBe(-1);
  });

  it("orders outgoing neighbours before incoming ones", async () => {
    const els = toCyElements(await new MockApi().getGraph(1, {}), DEFAULT_FILTERS);
    const nb = orderedNeighbours(els, "file:src/app/users.py");
    expect(nb.filter((n) => n.direction === "out").map((n) => n.label)).toEqual(["db.py", "models.py"]);
    expect(nb.filter((n) => n.direction === "in").map((n) => n.label)).toEqual(["auth.py", "main.py"]);
    expect(nb[0].direction).toBe("out");
  });
});

describe("stylesheet", () => {
  it("contains only properties Cytoscape accepts", async () => {
    const { buildStylesheet } = await import("./style");
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    const error = vi.spyOn(console, "error").mockImplementation(() => {});
    for (const large of [false, true]) {
      const g = await new MockApi().getGraph(1, { include_external: true });
      const els = withPositions(toCyElements(g, { ...DEFAULT_FILTERS, showExternal: true }));
      const cy = cytoscape({
        headless: true,
        styleEnabled: true,
        style: buildStylesheet(large) as unknown as cytoscape.StylesheetJson,
        elements: [...els.nodes, ...els.edges] as unknown as cytoscape.ElementDefinition[],
      });
      cy.getElementById("file:src/app/main.py").addClass("selected cursor impact faded");
      cy.edges().addClass("hl-in hl-out");
      expect(cy.getElementById("file:src/app/main.py").style("border-width")).toBe("3px");
      cy.destroy();
    }
    expect(warn.mock.calls.map((c) => String(c[0]))).toEqual([]);
    expect(error).not.toHaveBeenCalled();
    warn.mockRestore();
    error.mockRestore();
  });
});
