# CODEMAP

Understand any codebase in minutes. CODEMAP scans your project and turns it into an interactive
map of files, functions and dependencies, so you always see how everything connects. Explore the
structure, trace the impact of changes, and export clean, verified context for your AI coding
agent. Open-source, local-first, works fully offline.

**Phase 1 (this release):** static analysis only. No AI, no API key, no network access.

## What it does

- Scans a local folder **without executing any of its code**, respecting `.gitignore`.
- Extracts files, symbols (functions, classes, methods, ...) and imports for **12 languages**
  with Tree-sitter: Python, JavaScript, TypeScript, Java, C, C++, C#, Go, Rust, PHP, Ruby, Kotlin.
- Builds a dependency graph stored in SQLite. Every edge has a confidence label (`parsed` or
  `heuristic`) and points to the file and lines it comes from.
- Reports fan-in/fan-out, circular dependencies, entry points and unused-file candidates.
- Warns about likely secrets without ever printing their values.
- Shows everything in a VS Code-style web UI: overview, file explorer, interactive code map,
  search, dependency inspector.
- Exports an **agent context bundle** (`CONTEXT.md` + `manifest.json`) for Claude Code and other
  agents. Secrets, binaries and generated files are left out by default.

## Setup

Requirements: Python 3.11+, Node.js 20+.

1. `git clone https://github.com/web-depYahyobek/codemap.git && cd codemap`
2. `python -m venv .venv` and activate it (`.venv\Scripts\activate` on Windows,
   `source .venv/bin/activate` elsewhere)
3. `pip install -e ".[dev]"`
4. `npm install`
5. `npm run build` (builds the web UI into `web/dist`)
6. `codemap scan samples/python-app` (or any folder of yours)
7. `codemap serve`, then open <http://127.0.0.1:8000>

After installation everything works offline.

## CLI

```bash
codemap scan <path> [--full] [--list] [--json] [--db FILE]
codemap export-context <path> [--out ./codemap-context] [--focus src/auth] [--max-bytes 200000] [--yes]
codemap serve [--host 127.0.0.1] [--port 8000] [--db FILE]
```

- `scan` is incremental: only files whose content changed are parsed again. `--full` re-parses
  everything. `--list` prints every file with its symbols and edges.
- `export-context` shows a preview of what will be included and excluded, and asks before
  writing (`--yes` skips the question).
- The index lives in `~/.codemap/codemap.sqlite` (set `CODEMAP_HOME` or `--db` to change it).
  Nothing is written into the scanned project.

## Developing

```bash
npm run dev            # UI with hot reload on http://localhost:5173 (proxies /api to :8000)
codemap serve          # API on http://127.0.0.1:8000 in a second terminal
pytest                 # backend tests
npm test               # frontend tests
```

Open <http://localhost:5173/?mock=1> to try the UI with built-in mock data and no backend.

## Project layout

| Path | Contents |
|---|---|
| `codemap/core/models/` | shared contracts: node/edge types, ids, SQLite schema |
| `codemap/core/scanner/`, `codemap/core/parsers/` | safe file discovery, secret detection, language adapters |
| `codemap/core/graph/`, `codemap/core/storage/` | import resolution, graph, metrics, incremental indexer, SQLite store |
| `codemap/api/`, `codemap/cli/`, `codemap/export/` | FastAPI backend, CLI, context bundle builder |
| `codemap/ai/`, `codemap/mcp/` | reserved extension points (not implemented in Phase 1) |
| `web/` | React + TypeScript + Tailwind + Cytoscape.js UI |
| `samples/` | small sample projects in several languages |
| `tests/` | pytest and Vitest suites |
| `docs/` | contracts, decisions, privacy notes, language table |

## Documentation

- [Supported languages](docs/languages.md)
- [Privacy and safety](docs/privacy.md)
- [Graph schema](docs/graph-schema.md), [REST API](docs/api-contract.md),
  [Parser interface](docs/parser-interface.md)
- [Design decisions](docs/decisions.md)

## Limitations

Static analysis can miss dynamic imports, reflection, generated code, dependency injection and
framework conventions. Edges labelled `heuristic` are likely, not certain. Secret detection is
pattern based and is not a security audit.

## License

MIT, see [LICENSE](LICENSE).
