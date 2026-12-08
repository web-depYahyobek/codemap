import "@testing-library/jest-dom/vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import App from "./App";
import { HttpApi } from "./api/client";
import { resolveApi, wantsMock } from "./api/resolve";
import { MockApi } from "./mocks/mockApi";

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

/** Minimal fake backend answering with the docs/api-contract.md examples. */
function fakeBackend(): typeof fetch {
  return (async (input: RequestInfo | URL) => {
    const url = String(input);
    if (url.endsWith("/api/health")) return jsonResponse({ status: "ok", version: "0.1.0", schema_version: 1, db_path: "C:/x/codemap.sqlite" });
    if (url.endsWith("/api/projects"))
      return jsonResponse({ projects: [{ id: 7, name: "real-project", root_path: "/home/me/real", languages: ["python"], last_scanned_at: "2026-12-07T21:03:11Z", files: 42, symbols: 210 }] });
    if (url.endsWith("/api/projects/7"))
      return jsonResponse({
        project: { id: 7, name: "real-project", root_path: "/home/me/real", created_at: "2026-12-07T20:00:00Z", last_scanned_at: "2026-12-07T21:03:11Z" },
        counts: { files: 42, parsed_files: 30, directories: 9, symbols: 210, edges: 512, external_modules: 12, lines: 4100 },
        languages: [{ language: "python", files: 28, lines: 3900, symbols: 200, imports: 90, parse_errors: 0, coverage: "parsed" }],
        entry_points: [{ id: "file:src/app/main.py", path: "src/app/main.py", reason: "has_main" }],
        health: { cycles: 1, unused_files: 2, secrets: 1, parse_error_files: 0, largest_files: [], top_fan_in: [] },
        last_scan: null,
      });
    return jsonResponse({ detail: "not found" }, 404);
  }) as typeof fetch;
}

describe("data source selection", () => {
  it("uses the real API when /api/health answers", async () => {
    const api = await resolveApi({ fetchImpl: fakeBackend() });
    expect(api).toBeInstanceOf(HttpApi);
    expect(api.source).toBe("api");
  });

  it("falls back to mock data when the backend is unreachable", async () => {
    const failing = (async () => {
      throw new TypeError("Failed to fetch");
    }) as typeof fetch;
    const api = await resolveApi({ fetchImpl: failing });
    expect(api.source).toBe("mock");
  });

  it("falls back to mock data on a non-ok health response", async () => {
    const api = await resolveApi({ fetchImpl: (async () => jsonResponse({ detail: "boom" }, 500)) as typeof fetch });
    expect(api.source).toBe("mock");
  });

  it("?mock=1 forces mock mode without calling the backend", async () => {
    const spy = vi.fn(fakeBackend());
    const api = await resolveApi({ search: "?mock=1", fetchImpl: spy });
    expect(api.source).toBe("mock");
    expect(spy).not.toHaveBeenCalled();
    expect(wantsMock("?x=1&mock=true")).toBe(true);
    expect(wantsMock("?mock=0")).toBe(false);
  });
});

describe("App shell", () => {
  it("shows the Mock data badge and the sample overview in mock mode", async () => {
    render(<App resolve={async () => new MockApi()} />);
    expect(await screen.findByText(/Mock data/)).toBeInTheDocument();
    expect(await screen.findByRole("heading", { name: "python-app" })).toBeInTheDocument();
    expect(screen.getByText("Import cycles")).toBeInTheDocument();
    expect(screen.getByText("Secret warnings")).toBeInTheDocument();
  });

  it("shows the API badge and real data when connected", async () => {
    render(<App resolve={() => resolveApi({ fetchImpl: fakeBackend() })} />);
    expect(await screen.findByText(/● API/)).toBeInTheDocument();
    expect(await screen.findByRole("heading", { name: "real-project" })).toBeInTheDocument();
    expect(screen.queryByText(/Mock data/)).not.toBeInTheDocument();
  });

  it("switches views with number keys and focuses search with /", async () => {
    render(<App resolve={async () => new MockApi()} />);
    await screen.findByRole("heading", { name: "python-app" });
    fireEvent.keyDown(window, { key: "2" });
    expect(await screen.findByRole("tree", { name: "Project files" })).toBeInTheDocument();
    fireEvent.keyDown(window, { key: "5" });
    expect(await screen.findByLabelText("Dependencies")).toBeInTheDocument();
    fireEvent.keyDown(window, { key: "/" });
    expect(document.activeElement).toBe(screen.getByRole("searchbox", { name: "Search" }));
    expect(screen.getByRole("listbox", { name: "Search results" })).toBeInTheDocument();
  });

  it("opens the inspector from the overview and closes it with Escape", async () => {
    render(<App resolve={async () => new MockApi()} />);
    await screen.findByRole("heading", { name: "python-app" });
    fireEvent.click(screen.getAllByText("src/app/models.py")[0]);
    expect(await screen.findByLabelText("Inspector")).toBeInTheDocument();
    fireEvent.keyDown(window, { key: "Escape" });
    await waitFor(() => expect(screen.queryByLabelText("Inspector")).not.toBeInTheDocument());
  });

  it("runs a mock scan with progress and completes", async () => {
    let now = 0;
    const api = new MockApi({ now: () => now, scanDuration: 1000 });
    render(<App resolve={async () => api} pollMs={5} />);
    await screen.findByRole("heading", { name: "python-app" });
    fireEvent.change(screen.getByLabelText("Folder path to scan"), { target: { value: "/home/me/code/python-app" } });
    fireEvent.click(screen.getByRole("button", { name: "Scan folder" }));
    now = 500;
    expect(await screen.findByRole("progressbar", { name: "Scan progress" })).toBeInTheDocument();
    now = 2000;
    expect(await screen.findByText(/Scan complete/)).toBeInTheDocument();
  });
});
