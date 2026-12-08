# REST API contract (v1)

Owner: **lead**. Implementation: **api-agent** (`codemap/api/`), data from `GraphStore`
(`codemap/core/models/store.py`, implemented by graph-agent). Consumer: **ui-agent** (`web/`).

- Base path: `/api`. JSON only. Server binds to `127.0.0.1` by default (local-first).
- App factory: `codemap.api.app.create_app(db_path: Path | None = None) -> FastAPI`
  (`None` = `default_db_path()`). `codemap serve` runs it with uvicorn and, if `web/dist` exists,
  serves the built UI at `/`.
- CORS: allow `http://localhost:5173` and `http://127.0.0.1:5173` (Vite dev server).
- Errors: FastAPI default `{"detail": "message"}`. `404` unknown project/scan/node/file,
  `400` invalid parameters or path, `409` a scan for the same project is already running.
- Node ids contain `:`, `/`, `#`, `@`, so they are passed as the **query parameter** `id`
  (URL-encoded), never as a path segment.
- No response ever contains a secret value. Source text returned to the local UI has lines with
  detected secrets replaced by `"[secret redacted by CODEMAP]"`.

## Common shapes

### Node

```json
{"id": "file:src/app/main.py", "kind": "file", "label": "main.py", "path": "src/app/main.py",
 "language": "python", "parent": "dir:src/app",
 "attrs": {"lines": 120, "size_bytes": 3512, "symbols": 6, "status": "parsed"},
 "metrics": {"fan_in": 0, "fan_out": 3},
 "flags": ["entry_point"]}
```

```json
{"id": "sym:src/app/models.py#User.save@14", "kind": "symbol", "label": "save",
 "path": "src/app/models.py", "language": "python", "parent": "sym:src/app/models.py#User@5",
 "attrs": {"symbol_kind": "method", "qualified_name": "User.save", "start_line": 14,
           "end_line": 22, "signature": "def save(self) -> None", "visibility": null},
 "metrics": null, "flags": []}
```

```json
{"id": "mod:python:requests", "kind": "module", "label": "requests", "path": null,
 "language": "python", "parent": null, "attrs": {"external": true}, "metrics": null, "flags": []}
```

```json
{"id": "dir:src/app", "kind": "directory", "label": "app", "path": "src/app", "language": null,
 "parent": "dir:src", "attrs": {"files": 4}, "metrics": null, "flags": []}
```

`flags` values: `entry_point`, `unused` (review candidate), `in_cycle`, `has_secrets`,
`generated`, `parse_errors`.

### Edge

```json
{"id": "e:42", "source": "file:src/app/main.py", "target": "file:src/app/models.py",
 "kind": "imports", "confidence": "parsed",
 "evidence": {"file": "src/app/main.py", "start_line": 3, "end_line": 3},
 "detail": "from .models import User", "weight": 1}
```

`kind`: `imports | calls | contains | extends`. `confidence`: `parsed | heuristic`.
`evidence.start_line`/`end_line` are `null` only for directory -> directory `contains` edges.

## Endpoints

### `GET /api/health`
```json
{"status": "ok", "version": "0.1.0", "schema_version": 1, "db_path": "C:/Users/me/.codemap/codemap.sqlite"}
```

### `GET /api/projects`
```json
{"projects": [{"id": 1, "name": "python-app", "root_path": "/home/me/code/python-app",
  "languages": ["python"], "last_scanned_at": "2026-12-07T21:03:11Z", "files": 42, "symbols": 210}]}
```

### `POST /api/scans` (start a scan; runs in a background thread)
Request:
```json
{"path": "/home/me/code/python-app", "full": false}
```
`path` must be an existing directory (resolved, absolute). Response `202`:
```json
{"scan_id": 3, "project_id": 1, "status": "running"}
```

### `GET /api/scans/{scan_id}`
```json
{"scan_id": 3, "project_id": 1, "status": "completed", "started_at": "2026-12-07T21:03:10Z",
 "completed_at": "2026-12-07T21:03:11Z", "progress": {"phase": "done", "done": 42, "total": 42},
 "summary": { "...": "ScanSummary, see docs/graph-schema.md" }, "error": null}
```
`status`: `running | completed | failed`. While running `summary` is `null` and `progress` updates
(`phase`: `discover | parse | resolve | metrics | done`).

### `GET /api/projects/{project_id}` (overview)
```json
{
  "project": {"id": 1, "name": "python-app", "root_path": "/home/me/code/python-app",
              "created_at": "2026-12-07T20:00:00Z", "last_scanned_at": "2026-12-07T21:03:11Z"},
  "counts": {"files": 42, "parsed_files": 30, "directories": 9, "symbols": 210, "edges": 512,
             "external_modules": 12, "lines": 4100},
  "languages": [{"language": "python", "files": 28, "lines": 3900, "symbols": 200, "imports": 90,
                 "parse_errors": 0, "coverage": "parsed"}],
  "entry_points": [{"id": "file:src/app/main.py", "path": "src/app/main.py", "reason": "has_main"}],
  "health": {"cycles": 1, "unused_files": 2, "secrets": 1, "parse_error_files": 0,
             "largest_files": [{"id": "file:src/app/big.py", "path": "src/app/big.py", "lines": 900}],
             "top_fan_in": [{"id": "file:src/app/models.py", "path": "src/app/models.py", "fan_in": 7}]},
  "last_scan": { "...": "ScanSummary" }
}
```
`coverage`: `parsed` (adapter available and used), `partial` (some files had parse errors),
`unsupported` (counted only).

### `GET /api/projects/{project_id}/tree`
```json
{"name": "python-app", "path": ".", "type": "directory", "id": "dir:.",
 "children": [
   {"name": "src", "path": "src", "type": "directory", "id": "dir:src", "children": [
     {"name": "main.py", "path": "src/main.py", "type": "file", "id": "file:src/main.py",
      "language": "python", "lines": 120, "size_bytes": 3512, "symbols": 6, "imports": 3,
      "status": "parsed", "flags": ["entry_point"]}
   ]}
 ]}
```
Directories first, then files, both sorted by name (case-insensitive).

### `GET /api/projects/{project_id}/graph`
Query: `level=file|symbol` (default `file`), `language` (repeatable), `path_prefix`,
`edge_kinds` (comma list, default `imports` for file level, `contains,extends,calls,imports` for
symbol level), `include_external=false`, `include_directories=true`, `limit=5000` (max nodes).
```json
{"level": "file",
 "nodes": [ "Node", "..." ],
 "edges": [ "Edge", "..." ],
 "truncated": false, "total_nodes": 57, "total_edges": 88}
```
With `include_directories=true`, directory nodes are included and file nodes keep `parent`
pointing at their directory (for Cytoscape compound grouping); `contains` edges between
directories/files are **not** listed (the `parent` field expresses them).
Edges are only returned when both endpoints are in `nodes`.

### `GET /api/projects/{project_id}/node?id=<node_id>`
```json
{"node": "Node",
 "symbols": [ "Node (symbol)", "..." ],
 "imports": [{"module": "./models", "line": 3, "kind": "from", "names": ["User"],
              "resolved": "file:src/app/models.py", "confidence": "parsed"}],
 "incoming": [{"edge": "Edge", "node": "Node"}],
 "outgoing": [{"edge": "Edge", "node": "Node"}],
 "findings": [ "Finding", "..." ]}
```
`symbols` and `imports` are filled for file nodes (`[]` otherwise). `incoming`/`outgoing` list
non-`contains` edges (plus `contains` from a file to its top-level symbols in `outgoing`).

### `GET /api/projects/{project_id}/dependencies?id=<node_id>&direction=in|out|both&depth=1`
Transitive traversal over `imports` (file level) or `calls`/`extends` (symbol level), `depth`
1..10 (default 1). `direction=in` = dependants (change impact). The root node itself is not listed in `nodes`.
```json
{"root": "file:src/app/models.py", "direction": "in", "depth": 2,
 "nodes": [{"node": "Node", "distance": 1}],
 "edges": [ "Edge", "..." ]}
```

### `GET /api/projects/{project_id}/source?path=<rel_path>`
Validated with `safe_join`; only files that exist in the index. Max 1 MB.
```json
{"path": "src/app/main.py", "language": "python", "lines": 120,
 "content": "import os\n...", "redacted_lines": [7], "truncated": false}
```

### `GET /api/projects/{project_id}/search?q=<text>&kind=file,symbol,import&language=python&limit=50`
Case-insensitive substring match; exact matches ranked first, then prefix, then substring.
```json
{"query": "user", "total": 3, "results": [
  {"type": "symbol", "id": "sym:src/app/models.py#User@5", "label": "User", "path": "src/app/models.py",
   "language": "python", "line": 5, "symbol_kind": "class", "context": "class User(Base):"},
  {"type": "file", "id": "file:src/app/users.py", "label": "users.py", "path": "src/app/users.py",
   "language": "python", "line": null, "symbol_kind": null, "context": null},
  {"type": "import", "id": "file:src/app/main.py", "label": "./models", "path": "src/app/main.py",
   "language": "python", "line": 3, "symbol_kind": null, "context": "from .models import User"}
]}
```

### `GET /api/projects/{project_id}/metrics`
```json
{"files": [{"id": "file:src/app/models.py", "path": "src/app/models.py", "fan_in": 7, "fan_out": 1}],
 "cycles": [{"nodes": ["file:src/a.py", "file:src/b.py"],
             "edges": [ "Edge", "..." ]}],
 "entry_points": [{"id": "file:src/app/main.py", "path": "src/app/main.py", "reason": "has_main"}],
 "unused_files": [{"id": "file:src/app/old.py", "path": "src/app/old.py",
                   "reason": "no project file imports it (review candidate)"}]}
```
`files` sorted by `fan_in` desc then path.
`reason` for entry points: `has_main` (parser found a program entry), `filename` (conventional
name such as `main.*`, `index.*`, `app.*`) or `package.json` (`main`/`bin` field).
Validation errors return `400` with `{"detail": "..."}` (not FastAPI's 422).

### `GET /api/projects/{project_id}/findings`
```json
{"findings": [{"id": 1, "category": "secret", "kind": "aws_access_key", "severity_hint": "high",
  "path": "config/settings.py", "line": 12,
  "description": "Possible AWS access key (value hidden)", "confidence": "heuristic"}]}
```

### `POST /api/projects/{project_id}/export/preview`
Request (all optional):
```json
{"focus": ["src/app/auth"], "max_bytes": 200000, "include_source": true, "depth": 1}
```
`focus`: files or folders to center on (default: entry points + highest fan-in files);
`depth`: how many import hops around the focus to include.
Response:
```json
{"files": [{"path": "src/app/auth/login.py", "language": "python", "bytes": 2100, "lines": 80,
            "reason": "focus"}],
 "excluded": [{"path": ".env", "reason": "sensitive"},
              {"path": "src/app/config.py", "reason": "secret"}],
 "total_bytes": 18300, "max_bytes": 200000,
 "markdown_preview": "# CODEMAP context: python-app\n..."}
```
`reason` (included): `focus | dependency | dependant | entry_point | top_fan_in`.
`reason` (excluded): `sensitive | secret | binary | generated | too_large | budget | unsupported`.

### `POST /api/projects/{project_id}/export`
Same request body. Returns the full bundle (nothing is written by the API):
```json
{"markdown": "# CODEMAP context: python-app\n...", "manifest": { "...": "see below" }}
```

## Context bundle format

The CLI (`codemap export-context`) writes the same bundle to `<out>/CONTEXT.md` and
`<out>/manifest.json` (default `<out>` = `./codemap-context`) after showing the preview and
asking for confirmation (`--yes` skips the prompt).

`CONTEXT.md` sections: project overview (name, languages, counts), directory tree (pruned),
entry points, key symbols per included file (signatures + line ranges), dependency relationships
(edges with confidence + evidence), source excerpts (fenced code with path and line numbers),
excluded files with reasons, and a "limitations" note (static analysis only).

`manifest.json`:
```json
{"format": "codemap-context", "format_version": 1, "generated_at": "2026-12-07T21:10:00Z",
 "codemap_version": "0.1.0", "schema_version": 1,
 "project": {"name": "python-app", "languages": ["python"]},
 "files": [{"path": "src/app/auth/login.py", "language": "python", "sha256": "ab12...",
            "lines": 80, "bytes": 2100, "reason": "focus", "excerpt": {"start_line": 1, "end_line": 80}}],
 "excluded": [{"path": ".env", "reason": "sensitive"}],
 "symbols": [{"id": "sym:...", "path": "...", "kind": "function", "name": "login",
              "start_line": 10, "end_line": 30}],
 "edges": [{"source": "file:...", "target": "file:...", "kind": "imports", "confidence": "parsed",
            "evidence": {"file": "...", "start_line": 3, "end_line": 3}}],
 "totals": {"files": 12, "bytes": 18300}}
```
The manifest never contains absolute paths or secret values. Files with any secret finding,
sensitive files, binaries and generated files are excluded by default.
