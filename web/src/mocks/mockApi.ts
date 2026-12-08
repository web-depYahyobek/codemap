// In-memory implementation of the REST contract, used when the backend is unreachable or `?mock=1`.
import { ApiError, type CodemapApi } from "../api/client";
import type {
  DependenciesResponse,
  Direction,
  EdgeKind,
  EdgeWithNode,
  FindingsResponse,
  GraphEdge,
  GraphNode,
  GraphParams,
  GraphResponse,
  Health,
  MetricsResponse,
  NodeDetail,
  Overview,
  ProjectSummary,
  ProjectsResponse,
  ScanPhase,
  ScanRequest,
  ScanStartResponse,
  ScanStatus,
  ScanSummary,
  SearchParams,
  SearchResponse,
  SearchResult,
  SourceResponse,
  TreeDirectory,
  TreeEntry,
} from "../api/types";
import { buildDataset, importText, type MockDataset, type MockFile, type MockProjectSpec } from "./dataset";
import { generateProjectSpec, hashString } from "./generator";
import { SAMPLE_PROJECT } from "./sample";

export const REDACTED_LINE = "[secret redacted by CODEMAP]";

interface MockScan {
  scan_id: number;
  project_id: number;
  started: number;
  startedIso: string;
  duration: number;
}

export interface MockApiOptions {
  /** Artificial latency per call in ms (0 in tests). */
  latency?: number;
  /** Clock used for scan progress. */
  now?: () => number;
  /** Simulated scan duration in ms. */
  scanDuration?: number;
  /** File count of the synthetic large project. */
  largeFiles?: number;
}

export class MockApi implements CodemapApi {
  readonly source = "mock" as const;
  private readonly specs = new Map<number, MockProjectSpec | (() => MockProjectSpec)>();
  private readonly datasets = new Map<number, MockDataset>();
  private readonly scans = new Map<number, MockScan>();
  private scanSeq = 0;
  private readonly latency: number;
  private readonly now: () => number;
  private readonly scanDuration: number;

  constructor(opts: MockApiOptions = {}) {
    this.latency = opts.latency ?? 0;
    this.now = opts.now ?? (() => Date.now());
    this.scanDuration = opts.scanDuration ?? 2400;
    this.specs.set(SAMPLE_PROJECT.id, SAMPLE_PROJECT);
    const largeFiles = opts.largeFiles ?? 1500;
    this.specs.set(2, () => generateProjectSpec({ files: largeFiles, id: 2, seed: 42 }));
  }

  private async respond<T>(fn: () => T): Promise<T> {
    if (this.latency > 0) await new Promise((r) => setTimeout(r, this.latency));
    return fn();
  }

  private spec(id: number): MockProjectSpec {
    const s = this.specs.get(id);
    if (!s) throw new ApiError(404, "Project not found");
    if (typeof s === "function") {
      const built = s();
      this.specs.set(id, built);
      return built;
    }
    return s;
  }

  dataset(projectId: number): MockDataset {
    let ds = this.datasets.get(projectId);
    if (!ds) {
      ds = buildDataset(this.spec(projectId));
      this.datasets.set(projectId, ds);
    }
    return ds;
  }

  health(): Promise<Health> {
    return this.respond(() => ({ status: "ok", version: "0.1.0-mock", schema_version: 1, db_path: "(in-memory mock)" }));
  }

  listProjects(): Promise<ProjectsResponse> {
    return this.respond(() => ({
      projects: [...this.specs.keys()].sort((a, b) => a - b).map((id) => this.projectSummary(id)),
    }));
  }

  private projectSummary(id: number): ProjectSummary {
    const spec = this.spec(id);
    const langs = new Set<string>();
    let symbols = 0;
    for (const f of spec.files) {
      if (f.language && (f.status ?? "parsed") !== "unsupported") langs.add(f.language);
      symbols += f.symbols?.length ?? 0;
    }
    return { id, name: spec.name, root_path: spec.root_path, languages: [...langs].sort(), last_scanned_at: spec.last_scanned_at, files: spec.files.length, symbols };
  }

  startScan(req: ScanRequest): Promise<ScanStartResponse> {
    return this.respond(() => {
      const path = req.path.trim().replace(/\\/g, "/").replace(/\/+$/, "");
      if (!path) throw new ApiError(400, "path is required");
      let projectId: number | undefined;
      for (const id of this.specs.keys()) {
        if (this.spec(id).root_path === path) projectId = id;
      }
      for (const s of this.scans.values()) {
        if (s.project_id === projectId && this.now() - s.started < s.duration) throw new ApiError(409, "A scan for this project is already running");
      }
      if (projectId === undefined) {
        projectId = Math.max(...this.specs.keys()) + 1;
        const name = path.split("/").pop() || "project";
        const id = projectId;
        this.specs.set(id, generateProjectSpec({ files: 60 + (hashString(path) % 200), seed: hashString(path), id, name, root_path: path }));
      }
      this.datasets.delete(projectId);
      const scan: MockScan = { scan_id: ++this.scanSeq, project_id: projectId, started: this.now(), startedIso: new Date(this.now()).toISOString(), duration: this.scanDuration };
      this.scans.set(scan.scan_id, scan);
      return { scan_id: scan.scan_id, project_id: projectId, status: "running" as const };
    });
  }

  getScan(scanId: number): Promise<ScanStatus> {
    return this.respond(() => {
      const scan = this.scans.get(scanId);
      if (!scan) throw new ApiError(404, "Scan not found");
      const spec = this.spec(scan.project_id);
      const total = spec.files.length;
      const frac = Math.min(1, (this.now() - scan.started) / scan.duration);
      if (frac >= 1) {
        return {
          scan_id: scan.scan_id,
          project_id: scan.project_id,
          status: "completed" as const,
          started_at: scan.startedIso,
          completed_at: new Date(scan.started + scan.duration).toISOString(),
          progress: { phase: "done" as const, done: total, total },
          summary: this.summary(scan.project_id, scan.scan_id, scan.duration),
          error: null,
        };
      }
      const phases: ScanPhase[] = ["discover", "parse", "parse", "parse", "resolve", "metrics"];
      const phase = phases[Math.min(phases.length - 1, Math.floor(frac * phases.length))];
      return {
        scan_id: scan.scan_id,
        project_id: scan.project_id,
        status: "running" as const,
        started_at: scan.startedIso,
        completed_at: null,
        progress: { phase, done: Math.floor(frac * total), total },
        summary: null,
        error: null,
      };
    });
  }

  private summary(projectId: number, scanId: number, duration: number): ScanSummary {
    const ds = this.dataset(projectId);
    const languages: ScanSummary["languages"] = {};
    let parsed = 0;
    let unsupported = 0;
    let symbols = 0;
    let imports = 0;
    for (const mf of ds.files.values()) {
      const status = mf.node.attrs.status;
      if (status === "unsupported") {
        unsupported++;
        continue;
      }
      parsed++;
      const lang = mf.spec.language ?? "unknown";
      languages[lang] ??= { files: 0, symbols: 0, imports: 0, parse_errors: 0 };
      languages[lang].files++;
      languages[lang].symbols += mf.symbolIds.length;
      languages[lang].imports += mf.imports.length;
      if (mf.spec.parseErrors) languages[lang].parse_errors++;
      symbols += mf.symbolIds.length;
      imports += mf.imports.length;
    }
    return {
      scan_id: scanId,
      project_id: projectId,
      status: "completed",
      root_path: ds.spec.root_path,
      full_rescan: false,
      files_total: ds.files.size,
      files_parsed: parsed,
      files_changed: parsed,
      files_unchanged: 0,
      files_removed: 0,
      files_skipped: 0,
      files_unsupported: unsupported,
      directories: [...ds.nodes.values()].filter((n) => n.kind === "directory").length,
      symbols,
      imports,
      edges: ds.edges.length,
      languages,
      secrets_found: ds.findings.filter((f) => f.category === "secret").length,
      cycles: ds.cycles.length,
      duration_ms: duration,
      warnings: [],
    };
  }

  getOverview(projectId: number): Promise<Overview> {
    return this.respond(() => {
      const ds = this.dataset(projectId);
      const spec = ds.spec;
      const langMap = new Map<string, Overview["languages"][number]>();
      let lines = 0;
      let parsedFiles = 0;
      let symbols = 0;
      for (const mf of ds.files.values()) {
        const lang = mf.spec.language ?? "unknown";
        const status = mf.node.attrs.status ?? "parsed";
        lines += mf.spec.lines;
        if (status === "parsed") parsedFiles++;
        symbols += mf.symbolIds.length;
        let l = langMap.get(lang);
        if (!l) {
          l = { language: lang, files: 0, lines: 0, symbols: 0, imports: 0, parse_errors: 0, coverage: status === "unsupported" ? "unsupported" : "parsed" };
          langMap.set(lang, l);
        }
        l.files++;
        l.lines += mf.spec.lines;
        l.symbols += mf.symbolIds.length;
        l.imports += mf.imports.length;
        if (mf.spec.parseErrors) {
          l.parse_errors++;
          l.coverage = "partial";
        }
      }
      const fileNodes = [...ds.files.values()].map((f) => f.node);
      return {
        project: { id: spec.id, name: spec.name, root_path: spec.root_path, created_at: spec.created_at, last_scanned_at: spec.last_scanned_at },
        counts: {
          files: ds.files.size,
          parsed_files: parsedFiles,
          directories: [...ds.nodes.values()].filter((n) => n.kind === "directory").length,
          symbols,
          edges: ds.edges.length,
          external_modules: [...ds.nodes.values()].filter((n) => n.kind === "module").length,
          lines,
        },
        languages: [...langMap.values()].sort((a, b) => b.files - a.files || a.language.localeCompare(b.language)),
        entry_points: ds.entryPoints,
        health: {
          cycles: ds.cycles.length,
          unused_files: ds.unused.length,
          secrets: ds.findings.filter((f) => f.category === "secret").length,
          parse_error_files: fileNodes.filter((n) => n.flags.includes("parse_errors")).length,
          largest_files: [...fileNodes]
            .sort((a, b) => (b.attrs.lines ?? 0) - (a.attrs.lines ?? 0) || a.path!.localeCompare(b.path!))
            .slice(0, 5)
            .map((n) => ({ id: n.id, path: n.path!, lines: n.attrs.lines ?? 0 })),
          top_fan_in: [...fileNodes]
            .filter((n) => (n.metrics?.fan_in ?? 0) > 0)
            .sort((a, b) => b.metrics!.fan_in - a.metrics!.fan_in || a.path!.localeCompare(b.path!))
            .slice(0, 5)
            .map((n) => ({ id: n.id, path: n.path!, fan_in: n.metrics!.fan_in })),
        },
        last_scan: this.summary(projectId, 1, 431),
      };
    });
  }

  getTree(projectId: number): Promise<TreeDirectory> {
    return this.respond(() => {
      const ds = this.dataset(projectId);
      const build = (id: string): TreeDirectory => {
        const n = ds.nodes.get(id)!;
        const children = (ds.dirChildren.get(id) ?? []).map((cid): TreeEntry => {
          const c = ds.nodes.get(cid)!;
          if (c.kind === "directory") return build(cid);
          const mf = ds.files.get(cid)!;
          return {
            name: c.label,
            path: c.path!,
            type: "file",
            id: c.id,
            language: c.language,
            lines: c.attrs.lines ?? 0,
            size_bytes: c.attrs.size_bytes ?? 0,
            symbols: c.attrs.symbols ?? 0,
            imports: mf.imports.length,
            status: c.attrs.status ?? "parsed",
            flags: c.flags,
          };
        });
        children.sort((a, b) => (a.type === b.type ? a.name.toLowerCase().localeCompare(b.name.toLowerCase()) : a.type === "directory" ? -1 : 1));
        return { name: n.label, path: n.path ?? ".", type: "directory", id: n.id, children };
      };
      return build("dir:.");
    });
  }

  getGraph(projectId: number, params: GraphParams = {}): Promise<GraphResponse> {
    return this.respond(() => {
      const ds = this.dataset(projectId);
      const level = params.level ?? "file";
      const includeDirs = params.include_directories ?? true;
      const includeExternal = params.include_external ?? false;
      const limit = params.limit ?? 5000;
      const kinds = new Set<EdgeKind>(params.edge_kinds ?? (level === "file" ? ["imports"] : ["contains", "extends", "calls", "imports"]));
      const langs = params.language?.length ? new Set(params.language) : null;
      const prefix = params.path_prefix ?? "";

      const fileOk = (n: GraphNode) => (!langs || (n.language !== null && langs.has(n.language))) && (n.path ?? "").startsWith(prefix);
      const all: GraphNode[] = [];
      if (includeDirs) {
        for (const n of ds.nodes.values()) {
          if (n.kind !== "directory") continue;
          const p = n.path ?? ".";
          if (!prefix || p === "." || p.startsWith(prefix) || prefix.startsWith(p)) all.push(n);
        }
      }
      const files = [...ds.files.values()].map((f) => f.node).filter(fileOk);
      all.push(...files);
      if (level === "symbol") {
        for (const f of files) for (const sid of ds.files.get(f.id)!.symbolIds) all.push(ds.nodes.get(sid)!);
      }
      if (includeExternal) {
        for (const n of ds.nodes.values()) if (n.kind === "module" && (!langs || (n.language && langs.has(n.language)))) all.push(n);
      }
      const nodes = all.slice(0, limit);
      const ids = new Set(nodes.map((n) => n.id));
      const nodeById = new Map(nodes.map((n) => [n.id, n]));
      const edges: GraphEdge[] = [];
      let totalEdges = 0;
      for (const e of ds.edges) {
        if (!kinds.has(e.kind)) continue;
        if (e.kind === "contains" && nodeById.get(e.target)?.parent === e.source) {
          // expressed by `parent`
          continue;
        }
        if (level === "file" && e.kind !== "imports" && e.kind !== "contains") continue;
        totalEdges++;
        if (ids.has(e.source) && ids.has(e.target)) edges.push(e);
      }
      return { level, nodes, edges, truncated: all.length > limit, total_nodes: all.length, total_edges: totalEdges };
    });
  }

  private requireNode(ds: MockDataset, id: string): GraphNode {
    const n = ds.nodes.get(id);
    if (!n) throw new ApiError(404, "Node not found");
    return n;
  }

  getNode(projectId: number, id: string): Promise<NodeDetail> {
    return this.respond(() => {
      const ds = this.dataset(projectId);
      const node = this.requireNode(ds, id);
      const mf = node.kind === "file" ? ds.files.get(id) : undefined;
      const outgoing: EdgeWithNode[] = [];
      for (const e of ds.outEdges.get(id) ?? []) {
        const target = ds.nodes.get(e.target)!;
        if (e.kind === "contains" && !(node.kind === "file" && target.kind === "symbol" && target.parent === id)) continue;
        outgoing.push({ edge: e, node: target });
      }
      const incoming: EdgeWithNode[] = [];
      for (const e of ds.inEdges.get(id) ?? []) {
        if (e.kind === "contains") continue;
        incoming.push({ edge: e, node: ds.nodes.get(e.source)! });
      }
      const filePath = node.kind === "file" ? node.path : null;
      return {
        node,
        symbols: mf ? mf.symbolIds.map((s) => ds.nodes.get(s)!) : [],
        imports: mf ? mf.imports : [],
        incoming,
        outgoing,
        findings: filePath ? ds.findings.filter((f) => f.path === filePath) : [],
      };
    });
  }

  getDependencies(projectId: number, id: string, direction: Direction, depth: number): Promise<DependenciesResponse> {
    return this.respond(() => {
      if (depth < 1 || depth > 10) throw new ApiError(400, "depth must be 1..10");
      const ds = this.dataset(projectId);
      const root = this.requireNode(ds, id);
      const kinds = new Set<EdgeKind>(root.kind === "symbol" ? ["calls", "extends"] : ["imports"]);
      const dist = new Map<string, number>([[id, 0]]);
      const edgeSet = new Map<string, GraphEdge>();
      let frontier = [id];
      for (let d = 1; d <= depth && frontier.length; d++) {
        const next: string[] = [];
        for (const v of frontier) {
          const steps: [GraphEdge, string][] = [];
          if (direction !== "out") for (const e of ds.inEdges.get(v) ?? []) if (kinds.has(e.kind)) steps.push([e, e.source]);
          if (direction !== "in") for (const e of ds.outEdges.get(v) ?? []) if (kinds.has(e.kind)) steps.push([e, e.target]);
          for (const [e, w] of steps) {
            edgeSet.set(e.id, e);
            if (!dist.has(w)) {
              dist.set(w, d);
              next.push(w);
            }
          }
        }
        frontier = next;
      }
      dist.delete(id);
      return {
        root: id,
        direction,
        depth,
        nodes: [...dist.entries()]
          .map(([nid, distance]) => ({ node: ds.nodes.get(nid)!, distance }))
          .sort((a, b) => a.distance - b.distance || (a.node.path ?? a.node.label).localeCompare(b.node.path ?? b.node.label)),
        edges: [...edgeSet.values()],
      };
    });
  }

  getSource(projectId: number, path: string): Promise<SourceResponse> {
    return this.respond(() => {
      const ds = this.dataset(projectId);
      const mf = ds.filesByPath.get(path);
      if (!mf) throw new ApiError(404, "File not found");
      return generateSource(mf);
    });
  }

  search(projectId: number, params: SearchParams): Promise<SearchResponse> {
    return this.respond(() => {
      const ds = this.dataset(projectId);
      const q = params.q.trim().toLowerCase();
      const kinds = new Set(params.kind?.length ? params.kind : ["file", "symbol", "import"]);
      const langs = params.language?.length ? new Set(params.language) : null;
      const limit = params.limit ?? 50;
      if (!q) return { query: params.q, total: 0, results: [] };
      const scored: { rank: number; r: SearchResult }[] = [];
      const rank = (text: string) => {
        const t = text.toLowerCase();
        if (t === q) return 0;
        if (t.startsWith(q)) return 1;
        return t.includes(q) ? 2 : -1;
      };
      for (const mf of ds.files.values()) {
        const lang = mf.spec.language;
        if (langs && (!lang || !langs.has(lang))) continue;
        if (kinds.has("file")) {
          const byLabel = rank(mf.node.label);
          const byPath = rank(mf.spec.path);
          const r = byLabel >= 0 ? byLabel : byPath >= 0 ? byPath + 1 : 99;
          if (r < 99) scored.push({ rank: r, r: { type: "file", id: mf.node.id, label: mf.node.label, path: mf.spec.path, language: lang, line: null, symbol_kind: null, context: null } });
        }
        if (kinds.has("symbol")) {
          for (const sid of mf.symbolIds) {
            const s = ds.nodes.get(sid)!;
            const r = rank(s.label);
            if (r >= 0) scored.push({ rank: r, r: { type: "symbol", id: sid, label: s.label, path: mf.spec.path, language: lang, line: s.attrs.start_line ?? null, symbol_kind: s.attrs.symbol_kind ?? null, context: s.attrs.signature ?? null } });
          }
        }
        if (kinds.has("import")) {
          for (const imp of mf.spec.imports ?? []) {
            const r = rank(imp.module);
            if (r >= 0) scored.push({ rank: r, r: { type: "import", id: mf.node.id, label: imp.module, path: mf.spec.path, language: lang, line: imp.line, symbol_kind: null, context: importText(lang, imp) } });
          }
        }
      }
      scored.sort((a, b) => a.rank - b.rank || a.r.label.localeCompare(b.r.label) || a.r.path.localeCompare(b.r.path));
      return { query: params.q, total: scored.length, results: scored.slice(0, limit).map((s) => s.r) };
    });
  }

  getMetrics(projectId: number): Promise<MetricsResponse> {
    return this.respond(() => {
      const ds = this.dataset(projectId);
      const files = [...ds.files.values()]
        .map((f) => ({ id: f.node.id, path: f.spec.path, fan_in: f.node.metrics!.fan_in, fan_out: f.node.metrics!.fan_out }))
        .sort((a, b) => b.fan_in - a.fan_in || a.path.localeCompare(b.path));
      const cycles = ds.cycles.map((c) => {
        const set = new Set(c);
        return { nodes: c, edges: ds.edges.filter((e) => e.kind === "imports" && set.has(e.source) && set.has(e.target)) };
      });
      return { files, cycles, entry_points: ds.entryPoints, unused_files: ds.unused };
    });
  }

  getFindings(projectId: number): Promise<FindingsResponse> {
    return this.respond(() => ({ findings: this.dataset(projectId).findings }));
  }
}

export function generateSource(mf: MockFile): SourceResponse {
  const f = mf.spec;
  const total = f.lines;
  const lines = new Array<string>(total).fill("");
  const comment = f.language === "python" || f.language === "shell" ? "#" : "//";
  for (let i = 0; i < total; i++) if (i % 9 === 4) lines[i] = `    ${comment} ...`;
  for (const imp of f.imports ?? []) if (imp.line <= total) lines[imp.line - 1] = importText(f.language, imp);
  for (const s of f.symbols ?? []) {
    const depth = s.qname.split(".").length - 1;
    const indent = "    ".repeat(depth);
    if (s.start <= total) lines[s.start - 1] = `${indent}${s.signature ?? s.qname}`;
    if (s.start < total) lines[s.start] = `${indent}    ${f.language === "python" ? '"""' + s.qname + '."""' : `// ${s.qname}`}`;
    if (f.language !== "python" && s.end <= total && s.end > s.start + 1) lines[s.end - 1] = `${indent}}`;
  }
  const redacted: number[] = [];
  for (const sec of f.secrets ?? []) {
    if (sec.line <= total) {
      lines[sec.line - 1] = REDACTED_LINE;
      redacted.push(sec.line);
    }
  }
  return { path: f.path, language: f.language, lines: total, content: lines.join("\n"), redacted_lines: redacted, truncated: false };
}
