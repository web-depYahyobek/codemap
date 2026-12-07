# Graph schema (contract, schema version 1)

Owner: **lead**. Code: `codemap/core/models/` (`types.py`, `ids.py`, `scan.py`, `schema.py`, `store.py`).
Agents may not change this file or `core/models/` without the lead.

Static analysis is the source of truth. Every edge has a **confidence** label and **evidence**
(file + line range). Scanned code is never executed.

## Node kinds

| kind | id format | example | label |
|---|---|---|---|
| `directory` | `dir:<path>` (root = `dir:.`) | `dir:src/auth` | `auth` |
| `file` | `file:<path>` | `file:src/auth/login.py` | `login.py` |
| `symbol` | `sym:<path>#<qualified_name>@<start_line>` | `sym:src/auth/login.py#Auth.login@12` | `login` |
| `module` | `mod:<language>:<name>` | `mod:python:requests` | `requests` |

Paths are posix and relative to the project root. Build ids only with `codemap.core.models.ids`.
`module` nodes are external or unresolved import targets (packages, stdlib, system headers).

Symbol kinds (`SymbolKind`): `function`, `method`, `class`, `interface`, `struct`, `enum`,
`trait`, `namespace`, `type`.

## Edge kinds

| kind | source -> target | meaning |
|---|---|---|
| `contains` | directory -> directory, directory -> file, file -> symbol, symbol -> symbol | structure (always `parsed`) |
| `imports` | file -> file, file -> module | import / require / include / use / using |
| `extends` | symbol -> symbol | inheritance or interface implementation |
| `calls` | symbol -> symbol | a call site that likely targets that symbol (always `heuristic`) |

Edges are unique per `(source, target, kind)`. Repeated occurrences increase `weight`; the
evidence of the **first** occurrence (lowest line) is kept.

## Confidence labels

- `parsed`: the fact is read directly from the syntax tree **and** resolved deterministically.
  Examples: `from .models import User` resolving to exactly one file; `#include "util.h"` matching
  a file relative to the including file; a class whose base is declared in the same file or
  imported by an explicit import that resolved; every `contains` edge.
- `heuristic`: syntactically found but resolved by guessing. Examples: a module path that matches
  several candidate files; a C include found only by basename; Java/Kotlin/C# package-to-folder
  mapping; any `calls` edge; base classes resolved by bare name across the project.

Unresolvable imports become `file -> module` edges with confidence `parsed` (the import itself is
a fact; the target is simply outside the project).

## Evidence

`evidence_file` is the file where the relationship is written (posix relative path).
`evidence_start`/`evidence_end` are 1-based inclusive lines.

- `imports`: the import statement lines in the importing file.
- `extends`: the declaration line(s) of the subclass.
- `calls`: the call line.
- `contains` file -> symbol / symbol -> symbol: the child symbol's line range.
- `contains` directory -> file: the file, lines `1..line_count`.
- `contains` directory -> directory: the child directory path, lines `NULL` (the only edge type
  without a line range, because a directory has no lines).

## SQLite tables

Exact DDL: `codemap/core/models/schema.py`. Summary:

| table | purpose |
|---|---|
| `meta` | `schema_version`, `scanner_version` |
| `projects` | one row per scanned root (`root_path` absolute, unique) |
| `scans` | scan lifecycle: `running` / `completed` / `failed`, JSON `summary` |
| `files` | every discovered file: language, lines, size, `content_hash`, `scan_status`, flags |
| `directories` | every visited directory |
| `symbols` | declarations with line ranges, parent, raw `bases` |
| `imports` | raw import facts + `resolved_node_id` + `confidence` |
| `calls` | raw call sites (resolved into `calls` edges heuristically) |
| `nodes` | normalized graph nodes (all kinds) |
| `edges` | normalized graph edges with confidence and evidence |
| `node_metrics` | fan-in/out, entry point, unused, in-cycle flags (file nodes) |
| `findings` | secrets (kind + path + line only), cycles, unused files, parse errors |

Default database: `$CODEMAP_HOME/codemap.sqlite`, else `~/.codemap/codemap.sqlite`. One database
holds many projects. The scanner never writes into the scanned folder.

## Metrics (file level, `imports` edges between project files only)

- `fan_in`: number of distinct project files importing this file.
- `fan_out`: number of distinct project files this file imports.
- **circular dependencies**: strongly connected components of size > 1 in the file import graph
  (plus self-imports). Each cycle is reported as an ordered path of file ids.
- **entry points** (heuristic): `has_main` from the parser, or names such as `main.*`,
  `__main__.py`, `index.*`, `app.*`, `server.*`, `manage.py`, `cli.*`, `Program.cs`, or files
  referenced by `package.json` `main`/`bin`. `entry_reason` says which rule matched.
- **unused files** (heuristic, "review candidate"): parsed source files with `fan_in == 0` that are
  not entry points, not tests (`test_*`, `*_test.*`, `*.test.*`, `*.spec.*`, `tests/`, `__tests__/`),
  and not package markers (`__init__.py`, `mod.rs`, `index.*`).

## Incremental re-scan

A file is re-parsed only if its `content_hash` (sha256 of raw bytes) changed or it is new.
Removed files are deleted with their symbols/imports/calls. Resolution, nodes, edges, metrics
and findings are rebuilt from the stored facts after every scan (cheap, no parsing).
`full=True` re-parses everything. Bumping `SCHEMA_VERSION` forces a rebuild.

## Indexer API (`codemap.core.graph.indexer`)

```python
start_scan(db_path, root, full=False) -> (project_id, scan_id)
run_scan(db_path, root, scan_id, config=None, full=False, progress=None) -> ScanSummary
index_project(db_path, root, config=None, full=False, progress=None) -> ScanSummary
default_db_path() -> Path
```

### ScanSummary (stored in `scans.summary`, returned by the CLI and API)

```json
{
  "scan_id": 3, "project_id": 1, "status": "completed",
  "root_path": "/home/me/code/python-app", "full_rescan": false,
  "files_total": 42, "files_parsed": 30, "files_changed": 2, "files_unchanged": 28,
  "files_removed": 1, "files_skipped": 4, "files_unsupported": 8,
  "directories": 9, "symbols": 210, "imports": 95, "edges": 512,
  "languages": {"python": {"files": 28, "symbols": 200, "imports": 90, "parse_errors": 0}},
  "secrets_found": 1, "cycles": 1, "duration_ms": 431, "warnings": []
}
```

## Store API (`codemap.core.storage.SqliteStore(db_path)`)

Implements `codemap.core.models.store.GraphStore`. Each read method returns exactly the response
body documented in `docs/api-contract.md`, or `None` when the project/node does not exist.
