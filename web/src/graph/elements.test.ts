import type { GraphResponse } from "../api/types";
import { MockApi } from "../mocks/mockApi";
import { DEFAULT_FILTERS, graphLanguages, toCyElements } from "./elements";

async function sampleGraph(params = {}) {
  return new MockApi().getGraph(1, { include_directories: true, ...params });
}

describe("toCyElements", () => {
  it("nests files inside directory compound parents", async () => {
    const g = await sampleGraph();
    const els = toCyElements(g, DEFAULT_FILTERS);
    const main = els.nodes.find((n) => n.data.id === "file:src/app/main.py")!;
    expect(main.data.parent).toBe("dir:src/app");
    const dir = els.nodes.find((n) => n.data.id === "dir:src/app")!;
    expect(dir.classes).toContain("compound");
    expect(dir.data.parent).toBe("dir:src");
    // leaves exclude compound directories
    expect(els.leafCount).toBe(els.nodes.filter((n) => !n.classes.includes("compound")).length);
  });

  it("marks heuristic edges (dashed) and parsed edges (solid) by class", async () => {
    const els = toCyElements(await sampleGraph(), DEFAULT_FILTERS);
    const heuristic = els.edges.find((e) => e.data.source === "file:src/app/services/auth.py" && e.data.target === "file:src/app/utils.py")!;
    expect(heuristic.data.confidence).toBe("heuristic");
    expect(heuristic.classes.split(" ")).toContain("heuristic");
    const parsed = els.edges.find((e) => e.data.source === "file:src/app/main.py" && e.data.target === "file:src/app/models.py")!;
    expect(parsed.classes.split(" ")).toEqual(["imports", "parsed"]);
  });

  it("filters by confidence and language and drops empty directories", async () => {
    const g = await sampleGraph();
    const onlyParsed = toCyElements(g, { ...DEFAULT_FILTERS, confidence: ["parsed"] });
    expect(onlyParsed.edges.every((e) => e.data.confidence === "parsed")).toBe(true);
    const ts = toCyElements(g, { ...DEFAULT_FILTERS, languages: ["typescript"] });
    expect(ts.nodes.some((n) => n.data.id === "file:src/app/main.py")).toBe(false);
    expect(ts.nodes.some((n) => n.data.id === "dir:src/app")).toBe(false);
    expect(ts.nodes.some((n) => n.data.id === "file:web/api.ts")).toBe(true);
    expect(ts.nodes.some((n) => n.data.id === "dir:web")).toBe(true);
  });

  it("shows external modules only when enabled", async () => {
    const g = await sampleGraph({ include_external: true });
    expect(toCyElements(g, DEFAULT_FILTERS).nodes.some((n) => n.data.kind === "module")).toBe(false);
    const withExt = toCyElements(g, { ...DEFAULT_FILTERS, showExternal: true });
    const req = withExt.nodes.find((n) => n.data.id === "mod:python:requests")!;
    expect(req.classes).toContain("external");
    expect(withExt.edges.some((e) => e.data.target === "mod:python:requests")).toBe(true);
  });

  it("drops edges whose endpoints are missing and contains edges already expressed by nesting", () => {
    const g: GraphResponse = {
      level: "symbol",
      truncated: false,
      total_nodes: 3,
      total_edges: 3,
      nodes: [
        { id: "file:a.py", kind: "file", label: "a.py", path: "a.py", language: "python", parent: "dir:.", attrs: {}, metrics: null, flags: ["entry_point", "in_cycle"] },
        { id: "sym:a.py#A@1", kind: "symbol", label: "A", path: "a.py", language: "python", parent: "file:a.py", attrs: {}, metrics: null, flags: [] },
        { id: "sym:a.py#B@5", kind: "symbol", label: "B", path: "a.py", language: "python", parent: "file:a.py", attrs: {}, metrics: null, flags: [] },
      ],
      edges: [
        { id: "e:1", source: "file:a.py", target: "sym:a.py#A@1", kind: "contains", confidence: "parsed", evidence: { file: "a.py", start_line: 1, end_line: 3 }, detail: null, weight: 1 },
        { id: "e:2", source: "sym:a.py#B@5", target: "sym:a.py#A@1", kind: "calls", confidence: "heuristic", evidence: { file: "a.py", start_line: 6, end_line: 6 }, detail: null, weight: 1 },
        { id: "e:3", source: "sym:a.py#B@5", target: "sym:x#gone@1", kind: "calls", confidence: "heuristic", evidence: { file: "a.py", start_line: 7, end_line: 7 }, detail: null, weight: 1 },
      ],
    };
    const els = toCyElements(g, DEFAULT_FILTERS);
    expect(els.edges.map((e) => e.data.id)).toEqual(["e:2"]);
    const file = els.nodes.find((n) => n.data.id === "file:a.py")!;
    expect(file.data.parent).toBeUndefined(); // dir:. not in the response
    expect(file.classes).toContain("compound");
    expect(file.classes).toContain("entry");
    expect(file.classes).toContain("cycle");
    expect(els.nodes.find((n) => n.data.id === "sym:a.py#A@1")!.data.parent).toBe("file:a.py");
  });

  it("lists languages present in the graph", async () => {
    expect(graphLanguages(await sampleGraph())).toEqual(["python", "shell", "typescript"]);
  });
});
