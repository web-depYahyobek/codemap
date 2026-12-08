// Contract-shape tests: every mock response carries exactly the fields of docs/api-contract.md
// (mirrored in web/src/api/types.ts), with the right primitive types.
import { describe, expect, it } from "vitest";
import { MockApi } from "../../web/src/mocks/mockApi";
import { checkEdge, checkNode, checkShape } from "./shapes";

const api = new MockApi();

describe("mock API matches the REST contract", () => {
  it("health and projects", async () => {
    checkShape(await api.health(), { status: "string", version: "string", schema_version: "number", db_path: "string" }, "health");
    const { projects } = await api.listProjects();
    expect(projects.length).toBeGreaterThanOrEqual(2);
    for (const p of projects) checkShape(p, { id: "number", name: "string", root_path: "string", languages: "array", last_scanned_at: "string|null", files: "number", symbols: "number" }, "project");
  });

  it("overview", async () => {
    const o = await api.getOverview(1);
    checkShape(o, { project: "object", counts: "object", languages: "array", entry_points: "array", health: "object", last_scan: "object|null" }, "overview");
    checkShape(o.project, { id: "number", name: "string", root_path: "string", created_at: "string", last_scanned_at: "string|null" }, "overview.project");
    checkShape(o.counts, { files: "number", parsed_files: "number", directories: "number", symbols: "number", edges: "number", external_modules: "number", lines: "number" }, "counts");
    for (const l of o.languages) {
      checkShape(l, { language: "string", files: "number", lines: "number", symbols: "number", imports: "number", parse_errors: "number", coverage: "string" }, "language");
      expect(["parsed", "partial", "unsupported"]).toContain(l.coverage);
    }
    for (const e of o.entry_points) checkShape(e, { id: "string", path: "string", reason: "string" }, "entry_point");
    checkShape(o.health, { cycles: "number", unused_files: "number", secrets: "number", parse_error_files: "number", largest_files: "array", top_fan_in: "array" }, "health");
    for (const f of o.health.largest_files) checkShape(f, { id: "string", path: "string", lines: "number" }, "largest");
    for (const f of o.health.top_fan_in) checkShape(f, { id: "string", path: "string", fan_in: "number" }, "top_fan_in");
    expect(o.health.cycles).toBe(1);
    expect(o.health.secrets).toBe(1);
  });

  it("tree: directories first, then files, sorted case-insensitively", async () => {
    const t = await api.getTree(1);
    checkShape(t, { name: "string", path: "string", type: "string", id: "string", children: "array" }, "tree");
    expect(t.id).toBe("dir:.");
    const walk = (d: typeof t) => {
      let seenFile = false;
      for (const c of d.children) {
        if (c.type === "directory") {
          expect(seenFile).toBe(false);
          checkShape(c, { name: "string", path: "string", type: "string", id: "string", children: "array" }, "tree.dir");
          walk(c);
        } else {
          seenFile = true;
          checkShape(c, { name: "string", path: "string", type: "string", id: "string", language: "string|null", lines: "number", size_bytes: "number", symbols: "number", imports: "number", status: "string", flags: "array" }, "tree.file");
        }
      }
    };
    walk(t);
  });

  it("graph (file and symbol levels)", async () => {
    for (const level of ["file", "symbol"] as const) {
      const g = await api.getGraph(1, { level, include_external: true });
      checkShape(g, { level: "string", nodes: "array", edges: "array", truncated: "boolean", total_nodes: "number", total_edges: "number" }, "graph");
      const ids = new Set(g.nodes.map((n) => n.id));
      g.nodes.forEach((n, i) => checkNode(n, `graph.nodes[${i}]`));
      g.edges.forEach((e, i) => {
        checkEdge(e, `graph.edges[${i}]`);
        expect(ids.has(e.source) && ids.has(e.target)).toBe(true);
      });
      if (level === "file") expect(g.edges.every((e) => e.kind === "imports")).toBe(true);
    }
  });

  it("node detail, dependencies, source", async () => {
    const d = await api.getNode(1, "file:src/app/models.py");
    checkShape(d, { node: "object", symbols: "array", imports: "array", incoming: "array", outgoing: "array", findings: "array" }, "node");
    checkNode(d.node, "node.node");
    d.symbols.forEach((s) => checkNode(s, "node.symbol"));
    for (const imp of d.imports) checkShape(imp, { module: "string", line: "number", kind: "string", names: "array", resolved: "string|null", confidence: "string" }, "import");
    for (const x of [...d.incoming, ...d.outgoing]) {
      checkShape(x, { edge: "object", node: "object" }, "edge+node");
      checkEdge(x.edge, "incoming.edge");
      checkNode(x.node, "incoming.node");
    }
    expect(d.node.metrics!.fan_in).toBe(d.incoming.filter((x) => x.edge.kind === "imports" && x.node.kind === "file").length);

    const deps = await api.getDependencies(1, "file:src/app/models.py", "in", 2);
    checkShape(deps, { root: "string", direction: "string", depth: "number", nodes: "array", edges: "array" }, "deps");
    for (const n of deps.nodes) {
      checkShape(n, { node: "object", distance: "number" }, "deps.node");
      expect(n.distance).toBeGreaterThanOrEqual(1);
      expect(n.distance).toBeLessThanOrEqual(2);
    }

    const src = await api.getSource(1, "config/settings.py");
    checkShape(src, { path: "string", language: "string|null", lines: "number", content: "string", redacted_lines: "array", truncated: "boolean" }, "source");
    expect(src.redacted_lines).toEqual([12]);
    expect(src.content.split("\n")[11]).toBe("[secret redacted by CODEMAP]");
  });

  it("search, metrics, findings", async () => {
    const s = await api.search(1, { q: "user" });
    checkShape(s, { query: "string", total: "number", results: "array" }, "search");
    for (const r of s.results) {
      checkShape(r, { type: "string", id: "string", label: "string", path: "string", language: "string|null", line: "number|null", symbol_kind: "string|null", context: "string|null" }, "search.result");
      expect(["file", "symbol", "import"]).toContain(r.type);
    }
    const m = await api.getMetrics(1);
    checkShape(m, { files: "array", cycles: "array", entry_points: "array", unused_files: "array" }, "metrics");
    for (const f of m.files) checkShape(f, { id: "string", path: "string", fan_in: "number", fan_out: "number" }, "metrics.file");
    for (let i = 1; i < m.files.length; i++) expect(m.files[i - 1].fan_in).toBeGreaterThanOrEqual(m.files[i].fan_in);
    expect(m.cycles[0].nodes.sort()).toEqual(["file:src/a.py", "file:src/b.py"]);
    for (const u of m.unused_files) checkShape(u, { id: "string", path: "string", reason: "string" }, "unused");
    expect(m.unused_files.map((u) => u.path)).toContain("src/app/old.py");
    const f = await api.getFindings(1);
    for (const x of f.findings) {
      checkShape(x, { id: "number", category: "string", kind: "string", severity_hint: "string", path: "string", line: "number|null", description: "string", confidence: "string" }, "finding");
    }
  });

  it("scans: start, progress, completion summary", async () => {
    let now = 1000;
    const a = new MockApi({ now: () => now, scanDuration: 100 });
    const start = await a.startScan({ path: "/home/me/code/python-app" });
    checkShape(start, { scan_id: "number", project_id: "number", status: "string" }, "scan start");
    expect(start).toMatchObject({ project_id: 1, status: "running" });
    await expect(a.startScan({ path: "/home/me/code/python-app" })).rejects.toMatchObject({ status: 409 });
    now = 1050;
    const running = await a.getScan(start.scan_id);
    checkShape(running, { scan_id: "number", project_id: "number", status: "string", started_at: "string", completed_at: "string|null", progress: "object", summary: "object|null", error: "string|null" }, "scan");
    expect(running.summary).toBeNull();
    now = 2000;
    const done = await a.getScan(start.scan_id);
    expect(done.status).toBe("completed");
    expect(done.progress.phase).toBe("done");
    checkShape(done.summary, {
      scan_id: "number", project_id: "number", status: "string", root_path: "string", full_rescan: "boolean",
      files_total: "number", files_parsed: "number", files_changed: "number", files_unchanged: "number", files_removed: "number",
      files_skipped: "number", files_unsupported: "number", directories: "number", symbols: "number", imports: "number", edges: "number",
      languages: "object", secrets_found: "number", cycles: "number", duration_ms: "number", warnings: "array",
    }, "summary");
    // scanning an unknown folder creates a new project
    const other = await a.startScan({ path: "D:\\code\\new-app" });
    expect(other.project_id).toBe(3);
    expect((await a.listProjects()).projects.map((p) => p.name)).toContain("new-app");
  });
});
