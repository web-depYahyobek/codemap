import type {
  DependenciesResponse,
  Direction,
  FindingsResponse,
  GraphParams,
  GraphResponse,
  Health,
  MetricsResponse,
  NodeDetail,
  Overview,
  ProjectsResponse,
  ScanRequest,
  ScanStartResponse,
  ScanStatus,
  SearchParams,
  SearchResponse,
  SourceResponse,
  TreeDirectory,
} from "./types";

export type DataSource = "api" | "mock";

/** Everything the UI needs from the backend. Implemented by the HTTP client and the mock client. */
export interface CodemapApi {
  readonly source: DataSource;
  health(): Promise<Health>;
  listProjects(): Promise<ProjectsResponse>;
  startScan(req: ScanRequest): Promise<ScanStartResponse>;
  getScan(scanId: number): Promise<ScanStatus>;
  getOverview(projectId: number): Promise<Overview>;
  getTree(projectId: number): Promise<TreeDirectory>;
  getGraph(projectId: number, params?: GraphParams): Promise<GraphResponse>;
  getNode(projectId: number, id: string): Promise<NodeDetail>;
  getDependencies(
    projectId: number,
    id: string,
    direction: Direction,
    depth: number,
  ): Promise<DependenciesResponse>;
  getSource(projectId: number, path: string): Promise<SourceResponse>;
  search(projectId: number, params: SearchParams): Promise<SearchResponse>;
  getMetrics(projectId: number): Promise<MetricsResponse>;
  getFindings(projectId: number): Promise<FindingsResponse>;
}

export class ApiError extends Error {
  readonly status: number;
  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

type Query = Record<string, string | number | boolean | string[] | undefined | null>;

export function buildQuery(params: Query): string {
  const sp = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null) continue;
    if (Array.isArray(value)) {
      for (const v of value) sp.append(key, v);
    } else {
      sp.set(key, String(value));
    }
  }
  const s = sp.toString();
  return s ? `?${s}` : "";
}

export class HttpApi implements CodemapApi {
  readonly source = "api" as const;
  private readonly base: string;
  private readonly fetchImpl: typeof fetch;

  constructor(base = "/api", fetchImpl?: typeof fetch) {
    this.base = base;
    this.fetchImpl = fetchImpl ?? ((input, init) => fetch(input, init));
  }

  private async request<T>(path: string, init?: RequestInit): Promise<T> {
    const res = await this.fetchImpl(`${this.base}${path}`, {
      ...init,
      headers: { Accept: "application/json", ...(init?.body ? { "Content-Type": "application/json" } : {}) },
    });
    if (!res.ok) {
      let message = `${res.status} ${res.statusText}`;
      try {
        const body = (await res.json()) as { detail?: unknown };
        if (typeof body.detail === "string") message = body.detail;
      } catch {
        /* non-JSON error body */
      }
      throw new ApiError(res.status, message);
    }
    return (await res.json()) as T;
  }

  health() {
    return this.request<Health>("/health");
  }
  listProjects() {
    return this.request<ProjectsResponse>("/projects");
  }
  startScan(req: ScanRequest) {
    return this.request<ScanStartResponse>("/scans", { method: "POST", body: JSON.stringify(req) });
  }
  getScan(scanId: number) {
    return this.request<ScanStatus>(`/scans/${scanId}`);
  }
  getOverview(projectId: number) {
    return this.request<Overview>(`/projects/${projectId}`);
  }
  getTree(projectId: number) {
    return this.request<TreeDirectory>(`/projects/${projectId}/tree`);
  }
  getGraph(projectId: number, params: GraphParams = {}) {
    const q = buildQuery({
      level: params.level,
      language: params.language,
      path_prefix: params.path_prefix,
      edge_kinds: params.edge_kinds?.join(","),
      include_external: params.include_external,
      include_directories: params.include_directories,
      limit: params.limit,
    });
    return this.request<GraphResponse>(`/projects/${projectId}/graph${q}`);
  }
  getNode(projectId: number, id: string) {
    return this.request<NodeDetail>(`/projects/${projectId}/node${buildQuery({ id })}`);
  }
  getDependencies(projectId: number, id: string, direction: Direction, depth: number) {
    return this.request<DependenciesResponse>(
      `/projects/${projectId}/dependencies${buildQuery({ id, direction, depth })}`,
    );
  }
  getSource(projectId: number, path: string) {
    return this.request<SourceResponse>(`/projects/${projectId}/source${buildQuery({ path })}`);
  }
  search(projectId: number, params: SearchParams) {
    const q = buildQuery({
      q: params.q,
      kind: params.kind?.join(","),
      language: params.language && params.language.length ? params.language.join(",") : undefined,
      limit: params.limit,
    });
    return this.request<SearchResponse>(`/projects/${projectId}/search${q}`);
  }
  getMetrics(projectId: number) {
    return this.request<MetricsResponse>(`/projects/${projectId}/metrics`);
  }
  getFindings(projectId: number) {
    return this.request<FindingsResponse>(`/projects/${projectId}/findings`);
  }
}
