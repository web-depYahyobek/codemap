// Builds a complete in-memory index (nodes, edges, metrics, findings) from a compact project
// spec, following the rules in docs/graph-schema.md. The mock API answers every endpoint from it.
import type {
  Confidence,
  EntryPoint,
  Finding,
  GraphEdge,
  GraphNode,
  ImportInfo,
  NodeFlag,
  SymbolKind,
} from "../api/types";

export interface MockSymbolSpec {
  /** Qualified name, e.g. `User.save`. The parent symbol is the prefix before the last dot. */
  qname: string;
  kind: SymbolKind;
  start: number;
  end: number;
  signature?: string;
  /** Base classes as `path#QualifiedName` of symbols in the project. */
  bases?: string[];
  /** Called symbols as `path#QualifiedName` with the call line. */
  calls?: { target: string; line: number }[];
}

export interface MockImportSpec {
  module: string;
  line: number;
  kind?: string;
  names?: string[];
  /** Resolved project file path. Absent = external module. */
  target?: string;
  confidence?: Confidence;
}

export interface MockFileSpec {
  path: string;
  language: string | null;
  lines: number;
  status?: string;
  symbols?: MockSymbolSpec[];
  imports?: MockImportSpec[];
  hasMain?: boolean;
  generated?: boolean;
  parseErrors?: boolean;
  secrets?: { line: number; kind: string }[];
}

export interface MockProjectSpec {
  id: number;
  name: string;
  root_path: string;
  created_at: string;
  last_scanned_at: string;
  files: MockFileSpec[];
}

export interface MockFile {
  spec: MockFileSpec;
  node: GraphNode;
  imports: ImportInfo[];
  symbolIds: string[];
}

export interface MockDataset {
  spec: MockProjectSpec;
  nodes: Map<string, GraphNode>;
  /** All edges including `contains`. */
  edges: GraphEdge[];
  outEdges: Map<string, GraphEdge[]>;
  inEdges: Map<string, GraphEdge[]>;
  files: Map<string, MockFile>; // by file id
  filesByPath: Map<string, MockFile>;
  dirChildren: Map<string, string[]>; // dir id -> child dir/file ids
  cycles: string[][];
  entryPoints: EntryPoint[];
  unused: { id: string; path: string; reason: string }[];
  findings: Finding[];
}

export const fileId = (path: string) => `file:${path}`;
export const dirId = (path: string) => `dir:${path}`;
export const symId = (path: string, qname: string, line: number) => `sym:${path}#${qname}@${line}`;
export const modId = (language: string, name: string) => `mod:${language}:${name}`;

function dirname(path: string): string {
  const i = path.lastIndexOf("/");
  return i < 0 ? "." : path.slice(0, i);
}

function basename(path: string): string {
  const i = path.lastIndexOf("/");
  return i < 0 ? path : path.slice(i + 1);
}

const ENTRY_NAME = /^(main\.[^.]+|__main__\.py|index\.[^.]+|app\.[^.]+|server\.[^.]+|manage\.py|cli\.[^.]+|Program\.cs)$/;
const TEST_PATH = /(^|\/)(tests?|__tests__)\/|(^|\/)test_[^/]*$|_test\.[^/]+$|\.(test|spec)\.[^/]+$/;
const PACKAGE_MARKER = /^(__init__\.py|mod\.rs|index\.[^.]+)$/;

export function buildDataset(spec: MockProjectSpec): MockDataset {
  const nodes = new Map<string, GraphNode>();
  const edges: GraphEdge[] = [];
  const files = new Map<string, MockFile>();
  const filesByPath = new Map<string, MockFile>();
  const dirChildren = new Map<string, string[]>();
  const edgeKeys = new Map<string, GraphEdge>();
  let edgeSeq = 0;

  const addEdge = (e: Omit<GraphEdge, "id" | "weight">) => {
    const key = `${e.source}|${e.target}|${e.kind}`;
    const existing = edgeKeys.get(key);
    if (existing) {
      existing.weight += 1;
      return existing;
    }
    const edge: GraphEdge = { ...e, id: `e:${++edgeSeq}`, weight: 1 };
    edgeKeys.set(key, edge);
    edges.push(edge);
    return edge;
  };

  // Directories
  const rootId = dirId(".");
  nodes.set(rootId, {
    id: rootId,
    kind: "directory",
    label: spec.name,
    path: ".",
    language: null,
    parent: null,
    attrs: { files: 0 },
    metrics: null,
    flags: [],
  });
  dirChildren.set(rootId, []);
  const ensureDir = (path: string): string => {
    if (path === ".") return rootId;
    const id = dirId(path);
    if (nodes.has(id)) return id;
    const parentId = ensureDir(dirname(path));
    nodes.set(id, {
      id,
      kind: "directory",
      label: basename(path),
      path,
      language: null,
      parent: parentId,
      attrs: { files: 0 },
      metrics: null,
      flags: [],
    });
    dirChildren.set(id, []);
    dirChildren.get(parentId)!.push(id);
    addEdge({ source: parentId, target: id, kind: "contains", confidence: "parsed", evidence: { file: path, start_line: null, end_line: null }, detail: null });
    return id;
  };

  // Files + symbols
  for (const f of spec.files) {
    const parent = ensureDir(dirname(f.path));
    const id = fileId(f.path);
    const node: GraphNode = {
      id,
      kind: "file",
      label: basename(f.path),
      path: f.path,
      language: f.language,
      parent,
      attrs: {
        lines: f.lines,
        size_bytes: f.lines * 31 + 17,
        symbols: f.symbols?.length ?? 0,
        status: f.status ?? (f.parseErrors ? "parse_error" : "parsed"),
      },
      metrics: { fan_in: 0, fan_out: 0 },
      flags: [],
    };
    nodes.set(id, node);
    dirChildren.get(parent)!.push(id);
    const parentAttrs = nodes.get(parent)!.attrs;
    parentAttrs.files = (parentAttrs.files ?? 0) + 1;
    addEdge({ source: parent, target: id, kind: "contains", confidence: "parsed", evidence: { file: f.path, start_line: 1, end_line: f.lines }, detail: null });

    const mf: MockFile = { spec: f, node, imports: [], symbolIds: [] };
    files.set(id, mf);
    filesByPath.set(f.path, mf);

    const byQname = new Map<string, string>();
    for (const s of f.symbols ?? []) {
      const sid = symId(f.path, s.qname, s.start);
      byQname.set(s.qname, sid);
      const dot = s.qname.lastIndexOf(".");
      const parentQ = dot > 0 ? s.qname.slice(0, dot) : null;
      const parentId = (parentQ && byQname.get(parentQ)) || id;
      nodes.set(sid, {
        id: sid,
        kind: "symbol",
        label: dot > 0 ? s.qname.slice(dot + 1) : s.qname,
        path: f.path,
        language: f.language,
        parent: parentId,
        attrs: {
          symbol_kind: s.kind,
          qualified_name: s.qname,
          start_line: s.start,
          end_line: s.end,
          signature: s.signature ?? null,
          visibility: null,
        },
        metrics: null,
        flags: [],
      });
      mf.symbolIds.push(sid);
      addEdge({ source: parentId, target: sid, kind: "contains", confidence: "parsed", evidence: { file: f.path, start_line: s.start, end_line: s.end }, detail: null });
    }
  }

  const symbolByRef = (ref: string): string | undefined => {
    const [path, qname] = ref.split("#");
    const mf = filesByPath.get(path);
    if (!mf) return undefined;
    return mf.symbolIds.find((sid) => nodes.get(sid)!.attrs.qualified_name === qname);
  };

  // Imports, extends, calls
  for (const mf of files.values()) {
    const f = mf.spec;
    for (const imp of f.imports ?? []) {
      const lang = f.language ?? "unknown";
      let target: string;
      let confidence: Confidence = imp.confidence ?? "parsed";
      if (imp.target && filesByPath.has(imp.target)) {
        target = fileId(imp.target);
      } else {
        target = modId(lang, imp.module);
        confidence = "parsed";
        if (!nodes.has(target)) {
          nodes.set(target, {
            id: target,
            kind: "module",
            label: imp.module,
            path: null,
            language: lang,
            parent: null,
            attrs: { external: true },
            metrics: null,
            flags: [],
          });
        }
      }
      addEdge({
        source: mf.node.id,
        target,
        kind: "imports",
        confidence,
        evidence: { file: f.path, start_line: imp.line, end_line: imp.line },
        detail: importText(f.language, imp),
      });
      mf.imports.push({
        module: imp.module,
        line: imp.line,
        kind: imp.kind ?? (imp.names?.length ? "from" : "import"),
        names: imp.names ?? [],
        resolved: target,
        confidence,
      });
    }
    for (const s of f.symbols ?? []) {
      const sid = symId(f.path, s.qname, s.start);
      for (const b of s.bases ?? []) {
        const t = symbolByRef(b);
        if (t) addEdge({ source: sid, target: t, kind: "extends", confidence: b.startsWith(f.path + "#") ? "parsed" : "heuristic", evidence: { file: f.path, start_line: s.start, end_line: s.start }, detail: `${s.qname}(${b.split("#")[1]})` });
      }
      for (const c of s.calls ?? []) {
        const t = symbolByRef(c.target);
        if (t) addEdge({ source: sid, target: t, kind: "calls", confidence: "heuristic", evidence: { file: f.path, start_line: c.line, end_line: c.line }, detail: `${c.target.split("#")[1]}(...)` });
      }
    }
  }

  const outEdges = new Map<string, GraphEdge[]>();
  const inEdges = new Map<string, GraphEdge[]>();
  for (const e of edges) {
    if (!outEdges.has(e.source)) outEdges.set(e.source, []);
    if (!inEdges.has(e.target)) inEdges.set(e.target, []);
    outEdges.get(e.source)!.push(e);
    inEdges.get(e.target)!.push(e);
  }

  // Metrics over file -> file imports
  const fileImports = new Map<string, Set<string>>();
  for (const id of files.keys()) fileImports.set(id, new Set());
  for (const e of edges) {
    if (e.kind === "imports" && files.has(e.target)) fileImports.get(e.source)!.add(e.target);
  }
  for (const [src, targets] of fileImports) {
    files.get(src)!.node.metrics!.fan_out = targets.size;
    for (const t of targets) files.get(t)!.node.metrics!.fan_in += 1;
  }

  const cycles = findCycles(fileImports);
  const inCycle = new Set(cycles.flat());

  const findings: Finding[] = [];
  const entryPoints: EntryPoint[] = [];
  const unused: { id: string; path: string; reason: string }[] = [];
  let findingSeq = 0;
  for (const mf of files.values()) {
    const f = mf.spec;
    const flags: NodeFlag[] = [];
    const name = basename(f.path);
    let entryReason: string | null = null;
    if (f.hasMain) entryReason = "has_main";
    else if (ENTRY_NAME.test(name)) entryReason = `name:${name}`;
    if (entryReason) {
      flags.push("entry_point");
      entryPoints.push({ id: mf.node.id, path: f.path, reason: entryReason });
    }
    if (inCycle.has(mf.node.id)) flags.push("in_cycle");
    const parsed = (mf.node.attrs.status ?? "parsed") === "parsed";
    if (parsed && mf.node.metrics!.fan_in === 0 && !entryReason && !TEST_PATH.test(f.path) && !PACKAGE_MARKER.test(name)) {
      flags.push("unused");
      unused.push({ id: mf.node.id, path: f.path, reason: "no project file imports it (review candidate)" });
      findings.push({ id: ++findingSeq, category: "unused", kind: "unused_file", severity_hint: "low", path: f.path, line: null, description: "No project file imports this file (review candidate)", confidence: "heuristic" });
    }
    if (f.secrets?.length) {
      flags.push("has_secrets");
      for (const s of f.secrets) {
        findings.push({ id: ++findingSeq, category: "secret", kind: s.kind, severity_hint: "high", path: f.path, line: s.line, description: `Possible ${s.kind.replace(/_/g, " ")} (value hidden)`, confidence: "heuristic" });
      }
    }
    if (f.generated) flags.push("generated");
    if (f.parseErrors) {
      flags.push("parse_errors");
      findings.push({ id: ++findingSeq, category: "parse_error", kind: "syntax_error", severity_hint: "medium", path: f.path, line: 1, description: "File could not be fully parsed", confidence: "parsed" });
    }
    mf.node.flags = flags;
  }
  for (const c of cycles) {
    const first = files.get(c[0])!;
    findings.push({ id: ++findingSeq, category: "cycle", kind: "import_cycle", severity_hint: "medium", path: first.spec.path, line: null, description: `Import cycle through ${c.length} files`, confidence: "parsed" });
  }
  entryPoints.sort((a, b) => a.path.localeCompare(b.path));
  unused.sort((a, b) => a.path.localeCompare(b.path));

  return { spec, nodes, edges, outEdges, inEdges, files, filesByPath, dirChildren, cycles, entryPoints, unused, findings };
}

export function importText(language: string | null, imp: MockImportSpec): string {
  const names = imp.names ?? [];
  switch (language) {
    case "python":
      return names.length ? `from ${imp.module} import ${names.join(", ")}` : `import ${imp.module}`;
    case "typescript":
    case "javascript":
      return names.length ? `import { ${names.join(", ")} } from "${imp.module}";` : `import "${imp.module}";`;
    case "go":
      return `import "${imp.module}"`;
    case "rust":
      return `use ${imp.module};`;
    case "c":
    case "cpp":
      return `#include "${imp.module}"`;
    default:
      return `import ${imp.module}`;
  }
}

/** Tarjan SCC; returns components of size > 1 plus self-loops, each as an ordered list of ids. */
export function findCycles(graph: Map<string, Set<string>>): string[][] {
  let index = 0;
  const idx = new Map<string, number>();
  const low = new Map<string, number>();
  const onStack = new Set<string>();
  const stack: string[] = [];
  const out: string[][] = [];

  // Iterative Tarjan to avoid deep recursion on large graphs.
  for (const start of graph.keys()) {
    if (idx.has(start)) continue;
    const work: { v: string; it: Iterator<string> }[] = [];
    const visit = (v: string) => {
      idx.set(v, index);
      low.set(v, index);
      index++;
      stack.push(v);
      onStack.add(v);
      work.push({ v, it: (graph.get(v) ?? new Set<string>()).values() });
    };
    visit(start);
    while (work.length) {
      const top = work[work.length - 1];
      const n = top.it.next();
      if (!n.done) {
        const w = n.value;
        if (!idx.has(w)) visit(w);
        else if (onStack.has(w)) low.set(top.v, Math.min(low.get(top.v)!, idx.get(w)!));
        continue;
      }
      work.pop();
      if (work.length) {
        const parent = work[work.length - 1].v;
        low.set(parent, Math.min(low.get(parent)!, low.get(top.v)!));
      }
      if (low.get(top.v) === idx.get(top.v)) {
        const comp: string[] = [];
        let w: string;
        do {
          w = stack.pop()!;
          onStack.delete(w);
          comp.push(w);
        } while (w !== top.v);
        if (comp.length > 1 || graph.get(top.v)?.has(top.v)) out.push(comp.sort());
      }
    }
  }
  return out;
}
