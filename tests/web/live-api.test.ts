// Optional: checks the typed HTTP client against a running backend.
// Run with e.g. `CODEMAP_API_URL=http://127.0.0.1:8000/api npm test` after `codemap scan <dir>`
// and `codemap serve`. Skipped when CODEMAP_API_URL is not set.
import { describe, expect, it } from "vitest";
import { HttpApi } from "../../web/src/api/client";
import type { TreeEntry } from "../../web/src/api/types";
import { checkEdge, checkNode, checkShape } from "./shapes";

const base = process.env.CODEMAP_API_URL;
const api = new HttpApi(base ?? "http://127.0.0.1:8000/api", (input, init) => fetch(input, init));

describe.skipIf(!base)("live API matches the contract", () => {
  async function firstProject() {
    const { projects } = await api.listProjects();
    expect(projects.length).toBeGreaterThan(0);
    return projects[0];
  }

  it("health + projects + overview", async () => {
    checkShape(await api.health(), { status: "string", version: "string", schema_version: "number", db_path: "string" }, "health");
    const p = await firstProject();
    checkShape(p, { id: "number", name: "string", root_path: "string", languages: "array", last_scanned_at: "string|null", files: "number", symbols: "number" }, "project");
    const o = await api.getOverview(p.id);
    checkShape(o, { project: "object", counts: "object", languages: "array", entry_points: "array", health: "object", last_scan: "object|null" }, "overview");
    checkShape(o.counts, { files: "number", parsed_files: "number", directories: "number", symbols: "number", edges: "number", external_modules: "number", lines: "number" }, "counts");
    checkShape(o.health, { cycles: "number", unused_files: "number", secrets: "number", parse_error_files: "number", largest_files: "array", top_fan_in: "array" }, "health");
    for (const l of o.languages) checkShape(l, { language: "string", files: "number", lines: "number", symbols: "number", imports: "number", parse_errors: "number", coverage: "string" }, "language");
  });

  it("tree, graph, node, dependencies, source", async () => {
    const p = await firstProject();
    const tree = await api.getTree(p.id);
    checkShape(tree, { name: "string", path: "string", type: "string", id: "string", children: "array" }, "tree");
    const files: string[] = [];
    const walk = (c: TreeEntry) => {
      if (c.type === "directory") c.children.forEach(walk);
      else {
        checkShape(c, { name: "string", path: "string", type: "string", id: "string", language: "string|null", lines: "number", size_bytes: "number", symbols: "number", imports: "number", status: "string", flags: "array" }, `tree:${c.path}`);
        files.push(c.path);
      }
    };
    walk(tree);

    for (const level of ["file", "symbol"] as const) {
      const g = await api.getGraph(p.id, { level, include_external: true });
      checkShape(g, { level: "string", nodes: "array", edges: "array", truncated: "boolean", total_nodes: "number", total_edges: "number" }, "graph");
      const ids = new Set(g.nodes.map((n) => n.id));
      g.nodes.forEach((n) => checkNode(n, `graph:${n.id}`));
      g.edges.forEach((e) => {
        checkEdge(e, `graph:${e.id}`);
        expect(ids.has(e.source) && ids.has(e.target), `${e.id} endpoints`).toBe(true);
      });
    }

    const metrics = await api.getMetrics(p.id);
    checkShape(metrics, { files: "array", cycles: "array", entry_points: "array", unused_files: "array" }, "metrics");
    const target = metrics.files[0];
    const d = await api.getNode(p.id, target.id);
    checkShape(d, { node: "object", symbols: "array", imports: "array", incoming: "array", outgoing: "array", findings: "array" }, "node");
    checkNode(d.node, "node.node");
    for (const imp of d.imports) checkShape(imp, { module: "string", line: "number", kind: "string", names: "array", resolved: "string|null", confidence: "string" }, "import");
    for (const x of [...d.incoming, ...d.outgoing]) {
      checkEdge(x.edge, "edge");
      checkNode(x.node, "edge.node");
    }
    const deps = await api.getDependencies(p.id, target.id, "in", 2);
    checkShape(deps, { root: "string", direction: "string", depth: "number", nodes: "array", edges: "array" }, "deps");
    for (const n of deps.nodes) checkShape(n, { node: "object", distance: "number" }, "deps.node");

    const src = await api.getSource(p.id, files[0]);
    checkShape(src, { path: "string", language: "string|null", lines: "number", content: "string", redacted_lines: "array", truncated: "boolean" }, "source");
  });

  it("search + findings (never secret values)", async () => {
    const p = await firstProject();
    const s = await api.search(p.id, { q: "a", kind: ["file", "symbol", "import"], limit: 20 });
    checkShape(s, { query: "string", total: "number", results: "array" }, "search");
    for (const r of s.results) checkShape(r, { type: "string", id: "string", label: "string", path: "string", language: "string|null", line: "number|null", symbol_kind: "string|null", context: "string|null" }, "search.result");
    const f = await api.getFindings(p.id);
    for (const x of f.findings) checkShape(x, { id: "number", category: "string", kind: "string", severity_hint: "string", path: "string", line: "number|null", description: "string", confidence: "string" }, "finding");
  });

  it("scan lifecycle", async () => {
    const p = await firstProject();
    const start = await api.startScan({ path: p.root_path });
    checkShape(start, { scan_id: "number", project_id: "number", status: "string" }, "scan start");
    let status = await api.getScan(start.scan_id);
    for (let i = 0; i < 100 && status.status === "running"; i++) {
      checkShape(status.progress, { phase: "string", done: "number", total: "number" }, "progress");
      await new Promise((r) => setTimeout(r, 100));
      status = await api.getScan(start.scan_id);
    }
    checkShape(status, { scan_id: "number", project_id: "number", status: "string", started_at: "string", completed_at: "string|null", progress: "object", summary: "object|null", error: "string|null" }, "scan");
    expect(status.status).toBe("completed");
    expect(status.summary).not.toBeNull();
  });
});
