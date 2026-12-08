# Privacy and safety

CODEMAP is local-first. Phase 1 has **no AI, no telemetry and no network access**.

## What CODEMAP does with your code

- **Reads** files under the folder you scan, as plain bytes. It never runs, imports, compiles or
  evaluates them, and never follows instructions written inside them.
- **Stores** an index (paths, line counts, hashes, symbols, imports, graph edges, findings) in a
  local SQLite file: `~/.codemap/codemap.sqlite` by default (`CODEMAP_HOME` or `--db` to change).
  Source text is **not** stored in the index.
- **Never writes** into the scanned folder.
- **Serves** its API only on `127.0.0.1` unless you pass another `--host` yourself.

## What it skips

`.gitignore` and `.codemapignore` patterns, dependency and build folders (`node_modules`, `.venv`,
`dist`, `build`, `target`, `vendor`, ...), binaries, files over 1 MB, and generated files
(minified bundles, lockfiles, protobuf output, files marked "generated"). Symlinks are not followed.

## Secrets

The scanner looks for likely secrets (cloud keys, private keys, tokens, passwords assigned in
code) and for sensitive files (`.env`, `*.pem`, `id_rsa`, ...).

- Findings record only the **kind, file and line**. The value is never stored, logged, printed,
  returned by the API, or written to an export.
- The source preview in the UI replaces lines with a finding by `[secret redacted by CODEMAP]`.
- Context exports **exclude** sensitive files and every file with a secret finding by default.

Detection is pattern based: it can miss secrets and can flag harmless strings. A clean report is
not a guarantee that a project contains no secrets.

## Context export

`codemap export-context` shows a preview (included files, excluded files and why, total size)
and asks before writing anything. The bundle (`CONTEXT.md` + `manifest.json`) contains relative
paths only. You decide whether to share it with an AI agent.

## Limits of static analysis

Edges are labelled `parsed` (read from the syntax tree and resolved deterministically) or
`heuristic` (resolved by name or by guessing). Static analysis can miss dynamic imports,
reflection, generated code, dependency injection and framework conventions.
