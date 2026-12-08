# Decisions log

Owner: **lead**. Short, dated entries. Newest at the bottom.

## 2026-12-07 Step 0

1. **One Python package `codemap/`.** The prompt's `core/`, `api/`, `cli/` folders live inside it
   (`codemap/core/...`, `codemap/api/`, `codemap/cli/`) so `pip install -e .` does not install
   generic top-level packages named `api` or `cli`. `ai/` and `mcp/` are `codemap/ai/` and
   `codemap/mcp/` (README stubs only).
2. **Context export builder** lives in `codemap/export/`, owned by api-agent (shared by CLI and API).
3. **Python 3.12** is used for development (via `uv`); the package supports `>=3.11`.
   Tree-sitter grammars come from the individual PyPI wheels (`tree-sitter-python`, ...), so no
   compiler and no network are needed after installation.
4. **Central index database** at `~/.codemap/codemap.sqlite` (override with `CODEMAP_HOME` or
   `--db`). The scanner never writes into the scanned project.
5. **Node ids are strings** (`file:src/a.py`, `sym:src/a.py#A.run@12`, ...) and are passed to the
   API as the `id` query parameter.
6. **File-level imports graph is the default map**; symbol level is opt-in, because a 1000-file
   project can have tens of thousands of symbols.
7. **Search** covers file paths, symbol names and import strings (SQLite `LIKE`). Full-text
   content search is not in Phase 1.
8. **Dependency manifests** (package.json, Cargo.toml, ...) are not parsed in Phase 1; external
   packages appear as `module` nodes derived from imports. Exception: `package.json` `main`/`bin`
   may be read (as JSON data, never executed) to detect entry points.
9. **npm workspaces**: the root `package.json` declares `web` as a workspace, so `npm install`
   and `npm test` work from the repo root and frontend tests in `tests/web/` resolve `web`'s
   dependencies.
10. **Agents do not commit.** Only the lead runs `git add/commit/push`, after tests pass.
11. **Source preview endpoint** exists for the local UI; lines with detected secrets are redacted
    server-side.
12. The product blueprint `.docx` stays local and is git-ignored.
13. **3 sub-agents instead of 5** (user request during Step 0): scanner-agent (scanner, parsers,
    samples, tests/scanner), backend-agent (graph, storage, api, cli, export, tests/backend),
    ui-agent (web, tests/web). The lead took over the qa role: integration tests, README,
    privacy notes and the supported-languages table.
14. **`go.mod` and `package.json` are read as data** by the indexer: the `module` line for Go
    import resolution and `main`/`bin` for entry points. Nothing in them is executed.
15. **Unused-file rule refinement**: a file reached by an `extends` or `calls` edge from another
    file is not flagged as unused (same-package Java/Kotlin/C# references need no import).
16. In `/graph`, a node's `parent` is `null` when the parent is not in the returned node set, so
    Cytoscape compound parents are always valid.
17. **Browser smoke test found a bug jsdom could not**: Cytoscape forces `position: relative` on
    its container, which cancelled Tailwind's `absolute inset-0` and gave the map canvas 0 px
    height. The container now sits inside an absolute wrapper with explicit `h-full w-full`.
    UI changes that touch layout must be checked in a real browser, not only in Vitest.
18. Verified in headless Chrome: a 1230-file project renders its file map in ~1.2 s with no main
    thread block longer than ~0.6 s (fast folder-grid layout above 300 nodes).
