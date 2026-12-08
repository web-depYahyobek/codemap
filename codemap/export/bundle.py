"""Context bundle builder (CONTEXT.md + manifest.json), shared by the CLI and the API.

Safety: sensitive files, files with secret findings (stored or detected again at export time),
binaries, generated and oversized files are excluded. No absolute paths and no secret values are
ever written. Source is read from disk through ``safe_join`` and is never executed.
"""

from __future__ import annotations

import hashlib
import json
import posixpath
from collections import defaultdict, deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from codemap import __version__
from codemap.core.models.ids import file_id, normalize_rel_path
from codemap.core.models.types import SCHEMA_VERSION

from .safety import safe_join, secret_lines, validate_rel_path

DEFAULT_MAX_BYTES = 200_000
TOP_FAN_IN = 10
PREVIEW_CHARS = 6000
MAX_TREE_LINES = 400
MAX_EDGE_LINES = 400
MAX_SYMBOLS_PER_FILE = 150

FENCE_LANG = {
    "python": "python", "javascript": "javascript", "typescript": "typescript", "java": "java", "c": "c",
    "cpp": "cpp", "csharp": "csharp", "go": "go", "rust": "rust", "php": "php", "ruby": "ruby", "kotlin": "kotlin",
}


@dataclass
class Bundle:
    project_name: str
    files: list[dict] = field(default_factory=list)  # included: path, language, bytes, lines, reason, sha256
    excluded: list[dict] = field(default_factory=list)  # path, reason
    total_bytes: int = 0
    max_bytes: int = DEFAULT_MAX_BYTES
    markdown: str = ""
    manifest: dict = field(default_factory=dict)

    def preview(self) -> dict[str, Any]:
        md = self.markdown
        if len(md) > PREVIEW_CHARS:
            md = md[:PREVIEW_CHARS] + "\n\n... (preview truncated)\n"
        return {
            "files": [{k: f[k] for k in ("path", "language", "bytes", "lines", "reason")} for f in self.files],
            "excluded": list(self.excluded), "total_bytes": self.total_bytes, "max_bytes": self.max_bytes,
            "markdown_preview": md,
        }

    def full(self) -> dict[str, Any]:
        return {"markdown": self.markdown, "manifest": self.manifest}


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _read(root: Path, path: str) -> bytes | None:
    try:
        p = safe_join(root, path)
        if not p.is_file():
            return None
        return p.read_bytes()
    except (OSError, ValueError):
        return None


def build_bundle(store, project_id: int, focus: list[str] | None = None, max_bytes: int | None = None,
                 include_source: bool = True, depth: int = 1) -> Bundle:
    """Select files, apply exclusions and the byte budget, and render CONTEXT.md + manifest.

    Raises LookupError if the project does not exist, ValueError for invalid parameters.
    """
    overview = store.get_project_overview(project_id)
    if overview is None:
        raise LookupError("project not found")
    root = store.get_project_root(project_id)
    max_bytes = DEFAULT_MAX_BYTES if max_bytes is None else int(max_bytes)
    if max_bytes <= 0:
        raise ValueError("max_bytes must be positive")
    depth = int(depth)
    if not 0 <= depth <= 10:
        raise ValueError("depth must be between 0 and 10")
    name = overview["project"]["name"]
    records = {r["path"]: r for r in store.list_file_records(project_id)}
    secrets = store.secret_paths(project_id)
    metrics = store.file_metrics(project_id)
    import_edges = [e for e in store.list_edges(project_id, ["imports"]) if e["target"].startswith("file:")]
    out_adj: dict[str, set[str]] = defaultdict(set)
    in_adj: dict[str, set[str]] = defaultdict(set)
    for e in import_edges:
        s, t = e["source"][5:], e["target"][5:]
        if s != t:
            out_adj[s].add(t)
            in_adj[t].add(s)

    # ------------------------------------------------------------------ candidate selection
    seeds: list[tuple[str, str]] = []
    if focus:
        for raw in focus:
            norm = validate_rel_path(raw)
            matches = sorted(p for p in records if norm == "." or p == norm or p.startswith(norm + "/"))
            if not matches:
                raise ValueError(f"focus path not found in the index: {norm}")
            seeds += [(p, "focus") for p in matches]
    else:
        entries = sorted(m["node_id"][5:] for m in metrics.values() if m["is_entry_point"])
        seeds += [(p, "entry_point") for p in entries if p in records]
        top = sorted((m for m in metrics.values() if m["fan_in"] > 0), key=lambda m: (-m["fan_in"], m["node_id"]))
        seeds += [(m["node_id"][5:], "top_fan_in") for m in top[:TOP_FAN_IN] if m["node_id"][5:] in records]
        if not seeds:
            parsed = sorted(p for p, r in records.items() if r["scan_status"] == "parsed")
            seeds += [(p, "top_fan_in") for p in parsed[:TOP_FAN_IN]]
    ordered: dict[str, str] = {}
    for p, why in seeds:
        ordered.setdefault(p, why)
    frontier = deque((p, 0) for p in list(ordered))
    while frontier:
        p, d = frontier.popleft()
        if d >= depth:
            continue
        for q in sorted(out_adj.get(p, ())):
            if q not in ordered:
                ordered[q] = "dependency"
                frontier.append((q, d + 1))
        for q in sorted(in_adj.get(p, ())):
            if q not in ordered:
                ordered[q] = "dependant"
                frontier.append((q, d + 1))

    # ------------------------------------------------------------------ exclusions + budget
    bundle = Bundle(project_name=name, max_bytes=max_bytes)
    excluded: dict[str, str] = {}
    contents: dict[str, str] = {}
    for p, r in records.items():  # always warn about sensitive / secret files
        if r["is_sensitive"]:
            excluded[p] = "sensitive"
        elif p in secrets:
            excluded[p] = "secret"
    total = 0
    for p, why in ordered.items():
        r = records.get(p)
        if r is None or p in excluded:
            continue
        if r["skip_reason"] == "binary":
            excluded[p] = "binary"
            continue
        if r["is_generated"] or r["skip_reason"] == "generated":
            excluded[p] = "generated"
            continue
        if r["skip_reason"] == "too_large":
            excluded[p] = "too_large"
            continue
        if r["scan_status"] != "parsed":
            excluded[p] = "unsupported"
            continue
        # Always re-read and re-check the current content for secrets (the index may be stale).
        raw = _read(root, p) if root is not None else None
        if raw is None:
            continue  # file vanished since the scan: skip silently
        text = raw.decode("utf-8", errors="replace")
        if secret_lines(text, p):
            excluded[p] = "secret"
            continue
        size = len(raw)
        if size > max_bytes:
            excluded[p] = "too_large"
            continue
        if total + size > max_bytes:
            excluded[p] = "budget"
            continue
        total += size
        sha = hashlib.sha256(raw).hexdigest()
        if include_source:
            contents[p] = text
        bundle.files.append({"path": p, "language": r["language"], "bytes": size, "lines": int(r["line_count"] or 0),
                             "reason": why, "sha256": sha})
    bundle.total_bytes = total
    bundle.excluded = [{"path": p, "reason": why} for p, why in sorted(excluded.items())]

    # ------------------------------------------------------------------ symbols + edges for included files
    included = {f["path"] for f in bundle.files}
    sym_nodes = [n for n in store.list_nodes(project_id, ["symbol"]) if n["path"] in included]
    sym_nodes.sort(key=lambda n: (n["path"], n["attrs"].get("start_line", 0), n["id"]))
    included_ids = {file_id(p) for p in included} | {n["id"] for n in sym_nodes}
    rel_edges = []
    for e in store.list_edges(project_id, ["imports", "extends", "calls"]):
        src_path = e["source"].split("#", 1)[0].split(":", 1)[1] if ":" in e["source"] else ""
        if e["kind"] == "imports":
            if src_path in included and (e["target"] in included_ids or e["target"].startswith("mod:")):
                rel_edges.append(e)
        elif e["source"] in included_ids and e["target"] in included_ids:
            rel_edges.append(e)
    rel_edges.sort(key=lambda e: (e["kind"] != "imports", e["source"], e["target"]))

    bundle.manifest = _manifest(name, overview, bundle, sym_nodes, rel_edges, include_source)
    bundle.markdown = _markdown(name, overview, bundle, sym_nodes, rel_edges, contents, records, depth)
    return bundle


def _languages(overview: dict) -> list[str]:
    return [l["language"] for l in overview.get("languages", []) if l.get("coverage") != "unsupported"]


def _manifest(name: str, overview: dict, bundle: Bundle, syms: list[dict], edges: list[dict],
              include_source: bool) -> dict:
    return {
        "format": "codemap-context", "format_version": 1, "generated_at": _now(),
        "codemap_version": __version__, "schema_version": SCHEMA_VERSION,
        "project": {"name": name, "languages": _languages(overview)},
        "files": [{
            "path": f["path"], "language": f["language"], "sha256": f["sha256"], "lines": f["lines"],
            "bytes": f["bytes"], "reason": f["reason"],
            "excerpt": {"start_line": 1, "end_line": max(1, f["lines"])} if include_source else None,
        } for f in bundle.files],
        "excluded": list(bundle.excluded),
        "symbols": [{"id": n["id"], "path": n["path"], "kind": n["attrs"].get("symbol_kind"), "name": n["label"],
                     "start_line": n["attrs"].get("start_line"), "end_line": n["attrs"].get("end_line")}
                    for n in syms],
        "edges": [{"source": e["source"], "target": e["target"], "kind": e["kind"], "confidence": e["confidence"],
                   "evidence": dict(e["evidence"])} for e in edges],
        "totals": {"files": len(bundle.files), "bytes": bundle.total_bytes},
    }


def _fence(text: str) -> str:
    longest = 0
    run = 0
    for ch in text:
        run = run + 1 if ch == "`" else 0
        longest = max(longest, run)
    return "`" * max(3, longest + 1)


def _tree_lines(paths: list[str], entry: set[str]) -> list[str]:
    lines: list[str] = []
    seen_dirs: set[str] = set()
    for p in sorted(paths, key=lambda x: (posixpath.dirname(x).casefold(), x.casefold())):
        parts = p.split("/")
        for i in range(1, len(parts)):
            d = "/".join(parts[:i])
            if d not in seen_dirs:
                seen_dirs.add(d)
                lines.append("  " * (i - 1) + parts[i - 1] + "/")
        mark = "  (entry point)" if p in entry else ""
        lines.append("  " * (len(parts) - 1) + parts[-1] + mark)
    return lines


def _markdown(name: str, overview: dict, bundle: Bundle, syms: list[dict], edges: list[dict],
              contents: dict[str, str], records: dict[str, dict], depth: int) -> str:
    counts = overview["counts"]
    out: list[str] = [f"# CODEMAP context: {name}", ""]
    out += [f"> Generated by CODEMAP {__version__} at {_now()} from a static analysis of the project. "
            "Nothing in the project was executed.", ""]
    out += ["## Project overview", ""]
    langs = ", ".join(f"{l['language']} ({l['files']} files, {l['coverage']})" for l in overview["languages"]) or "none"
    out += [f"- Name: {name}", f"- Languages: {langs}",
            f"- Files: {counts['files']} ({counts['parsed_files']} parsed), directories: {counts['directories']}, "
            f"lines: {counts['lines']}",
            f"- Symbols: {counts['symbols']}, graph edges: {counts['edges']}, external modules: "
            f"{counts['external_modules']}",
            f"- This bundle: {len(bundle.files)} file(s), {bundle.total_bytes} bytes of {bundle.max_bytes} budget, "
            f"import depth {depth}"]
    health = overview["health"]
    out += [f"- Health: {health['cycles']} import cycle(s), {health['unused_files']} unused-file candidate(s), "
            f"{health['secrets']} possible secret(s) (values never exported), {health['parse_error_files']} "
            "file(s) with parse errors", ""]

    entry = {e["path"] for e in overview["entry_points"]}
    out += ["## Directory tree (pruned to included files)", "", "```text"]
    tree = _tree_lines([f["path"] for f in bundle.files], entry)
    if len(tree) > MAX_TREE_LINES:
        tree = tree[:MAX_TREE_LINES] + [f"... ({len(tree) - MAX_TREE_LINES} more lines)"]
    out += (tree or ["(no files included)"]) + ["```", ""]

    out += ["## Entry points", ""]
    out += [f"- `{e['path']}` ({e['reason']})" for e in overview["entry_points"]] or ["- none detected"]
    out += [""]

    out += ["## Files in this bundle", "", "| path | language | lines | bytes | why included |",
            "|---|---|---|---|---|"]
    out += [f"| `{f['path']}` | {f['language'] or '-'} | {f['lines']} | {f['bytes']} | {f['reason']} |"
            for f in bundle.files]
    out += [""]

    out += ["## Key symbols", ""]
    by_path: dict[str, list[dict]] = defaultdict(list)
    for n in syms:
        by_path[n["path"]].append(n)
    if not by_path:
        out += ["(no symbols in the included files)", ""]
    for f in bundle.files:
        nodes = by_path.get(f["path"], [])
        if not nodes:
            continue
        out += [f"### `{f['path']}`", ""]
        for n in nodes[:MAX_SYMBOLS_PER_FILE]:
            a = n["attrs"]
            indent = "  " * (a.get("qualified_name") or "").count(".")
            sig = f": `{a['signature']}`" if a.get("signature") else ""
            out.append(f"{indent}- {a.get('symbol_kind')} `{a.get('qualified_name') or n['label']}` "
                       f"(lines {a.get('start_line')}-{a.get('end_line')}){sig}")
        if len(nodes) > MAX_SYMBOLS_PER_FILE:
            out.append(f"- ... {len(nodes) - MAX_SYMBOLS_PER_FILE} more symbols")
        out.append("")

    out += ["## Dependency relationships", "",
            "Format: source -> target (kind, confidence; evidence file:lines). `parsed` = read from the syntax "
            "tree and resolved deterministically; `heuristic` = likely, resolved by name or folder.", ""]
    lines = []
    for e in edges:
        ev = e["evidence"]
        loc = f"{ev['file']}:{ev['start_line']}" + (f"-{ev['end_line']}" if ev["end_line"] != ev["start_line"] else "")
        detail = f" `{e['detail']}`" if e.get("detail") else ""
        lines.append(f"- `{e['source']}` -> `{e['target']}` ({e['kind']}, {e['confidence']}; {loc}){detail}")
    if len(lines) > MAX_EDGE_LINES:
        lines = lines[:MAX_EDGE_LINES] + [f"- ... {len(lines) - MAX_EDGE_LINES} more relationships (see manifest.json)"]
    out += (lines or ["- none"]) + [""]

    out += ["## Source excerpts", ""]
    if not contents:
        out += ["(source not included)", ""]
    for f in bundle.files:
        text = contents.get(f["path"])
        if text is None:
            continue
        n_lines = max(1, f["lines"])
        fence = _fence(text)
        out += [f"### `{f['path']}` (lines 1-{n_lines})", "", f"{fence}{FENCE_LANG.get(f['language'] or '', '')}"]
        out.append(text.rstrip("\n"))
        out += [fence, ""]

    out += ["## Excluded files", ""]
    out += [f"- `{x['path']}`: {x['reason']}" for x in bundle.excluded] or ["- none"]
    out += ["", "Reasons: sensitive = credential/key/env file; secret = a possible secret was detected (value "
            "hidden); binary/generated/too_large/unsupported = not useful as source context; budget = did not fit "
            "in max_bytes.", ""]

    out += ["## Limitations", "",
            "- Static analysis only: no code was executed, so dynamic imports, reflection, dependency injection "
            "and runtime-generated code are not visible.",
            "- `heuristic` relationships (all calls, folder/namespace-based imports, bases resolved by name) may "
            "be wrong; verify them in the source.",
            "- Unused-file and entry-point flags are review candidates, not facts.",
            "- Files with possible secrets and sensitive files are excluded; their contents are not in this bundle.",
            ""]
    return "\n".join(out)


def write_bundle(bundle: Bundle, out_dir: Path) -> tuple[Path, Path]:
    """Write CONTEXT.md and manifest.json into out_dir (created if needed)."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    md = out_dir / "CONTEXT.md"
    mf = out_dir / "manifest.json"
    md.write_text(bundle.markdown, encoding="utf-8", newline="\n")
    mf.write_text(json.dumps(bundle.manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    return md, mf


__all__ = ["Bundle", "build_bundle", "write_bundle", "DEFAULT_MAX_BYTES", "normalize_rel_path"]
