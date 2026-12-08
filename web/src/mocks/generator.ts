// Deterministic synthetic project generator (for performance testing the UI with 1000+ files).
import type { GraphEdge, GraphNode, GraphResponse } from "../api/types";
import type { MockFileSpec, MockImportSpec, MockProjectSpec, MockSymbolSpec } from "./dataset";

export function mulberry32(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

export function hashString(s: string): number {
  let h = 2166136261;
  for (let i = 0; i < s.length; i++) {
    h ^= s.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return h >>> 0;
}

const AREAS = ["core", "api", "ui", "services", "data", "utils", "auth", "billing", "search", "jobs", "admin", "reports"];
const SUBS = ["models", "handlers", "views", "helpers", "adapters", "store", "hooks", "components", "workers", "schemas"];
const WORDS = ["user", "order", "cart", "token", "session", "query", "cache", "config", "event", "queue", "parser", "client", "router", "invoice", "report", "metric", "logger", "widget", "form", "table"];
const PY_EXT = ["requests", "numpy", "sqlalchemy", "pydantic", "fastapi", "os", "json", "typing", "datetime", "logging"];
const TS_EXT = ["react", "react-dom", "lodash", "axios", "zod", "date-fns", "clsx", "rxjs"];

export interface SyntheticOptions {
  files?: number;
  seed?: number;
  id?: number;
  name?: string;
  root_path?: string;
}

export function generateProjectSpec(opts: SyntheticOptions = {}): MockProjectSpec {
  const count = opts.files ?? 1500;
  const rand = mulberry32(opts.seed ?? 42);
  const pick = <T,>(arr: readonly T[]) => arr[Math.floor(rand() * arr.length)];

  // Directory pool: area/sub(/deep)
  const dirs: string[] = [];
  for (const area of AREAS) {
    dirs.push(`src/${area}`);
    for (const sub of SUBS) {
      if (rand() < 0.6) {
        dirs.push(`src/${area}/${sub}`);
        if (rand() < 0.2) dirs.push(`src/${area}/${sub}/internal`);
      }
    }
  }

  const paths: { path: string; lang: "python" | "typescript"; dir: string }[] = [];
  const used = new Set<string>();
  for (let i = 0; paths.length < count; i++) {
    const dir = pick(dirs);
    const lang = dir.includes("/ui") || dir.includes("components") || dir.includes("hooks") ? "typescript" : rand() < 0.75 ? "python" : "typescript";
    const ext = lang === "python" ? "py" : "ts";
    const base = `${pick(WORDS)}_${pick(WORDS)}${i % 7 === 0 ? "" : `_${i}`}`;
    const path = `${dir}/${base}.${ext}`;
    if (used.has(path)) continue;
    used.add(path);
    paths.push({ path, lang, dir });
  }
  // A couple of entry points
  paths[0] = { path: "src/main.py", lang: "python", dir: "src" };
  paths[1] = { path: "src/ui/index.ts", lang: "typescript", dir: "src/ui" };

  const byDir = new Map<string, number[]>();
  paths.forEach((p, i) => {
    if (!byDir.has(p.dir)) byDir.set(p.dir, []);
    byDir.get(p.dir)!.push(i);
  });
  // Hubs that many files import
  const hubs = Array.from({ length: Math.max(5, Math.floor(count / 100)) }, () => 2 + Math.floor(rand() * (count - 2)));

  const files: MockFileSpec[] = paths.map((p, i) => {
    const imports: MockImportSpec[] = [];
    let line = 1;
    const nImports = 1 + Math.floor(rand() * 5);
    const seen = new Set<number>();
    for (let k = 0; k < nImports; k++) {
      let j: number;
      const r = rand();
      if (r < 0.5) {
        const siblings = byDir.get(p.dir)!;
        j = pick(siblings);
      } else if (r < 0.75) j = pick(hubs);
      else j = Math.floor(rand() * count);
      if (j === i || seen.has(j)) continue;
      seen.add(j);
      const t = paths[j];
      imports.push({
        module: t.path.replace(/\.(py|ts)$/, "").replace(/\//g, p.lang === "python" ? "." : "/"),
        line: line++,
        names: [pick(WORDS)],
        target: t.path,
        confidence: rand() < 0.12 ? "heuristic" : "parsed",
      });
    }
    const nExt = Math.floor(rand() * 3);
    for (let k = 0; k < nExt; k++) {
      imports.push({ module: pick(p.lang === "python" ? PY_EXT : TS_EXT), line: line++ });
    }
    const symbols: MockSymbolSpec[] = [];
    const nSym = 1 + Math.floor(rand() * 4);
    let start = line + 2;
    for (let k = 0; k < nSym; k++) {
      const isClass = rand() < 0.35;
      const name = isClass ? `${cap(pick(WORDS))}${cap(pick(WORDS))}${k}` : `${pick(WORDS)}_${pick(WORDS)}_${k}`;
      const len = 5 + Math.floor(rand() * 40);
      symbols.push({
        qname: name,
        kind: isClass ? "class" : "function",
        start,
        end: start + len,
        signature: p.lang === "python" ? (isClass ? `class ${name}:` : `def ${name}():`) : isClass ? `export class ${name}` : `export function ${name}()`,
      });
      start += len + 2;
    }
    const lines = start + Math.floor(rand() * 200);
    const spec: MockFileSpec = { path: p.path, language: p.lang, lines, imports, symbols };
    if (i === 0) spec.hasMain = true;
    if (rand() < 0.004) spec.secrets = [{ line: 3, kind: "generic_api_key" }];
    return spec;
  });

  // Heuristic calls between symbols of imported files
  const byPath = new Map(files.map((f) => [f.path, f]));
  for (const f of files) {
    const caller = f.symbols?.[0];
    if (!caller) continue;
    for (const imp of (f.imports ?? []).slice(0, 2)) {
      if (!imp.target) continue;
      const target = byPath.get(imp.target);
      const ts = target?.symbols?.[0];
      if (ts) (caller.calls ??= []).push({ target: `${imp.target}#${ts.qname}`, line: caller.start + 1 });
    }
  }

  return {
    id: opts.id ?? 2,
    name: opts.name ?? "synthetic-large",
    root_path: opts.root_path ?? "/home/me/code/synthetic-large",
    created_at: "2026-12-07T20:00:00Z",
    last_scanned_at: "2026-12-07T21:30:00Z",
    files,
  };
}

function cap(s: string) {
  return s.charAt(0).toUpperCase() + s.slice(1);
}

/**
 * Directly generates a file-level `GraphResponse` (directories + files + import edges) without
 * building a full dataset. Used by performance tests.
 */
export function generateGraph(fileCount: number, seed = 7): GraphResponse {
  const rand = mulberry32(seed);
  const nodes: GraphNode[] = [];
  const edges: GraphEdge[] = [];
  const dirCount = Math.max(1, Math.round(fileCount / 25));
  nodes.push({ id: "dir:.", kind: "directory", label: "root", path: ".", language: null, parent: null, attrs: { files: 0 }, metrics: null, flags: [] });
  for (let d = 0; d < dirCount; d++) {
    const top = `src/pkg${d % 10}`;
    if (d < 10) nodes.push({ id: `dir:${top}`, kind: "directory", label: `pkg${d % 10}`, path: top, language: null, parent: "dir:.", attrs: { files: 0 }, metrics: null, flags: [] });
  }
  for (let d = 10; d < dirCount; d++) {
    const path = `src/pkg${d % 10}/sub${d}`;
    nodes.push({ id: `dir:${path}`, kind: "directory", label: `sub${d}`, path, language: null, parent: `dir:src/pkg${d % 10}`, attrs: { files: 0 }, metrics: null, flags: [] });
  }
  const dirIds = nodes.filter((n) => n.kind === "directory" && n.id !== "dir:.").map((n) => n.id);
  const fileIds: string[] = [];
  for (let i = 0; i < fileCount; i++) {
    const parent = dirIds[i % dirIds.length];
    const path = `${parent.slice(4)}/f${i}.py`;
    const id = `file:${path}`;
    fileIds.push(id);
    nodes.push({ id, kind: "file", label: `f${i}.py`, path, language: i % 4 === 0 ? "typescript" : "python", parent, attrs: { lines: 50 + (i % 300), size_bytes: 2000, symbols: 3, status: "parsed" }, metrics: { fan_in: 0, fan_out: 0 }, flags: [] });
  }
  let e = 0;
  for (let i = 0; i < fileCount; i++) {
    const n = 1 + Math.floor(rand() * 3);
    for (let k = 0; k < n; k++) {
      const j = Math.floor(rand() * fileCount);
      if (j === i) continue;
      edges.push({ id: `e:${++e}`, source: fileIds[i], target: fileIds[j], kind: "imports", confidence: rand() < 0.15 ? "heuristic" : "parsed", evidence: { file: fileIds[i].slice(5), start_line: k + 1, end_line: k + 1 }, detail: null, weight: 1 });
    }
  }
  return { level: "file", nodes, edges, truncated: false, total_nodes: nodes.length, total_edges: edges.length };
}
