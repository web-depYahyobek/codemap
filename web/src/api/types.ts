// TypeScript mirror of docs/api-contract.md and docs/graph-schema.md (schema version 1).
// Keep field names exactly as in the contract (snake_case).

export type NodeKind = "directory" | "file" | "symbol" | "module";
export type EdgeKind = "imports" | "calls" | "contains" | "extends";
export type Confidence = "parsed" | "heuristic";
export type NodeFlag =
  | "entry_point"
  | "unused"
  | "in_cycle"
  | "has_secrets"
  | "generated"
  | "parse_errors";
export type SymbolKind =
  | "function"
  | "method"
  | "class"
  | "interface"
  | "struct"
  | "enum"
  | "trait"
  | "namespace"
  | "type";
export type GraphLevel = "file" | "symbol";
export type Coverage = "parsed" | "partial" | "unsupported";
export type ScanState = "running" | "completed" | "failed";
export type ScanPhase = "discover" | "parse" | "resolve" | "metrics" | "done";
export type Direction = "in" | "out" | "both";
export type SearchKind = "file" | "symbol" | "import";

/** Union of the per-kind `attrs` objects. Fields are optional because they depend on `kind`. */
export interface NodeAttrs {
  // file
  lines?: number;
  size_bytes?: number;
  symbols?: number;
  status?: string;
  // symbol
  symbol_kind?: SymbolKind;
  qualified_name?: string;
  start_line?: number;
  end_line?: number;
  signature?: string | null;
  visibility?: string | null;
  // module
  external?: boolean;
  // directory
  files?: number;
}

export interface NodeMetrics {
  fan_in: number;
  fan_out: number;
}

export interface GraphNode {
  id: string;
  kind: NodeKind;
  label: string;
  path: string | null;
  language: string | null;
  parent: string | null;
  attrs: NodeAttrs;
  metrics: NodeMetrics | null;
  flags: NodeFlag[];
}

export interface Evidence {
  file: string;
  start_line: number | null;
  end_line: number | null;
}

export interface GraphEdge {
  id: string;
  source: string;
  target: string;
  kind: EdgeKind;
  confidence: Confidence;
  evidence: Evidence;
  detail: string | null;
  weight: number;
}

export interface Health {
  status: string;
  version: string;
  schema_version: number;
  db_path: string;
}

export interface ProjectSummary {
  id: number;
  name: string;
  root_path: string;
  languages: string[];
  last_scanned_at: string | null;
  files: number;
  symbols: number;
}

export interface ProjectsResponse {
  projects: ProjectSummary[];
}

export interface ScanRequest {
  path: string;
  full?: boolean;
}

export interface ScanStartResponse {
  scan_id: number;
  project_id: number;
  status: ScanState;
}

export interface LanguageSummary {
  files: number;
  symbols: number;
  imports: number;
  parse_errors: number;
}

export interface ScanSummary {
  scan_id: number;
  project_id: number;
  status: ScanState;
  root_path: string;
  full_rescan: boolean;
  files_total: number;
  files_parsed: number;
  files_changed: number;
  files_unchanged: number;
  files_removed: number;
  files_skipped: number;
  files_unsupported: number;
  directories: number;
  symbols: number;
  imports: number;
  edges: number;
  languages: Record<string, LanguageSummary>;
  secrets_found: number;
  cycles: number;
  duration_ms: number;
  warnings: string[];
}

export interface ScanProgress {
  phase: ScanPhase;
  done: number;
  total: number;
}

export interface ScanStatus {
  scan_id: number;
  project_id: number;
  status: ScanState;
  started_at: string;
  completed_at: string | null;
  progress: ScanProgress;
  summary: ScanSummary | null;
  error: string | null;
}

export interface EntryPoint {
  id: string;
  path: string;
  reason: string;
}

export interface LanguageStat {
  language: string;
  files: number;
  lines: number;
  symbols: number;
  imports: number;
  parse_errors: number;
  coverage: Coverage;
}

export interface Overview {
  project: {
    id: number;
    name: string;
    root_path: string;
    created_at: string;
    last_scanned_at: string | null;
  };
  counts: {
    files: number;
    parsed_files: number;
    directories: number;
    symbols: number;
    edges: number;
    external_modules: number;
    lines: number;
  };
  languages: LanguageStat[];
  entry_points: EntryPoint[];
  health: {
    cycles: number;
    unused_files: number;
    secrets: number;
    parse_error_files: number;
    largest_files: { id: string; path: string; lines: number }[];
    top_fan_in: { id: string; path: string; fan_in: number }[];
  };
  last_scan: ScanSummary | null;
}

export interface TreeDirectory {
  name: string;
  path: string;
  type: "directory";
  id: string;
  children: TreeEntry[];
}

export interface TreeFile {
  name: string;
  path: string;
  type: "file";
  id: string;
  language: string | null;
  lines: number;
  size_bytes: number;
  symbols: number;
  imports: number;
  status: string;
  flags: NodeFlag[];
}

export type TreeEntry = TreeDirectory | TreeFile;

export interface GraphParams {
  level?: GraphLevel;
  language?: string[];
  path_prefix?: string;
  edge_kinds?: EdgeKind[];
  include_external?: boolean;
  include_directories?: boolean;
  limit?: number;
}

export interface GraphResponse {
  level: GraphLevel;
  nodes: GraphNode[];
  edges: GraphEdge[];
  truncated: boolean;
  total_nodes: number;
  total_edges: number;
}

export interface ImportInfo {
  module: string;
  line: number;
  kind: string;
  names: string[];
  resolved: string | null;
  confidence: Confidence;
}

export interface EdgeWithNode {
  edge: GraphEdge;
  node: GraphNode;
}

export interface Finding {
  id: number;
  category: string;
  kind: string;
  severity_hint: string;
  path: string;
  line: number | null;
  description: string;
  confidence: Confidence;
}

export interface NodeDetail {
  node: GraphNode;
  symbols: GraphNode[];
  imports: ImportInfo[];
  incoming: EdgeWithNode[];
  outgoing: EdgeWithNode[];
  findings: Finding[];
}

export interface DependenciesResponse {
  root: string;
  direction: Direction;
  depth: number;
  nodes: { node: GraphNode; distance: number }[];
  edges: GraphEdge[];
}

export interface SourceResponse {
  path: string;
  language: string | null;
  lines: number;
  content: string;
  redacted_lines: number[];
  truncated: boolean;
}

export interface SearchParams {
  q: string;
  kind?: SearchKind[];
  language?: string[];
  limit?: number;
}

export interface SearchResult {
  type: SearchKind;
  id: string;
  label: string;
  path: string;
  language: string | null;
  line: number | null;
  symbol_kind: SymbolKind | null;
  context: string | null;
}

export interface SearchResponse {
  query: string;
  total: number;
  results: SearchResult[];
}

export interface MetricsResponse {
  files: { id: string; path: string; fan_in: number; fan_out: number }[];
  cycles: { nodes: string[]; edges: GraphEdge[] }[];
  entry_points: EntryPoint[];
  unused_files: { id: string; path: string; reason: string }[];
}

export interface FindingsResponse {
  findings: Finding[];
}
