import { HttpApi, type CodemapApi } from "./client";
import { MockApi } from "../mocks/mockApi";

export interface ResolveOptions {
  /** `window.location.search`; `?mock=1` forces mock mode. */
  search?: string;
  fetchImpl?: typeof fetch;
  timeoutMs?: number;
  /** Latency for the mock API (ms). */
  mockLatency?: number;
}

export function wantsMock(search: string | undefined): boolean {
  if (!search) return false;
  const v = new URLSearchParams(search).get("mock");
  return v === "1" || v === "true";
}

/**
 * Calls `/api/health`. If it answers with `status: "ok"` the real API is used, otherwise the
 * in-memory mock API (the UI shows a "Mock data" badge).
 */
export async function resolveApi(opts: ResolveOptions = {}): Promise<CodemapApi> {
  const mock = () => new MockApi({ latency: opts.mockLatency ?? 0 });
  if (wantsMock(opts.search)) return mock();
  const http = new HttpApi("/api", opts.fetchImpl);
  try {
    const health = await withTimeout(http.health(), opts.timeoutMs ?? 2000);
    if (health && health.status === "ok") return http;
  } catch {
    /* backend unreachable */
  }
  return mock();
}

function withTimeout<T>(p: Promise<T>, ms: number): Promise<T> {
  return new Promise<T>((resolve, reject) => {
    const t = setTimeout(() => reject(new Error("timeout")), ms);
    p.then(
      (v) => {
        clearTimeout(t);
        resolve(v);
      },
      (e) => {
        clearTimeout(t);
        reject(e);
      },
    );
  });
}
