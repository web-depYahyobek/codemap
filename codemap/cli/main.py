"""CODEMAP command line: ``codemap scan``, ``codemap export-context``, ``codemap serve``.

Output is plain ASCII-safe text (stdout is reconfigured to UTF-8 with replacement where possible
so Windows consoles never crash). Secret values are never printed: only kinds, paths and lines.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Optional

import typer

from codemap import __version__

app = typer.Typer(add_completion=False, no_args_is_help=True,
                  help="CODEMAP: local-first codebase map (static analysis only, nothing is executed).")


def _out(text: str = "") -> None:
    typer.echo(text)


def _err(text: str) -> None:
    typer.echo(text, err=True)


def _db(db: Optional[Path]) -> Path:
    from codemap.core.graph.indexer import default_db_path

    return Path(db) if db else default_db_path()


def _check_dir(path: Path) -> Path:
    p = Path(path).expanduser()
    if not p.is_dir():
        _err(f"error: not a directory: {path}")
        raise typer.Exit(code=2)
    return p.resolve()


def _print_summary(s: dict) -> None:
    _out(f"Scanned {s['root_path']}")
    _out(f"  status: {s['status']}   scan id: {s['scan_id']}   project id: {s['project_id']}   "
         f"time: {s['duration_ms']} ms")
    _out(f"  files: {s['files_total']} total, {s['files_parsed']} parsed ({s['files_changed']} changed, "
         f"{s['files_unchanged']} unchanged), {s['files_removed']} removed, {s['files_skipped']} skipped, "
         f"{s['files_unsupported']} unsupported")
    _out(f"  directories: {s['directories']}   symbols: {s['symbols']}   imports: {s['imports']}   "
         f"edges: {s['edges']}   cycles: {s['cycles']}   possible secrets: {s['secrets_found']}")
    langs = s.get("languages") or {}
    if langs:
        _out("")
        _out(f"  {'language':<12} {'files':>7} {'symbols':>8} {'imports':>8} {'parse errors':>13}")
        for lang, v in langs.items():
            _out(f"  {lang:<12} {v['files']:>7} {v['symbols']:>8} {v['imports']:>8} {v['parse_errors']:>13}")
    for w in s.get("warnings") or []:
        _out(f"  warning: {w}")


def _print_list(store, project_id: int) -> None:
    graph = store.get_graph(project_id, level="symbol", include_external=True, include_directories=False,
                            limit=10_000_000)
    by_path: dict[str, list[dict]] = {}
    for n in graph["nodes"]:
        if n["kind"] == "symbol":
            by_path.setdefault(n["path"], []).append(n)
    out_edges: dict[str, list[dict]] = {}
    for e in graph["edges"]:
        if e["kind"] == "contains":
            continue
        src_path = e["source"].split("#", 1)[0].split(":", 1)[1]
        out_edges.setdefault(src_path, []).append(e)
    _out("")
    for n in graph["nodes"]:
        if n["kind"] != "file":
            continue
        a = n["attrs"]
        flags = f"  [{', '.join(n['flags'])}]" if n["flags"] else ""
        _out(f"{n['path']}  ({n['language'] or '-'}, {a.get('lines', 0)} lines, {a.get('status')}){flags}")
        for s in sorted(by_path.get(n["path"], []), key=lambda x: x["attrs"].get("start_line", 0)):
            sa = s["attrs"]
            indent = "  " * (1 + (sa.get("qualified_name") or "").count("."))
            _out(f"{indent}{sa.get('symbol_kind')} {sa.get('qualified_name')}  "
                 f"L{sa.get('start_line')}-{sa.get('end_line')}")
        for e in sorted(out_edges.get(n["path"], []), key=lambda x: (x["kind"], x["evidence"]["start_line"] or 0)):
            src = e["source"].split("#", 1)[1].rsplit("@", 1)[0] + " " if "#" in e["source"] else ""
            _out(f"    {e['kind']}: {src}-> {e['target']}  [{e['confidence']}] line {e['evidence']['start_line']}")


@app.command()
def scan(
    path: Path = typer.Argument(..., help="Project folder to scan."),
    db: Optional[Path] = typer.Option(None, "--db", help="SQLite index (default ~/.codemap/codemap.sqlite)."),
    full: bool = typer.Option(False, "--full", help="Re-parse every file (ignore content hashes)."),
    as_json: bool = typer.Option(False, "--json", help="Print the scan summary as JSON."),
    list_: bool = typer.Option(False, "--list", help="List every file with its symbols and edges."),
) -> None:
    """Scan a project folder and update the index (incremental unless --full)."""
    from codemap.core.graph.indexer import index_project
    from codemap.core.storage import SqliteStore

    root = _check_dir(path)
    dbp = _db(db)
    try:
        summary = index_project(dbp, root, full=full)
    except Exception as exc:
        _err(f"error: scan failed ({type(exc).__name__})")
        raise typer.Exit(code=1)
    if as_json:
        _out(json.dumps(summary, indent=2))
    else:
        _print_summary(summary)
    if list_:
        _print_list(SqliteStore(dbp), summary["project_id"])


@app.command("export-context")
def export_context(
    path: Path = typer.Argument(..., help="Project folder (scanned first if not indexed yet)."),
    out: Path = typer.Option(Path("./codemap-context"), "--out", help="Output folder for CONTEXT.md and manifest.json."),
    focus: Optional[list[str]] = typer.Option(None, "--focus", help="File or folder (relative) to center on. Repeatable."),
    max_bytes: int = typer.Option(200_000, "--max-bytes", help="Byte budget for included source."),
    depth: int = typer.Option(1, "--depth", help="Import hops around the focus to include."),
    yes: bool = typer.Option(False, "--yes", "-y", help="Write without asking for confirmation."),
    preview_only: bool = typer.Option(False, "--preview-only", help="Show the preview and exit without writing."),
    db: Optional[Path] = typer.Option(None, "--db", help="SQLite index (default ~/.codemap/codemap.sqlite)."),
) -> None:
    """Build an AI-agent context bundle (no secrets, no absolute paths)."""
    from codemap.core.graph.indexer import find_project_id, index_project
    from codemap.core.storage import SqliteStore
    from codemap.export import build_bundle, write_bundle

    root = _check_dir(path)
    dbp = _db(db)
    pid = find_project_id(dbp, root)
    store = SqliteStore(dbp)
    if pid is None or store.get_project_overview(pid)["last_scan"] is None:
        _out(f"Project not indexed yet; scanning {root} ...")
        try:
            pid = index_project(dbp, root)["project_id"]
        except Exception as exc:
            _err(f"error: scan failed ({type(exc).__name__})")
            raise typer.Exit(code=1)
    try:
        bundle = build_bundle(store, pid, focus=list(focus) if focus else None, max_bytes=max_bytes, depth=depth)
    except (ValueError, LookupError) as exc:
        _err(f"error: {exc}")
        raise typer.Exit(code=2)
    _out(f"Context bundle preview for '{bundle.project_name}':")
    _out(f"  {len(bundle.files)} file(s), {bundle.total_bytes} of {bundle.max_bytes} bytes")
    for f in bundle.files:
        _out(f"  + {f['path']}  ({f['reason']}, {f['bytes']} bytes)")
    for x in bundle.excluded:
        _out(f"  - {x['path']}  (excluded: {x['reason']})")
    if preview_only:
        return
    if not yes and not typer.confirm(f"Write CONTEXT.md and manifest.json to {out}?", default=False):
        _out("Aborted; nothing written.")
        raise typer.Exit(code=1)
    md, mf = write_bundle(bundle, out)
    _out(f"Wrote {md}")
    _out(f"Wrote {mf}")


@app.command()
def serve(
    host: str = typer.Option("127.0.0.1", "--host", help="Bind address (local only by default)."),
    port: int = typer.Option(8000, "--port", help="Port."),
    db: Optional[Path] = typer.Option(None, "--db", help="SQLite index (default ~/.codemap/codemap.sqlite)."),
) -> None:
    """Run the local API (and the built web UI if web/dist exists)."""
    import uvicorn

    from codemap.api.app import create_app

    if host not in ("127.0.0.1", "localhost", "::1"):
        _err(f"warning: binding to {host} exposes your code index to the network")
    _out(f"CODEMAP {__version__} serving on http://{host}:{port}  (index: {_db(db)})")
    uvicorn.run(create_app(_db(db)), host=host, port=port, log_level="info")


def _utf8_console() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
        except (AttributeError, ValueError, OSError):
            pass


def main() -> None:
    _utf8_console()
    app()


if __name__ == "__main__":
    main()
