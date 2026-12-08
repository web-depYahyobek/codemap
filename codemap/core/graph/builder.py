"""Rebuild resolution, nodes, edges, metrics and findings from the stored facts.

Called after every scan. No parsing happens here; the only disk reads are tiny manifest files
(``go.mod`` module line, ``package.json`` main/bin) through the ``read_text`` callback, read as
data and never executed.
"""

from __future__ import annotations

import json
import posixpath
import re
import sqlite3
from collections import defaultdict
from typing import Callable

from codemap.core.models.ids import dir_id, file_id, kind_of, module_id, parent_dir_id
from codemap.core.models.types import Confidence, EdgeKind, NodeKind

from .metrics import entry_reason, find_cycles, is_package_marker, is_test_path
from .resolver import CLASSLIKE, FileFact, ProjectIndex, base_simple_name, resolve_import

PARSED = Confidence.PARSED.value
HEURISTIC = Confidence.HEURISTIC.value
CALLABLE = {"function", "method", "class", "struct"}

ReadText = Callable[[str], "str | None"]


def describe_import(lang: str | None, module: str, kind: str, names: list[str], alias: str | None,
                    is_relative: bool, is_system: bool) -> str:
    """A canonical one-line rendering of an import fact (never raw file text)."""
    names = [n for n in names if n]
    if lang == "python":
        if kind == "from":
            text = f"from {module} import {', '.join(names) or '*'}"
        else:
            text = f"import {module}" + (f" as {alias}" if alias else "")
    elif lang in ("javascript", "typescript"):
        if kind == "require":
            text = f"require('{module}')"
        elif kind == "dynamic":
            text = f"import('{module}')"
        elif names:
            text = f"import {{ {', '.join(names)} }} from '{module}'"
        elif alias:
            text = f"import {alias} from '{module}'"
        else:
            text = f"import '{module}'"
    elif lang in ("java", "kotlin"):
        text = f"import {module}"
    elif lang in ("c", "cpp"):
        text = f"#include <{module}>" if is_system else f'#include "{module}"'
    elif lang == "csharp":
        text = f"using {module};"
    elif lang == "go":
        text = f'import "{module}"'
    elif lang == "rust":
        text = f"mod {module};" if kind in ("mod", "module", "include") else f"use {module};"
    elif lang == "php":
        text = f"{kind} '{module}'" if kind.startswith(("require", "include")) else f"use {module};"
    elif lang == "ruby":
        text = f"require_relative '{module}'" if is_relative else f"require '{module}'"
    else:
        text = f"{kind} {module}"
    return text[:200]


def _go_modules(paths: list[str], read_text: ReadText | None) -> dict[str, str]:
    out: dict[str, str] = {}
    if read_text is None:
        return out
    for p in paths:
        if posixpath.basename(p) != "go.mod":
            continue
        text = read_text(p) or ""
        m = re.search(r"^\s*module\s+(\S+)", text, re.M)
        if m:
            out[posixpath.dirname(p) or "."] = m.group(1).strip('"')
    return out


def _package_json_entries(paths: list[str], read_text: ReadText | None) -> set[str]:
    out: set[str] = set()
    if read_text is None:
        return out
    for p in paths:
        if posixpath.basename(p) != "package.json" or "node_modules/" in p:
            continue
        try:
            data = json.loads(read_text(p) or "{}")
        except (ValueError, TypeError):
            continue
        if not isinstance(data, dict):
            continue
        refs: list[str] = []
        if isinstance(data.get("main"), str):
            refs.append(data["main"])
        b = data.get("bin")
        if isinstance(b, str):
            refs.append(b)
        elif isinstance(b, dict):
            refs.extend(v for v in b.values() if isinstance(v, str))
        base = posixpath.dirname(p)
        for r in refs:
            joined = posixpath.normpath(posixpath.join(base, r) if base else r)
            if not joined.startswith(".."):
                out.add(joined)
    return out


class _EdgeSet:
    def __init__(self) -> None:
        self.edges: dict[tuple[str, str, str], list] = {}

    def add(self, src: str, tgt: str, kind: str, conf: str, ev_file: str, start: int | None,
            end: int | None, detail: str | None = None) -> None:
        key = (src, tgt, kind)
        cur = self.edges.get(key)
        if cur is None:
            self.edges[key] = [conf, ev_file, start, end, detail, 1]
            return
        cur[5] += 1
        if conf == PARSED:
            cur[0] = PARSED
        if start is not None and (cur[2] is None or start < cur[2]):
            cur[1], cur[2], cur[3], cur[4] = ev_file, start, end, detail


def rebuild_graph(conn: sqlite3.Connection, project_id: int, read_text: ReadText | None = None) -> dict:
    """Recompute everything derived from facts for one project. Runs inside the caller's transaction."""
    q = conn.execute
    files = [dict(r) for r in q(
        "SELECT id, path, language, line_count, size_bytes, scan_status, skip_reason, is_generated, "
        "is_sensitive, package, has_main, error_nodes FROM files WHERE project_id=?", (project_id,))]
    files.sort(key=lambda f: f["path"])
    by_fid = {f["id"]: f for f in files}
    dirs = {r[0] for r in q("SELECT path FROM directories WHERE project_id=?", (project_id,))}
    dirs.add(".")
    for f in files:
        d = posixpath.dirname(f["path"])
        while d:
            dirs.add(d)
            d = posixpath.dirname(d)

    symbols = [dict(r) for r in q(
        "SELECT id, file_id, node_id, name, kind, qualified_name, start_line, end_line, parent_node_id, "
        "bases, visibility, signature FROM symbols WHERE project_id=? ORDER BY file_id, start_line, id",
        (project_id,))]
    imports = [dict(r) for r in q(
        "SELECT id, file_id, module, names, alias, kind, line, end_line, is_relative, level, is_system "
        "FROM imports WHERE project_id=? ORDER BY file_id, line, id", (project_id,))]
    calls = [dict(r) for r in q(
        "SELECT file_id, name, receiver, caller_qualified_name, line FROM calls WHERE project_id=? "
        "ORDER BY file_id, line", (project_id,))]
    secret_paths = {r[0] for r in q(
        "SELECT DISTINCT path FROM findings WHERE project_id=? AND category='secret'", (project_id,))}

    syms_by_file: dict[int, list[dict]] = defaultdict(list)
    for s in symbols:
        syms_by_file[s["file_id"]].append(s)

    # ---------------------------------------------------------------- index + resolution
    facts = []
    for f in files:
        top = [s["name"] for s in syms_by_file.get(f["id"], []) if not s["parent_node_id"]]
        facts.append(FileFact(f["path"], f["language"], f["scan_status"], f["package"], top))
    all_paths = [f["path"] for f in files]
    idx = ProjectIndex(facts, go_modules=_go_modules(all_paths, read_text))
    pkg_entries = _package_json_entries(all_paths, read_text)

    edges = _EdgeSet()
    modules: dict[str, tuple[str, str]] = {}  # id -> (language, name)
    imported_files: dict[str, set[str]] = defaultdict(set)  # importer path -> imported paths
    import_updates = []
    import_count: dict[int, int] = defaultdict(int)
    for imp in imports:
        f = by_fid.get(imp["file_id"])
        if f is None:
            continue
        import_count[f["id"]] += 1
        names = json.loads(imp["names"] or "[]")
        targets = resolve_import(
            idx, f["language"], f["path"], imp["module"], kind=imp["kind"], names=names,
            level=imp["level"], is_relative=bool(imp["is_relative"]), is_system=bool(imp["is_system"]))
        detail = describe_import(f["language"], imp["module"], imp["kind"], names, imp["alias"],
                                 bool(imp["is_relative"]), bool(imp["is_system"]))
        src = file_id(f["path"])
        for tgt, conf in targets:
            edges.add(src, tgt, EdgeKind.IMPORTS.value, conf, f["path"], imp["line"], imp["end_line"], detail)
            if tgt.startswith("mod:"):
                _, lang, name = tgt.split(":", 2)
                modules[tgt] = (lang, name)
            else:
                imported_files[f["path"]].add(tgt[len("file:"):])
        first = targets[0] if targets else (None, None)
        import_updates.append((first[0], first[1], imp["id"]))
    conn.executemany("UPDATE imports SET resolved_node_id=?, confidence=? WHERE id=?", import_updates)

    # ---------------------------------------------------------------- contains edges
    for d in sorted(dirs):
        if d == ".":
            continue
        edges.add(parent_dir_id(d), dir_id(d), EdgeKind.CONTAINS.value, PARSED, d, None, None)
    for f in files:
        edges.add(parent_dir_id(f["path"]), file_id(f["path"]), EdgeKind.CONTAINS.value, PARSED,
                  f["path"], 1, max(1, f["line_count"] or 0))
    sym_by_node: dict[str, dict] = {}
    for s in symbols:
        sym_by_node[s["node_id"]] = s
    for s in symbols:
        f = by_fid[s["file_id"]]
        parent = s["parent_node_id"] if s["parent_node_id"] in sym_by_node else file_id(f["path"])
        s["_parent"] = parent
        edges.add(parent, s["node_id"], EdgeKind.CONTAINS.value, PARSED, f["path"], s["start_line"], s["end_line"])

    # ---------------------------------------------------------------- extends edges
    classlike_by_name: dict[str, list[dict]] = defaultdict(list)
    names_in_file: dict[int, dict[str, list[dict]]] = defaultdict(lambda: defaultdict(list))
    for s in symbols:
        names_in_file[s["file_id"]][s["name"]].append(s)
        if s["kind"] in CLASSLIKE:
            classlike_by_name[s["name"]].append(s)
    fid_by_path = {f["path"]: f["id"] for f in files}
    for s in symbols:
        bases = json.loads(s["bases"] or "[]")
        if not bases:
            continue
        f = by_fid[s["file_id"]]
        for raw in bases:
            name = base_simple_name(raw)
            if not name:
                continue
            target, conf = None, None
            same = [c for c in names_in_file[s["file_id"]].get(name, [])
                    if c["kind"] in CLASSLIKE and c["node_id"] != s["node_id"]]
            if same:
                target, conf = same[0], PARSED if len(same) == 1 else HEURISTIC
            if target is None:
                cands = []
                for p in sorted(imported_files.get(f["path"], ())):
                    fid = fid_by_path.get(p)
                    if fid is not None:
                        cands += [c for c in names_in_file[fid].get(name, []) if c["kind"] in CLASSLIKE]
                if cands:
                    target, conf = cands[0], PARSED if len(cands) == 1 else HEURISTIC
            if target is None:
                cands = [c for c in classlike_by_name.get(name, []) if c["node_id"] != s["node_id"]]
                if len(cands) > 1:
                    my_dir = posixpath.dirname(f["path"])
                    near = [c for c in cands if posixpath.dirname(by_fid[c["file_id"]]["path"]) == my_dir]
                    cands = near
                if len(cands) == 1:
                    target, conf = cands[0], HEURISTIC
            if target is not None:
                edges.add(s["node_id"], target["node_id"], EdgeKind.EXTENDS.value, conf, f["path"],
                          s["start_line"], s["start_line"], raw[:200])

    # ---------------------------------------------------------------- calls edges (heuristic)
    qn_index: dict[tuple[int, str], list[dict]] = defaultdict(list)
    for s in symbols:
        qn_index[(s["file_id"], s["qualified_name"])].append(s)
    for c in calls:
        if not c["caller_qualified_name"]:
            continue
        callers = qn_index.get((c["file_id"], c["caller_qualified_name"]))
        if not callers:
            continue
        caller = next((s for s in callers if s["start_line"] <= c["line"] <= s["end_line"]), callers[0])
        f = by_fid[c["file_id"]]
        recv = c["receiver"]
        local = [s for s in names_in_file[c["file_id"]].get(c["name"], []) if s["kind"] in CALLABLE]
        target = None
        if recv in ("self", "this", "cls", "super", "Self"):
            cls_qn = caller["qualified_name"].rsplit(".", 1)[0] if "." in caller["qualified_name"] else None
            in_class = [s for s in local if s["kind"] == "method" and cls_qn
                        and s["qualified_name"].rsplit(".", 1)[0] == cls_qn]
            if len(in_class) == 1:
                target = in_class[0]
            elif len(in_class) == 0:
                methods = [s for s in local if s["kind"] == "method"]
                if len(methods) == 1:
                    target = methods[0]
        else:
            if recv is None and local:
                if len(local) == 1:
                    target = local[0]
                else:
                    funcs = [s for s in local if s["kind"] != "method"]
                    if len(funcs) == 1:
                        target = funcs[0]
            if target is None and not (recv is None and local):
                cands = []
                for p in sorted(imported_files.get(f["path"], ())):
                    fid = fid_by_path.get(p)
                    if fid is not None:
                        cands += [s for s in names_in_file[fid].get(c["name"], [])
                                  if s["kind"] in CALLABLE and (recv is not None or not s["parent_node_id"])]
                if len(cands) == 1:
                    target = cands[0]
                elif not cands and recv is not None and len(local) == 1:
                    target = local[0]
        if target is not None:
            detail = f"{recv}.{c['name']}()" if recv else f"{c['name']}()"
            edges.add(caller["node_id"], target["node_id"], EdgeKind.CALLS.value, HEURISTIC, f["path"],
                      c["line"], c["line"], detail[:200])

    # ---------------------------------------------------------------- metrics
    file_ids = {file_id(f["path"]) for f in files}
    adj: dict[str, set[str]] = defaultdict(set)
    fan_in: dict[str, set[str]] = defaultdict(set)
    fan_out: dict[str, set[str]] = defaultdict(set)
    for (src, tgt, kind), _ in edges.edges.items():
        if kind != "imports" or tgt not in file_ids:
            continue
        adj[src].add(tgt)
        if src != tgt:
            fan_out[src].add(tgt)
            fan_in[tgt].add(src)
    cycles = find_cycles(file_ids, adj)
    in_cycle = {n for cyc in cycles for n in cyc}
    referenced_cross_file: set[str] = set()
    for (src, tgt, kind) in edges.edges:
        if kind in ("extends", "calls"):
            sp, tp = src.split("#", 1)[0][4:], tgt.split("#", 1)[0][4:]
            if sp != tp:
                referenced_cross_file.add(tp)

    metrics_rows = []
    file_flags: dict[str, list[str]] = {}
    entry_points: list[tuple[str, str]] = []
    unused: list[str] = []
    for f in files:
        fid = file_id(f["path"])
        parsed = f["scan_status"] == "parsed"
        reason = entry_reason(f["path"], bool(f["has_main"]), pkg_entries) if parsed else None
        is_unused = (
            parsed and not fan_in.get(fid) and reason is None and not f["is_generated"]
            and not is_test_path(f["path"]) and not is_package_marker(f["path"])
            and f["path"] not in referenced_cross_file and not f["path"].endswith(".d.ts")
        )
        flags = []
        if reason:
            flags.append("entry_point")
            entry_points.append((f["path"], reason))
        if is_unused:
            flags.append("unused")
            unused.append(f["path"])
        if fid in in_cycle:
            flags.append("in_cycle")
        if f["path"] in secret_paths or f["is_sensitive"]:
            flags.append("has_secrets")
        if f["is_generated"]:
            flags.append("generated")
        if (f["error_nodes"] or 0) > 0 or f["scan_status"] == "error":
            flags.append("parse_errors")
        file_flags[f["path"]] = flags
        metrics_rows.append((project_id, fid, len(fan_in.get(fid, ())), len(fan_out.get(fid, ())),
                             1 if reason else 0, reason, 1 if is_unused else 0, 1 if fid in in_cycle else 0))

    # ---------------------------------------------------------------- nodes
    files_per_dir: dict[str, int] = defaultdict(int)
    for f in files:
        files_per_dir[posixpath.dirname(f["path"]) or "."] += 1
    node_rows = []
    for d in sorted(dirs):
        label = posixpath.basename(d) if d != "." else "."
        node_rows.append((project_id, dir_id(d), NodeKind.DIRECTORY.value, label, d, None,
                          None if d == "." else parent_dir_id(d),
                          json.dumps({"files": files_per_dir.get(d, 0)})))
    sym_count: dict[int, int] = defaultdict(int)
    for s in symbols:
        sym_count[s["file_id"]] += 1
    metric_by_id = {m[1]: m for m in metrics_rows}
    for f in files:
        fid = file_id(f["path"])
        m = metric_by_id[fid]
        attrs = {"lines": f["line_count"], "size_bytes": f["size_bytes"], "symbols": sym_count.get(f["id"], 0),
                 "status": f["scan_status"], "_flags": file_flags[f["path"]],
                 "_metrics": {"fan_in": m[2], "fan_out": m[3]}, "_imports": import_count.get(f["id"], 0)}
        node_rows.append((project_id, fid, NodeKind.FILE.value, posixpath.basename(f["path"]), f["path"],
                          f["language"], parent_dir_id(f["path"]), json.dumps(attrs)))
    for s in symbols:
        f = by_fid[s["file_id"]]
        attrs = {"symbol_kind": s["kind"], "qualified_name": s["qualified_name"], "start_line": s["start_line"],
                 "end_line": s["end_line"], "signature": s["signature"], "visibility": s["visibility"]}
        node_rows.append((project_id, s["node_id"], NodeKind.SYMBOL.value, s["name"], f["path"], f["language"],
                          s["_parent"], json.dumps(attrs)))
    for mid, (lang, name) in sorted(modules.items()):
        node_rows.append((project_id, mid, NodeKind.MODULE.value, name, None, lang, None,
                          json.dumps({"external": True})))

    # ---------------------------------------------------------------- findings (non-secret)
    finding_rows = []
    parsed_edge = {k: v[0] for k, v in edges.edges.items() if k[2] == "imports"}
    for cyc in cycles:
        paths = [n[len("file:"):] for n in cyc]
        members = set(cyc)
        confs = [c for (s, t, k), c in parsed_edge.items() if s in members and t in members]
        conf = PARSED if confs and all(c == PARSED for c in confs) else HEURISTIC
        chain = " -> ".join(paths + [paths[0]])
        finding_rows.append((project_id, "cycle", "import_cycle", "warning", paths[0], None,
                             f"Circular import between {len(paths)} file(s): {chain}"[:1000], conf))
    for p in unused:
        finding_rows.append((project_id, "unused_file", "unused_file", "info", p, None,
                             "No project file imports this file (review candidate)", HEURISTIC))
    for f in files:
        if f["scan_status"] == "error":
            finding_rows.append((project_id, "parse_error", "analysis_error", "warning", f["path"], None,
                                 "The file could not be analyzed", PARSED))
        elif (f["error_nodes"] or 0) > 0:
            finding_rows.append((project_id, "parse_error", "syntax_errors", "warning", f["path"], None,
                                 f"{f['error_nodes']} syntax error node(s) while parsing; results may be partial",
                                 PARSED))
        if f["skip_reason"] == "too_large":
            finding_rows.append((project_id, "large_file", "too_large", "info", f["path"], None,
                                 "File exceeds the size limit and was not parsed", PARSED))

    # ---------------------------------------------------------------- write
    conn.execute("DELETE FROM edges WHERE project_id=?", (project_id,))
    conn.execute("DELETE FROM nodes WHERE project_id=?", (project_id,))
    conn.execute("DELETE FROM node_metrics WHERE project_id=?", (project_id,))
    conn.execute("DELETE FROM findings WHERE project_id=? AND category != 'secret'", (project_id,))
    conn.executemany(
        "INSERT OR REPLACE INTO nodes(project_id, id, kind, label, path, language, parent_id, attrs) "
        "VALUES (?,?,?,?,?,?,?,?)", node_rows)
    conn.executemany(
        "INSERT INTO edges(project_id, source_id, target_id, kind, confidence, evidence_file, evidence_start, "
        "evidence_end, detail, weight) VALUES (?,?,?,?,?,?,?,?,?,?)",
        [(project_id, s, t, k, v[0], v[1], v[2], v[3], v[4], v[5])
         for (s, t, k), v in sorted(edges.edges.items(), key=lambda kv: (kv[0][2], kv[0][0], kv[0][1]))])
    conn.executemany(
        "INSERT INTO node_metrics(project_id, node_id, fan_in, fan_out, is_entry_point, entry_reason, is_unused, "
        "in_cycle) VALUES (?,?,?,?,?,?,?,?)", metrics_rows)
    conn.executemany(
        "INSERT INTO findings(project_id, category, kind, severity_hint, path, line, description, confidence) "
        "VALUES (?,?,?,?,?,?,?,?)", finding_rows)
    return {"edges": len(edges.edges), "nodes": len(node_rows), "cycles": len(cycles),
            "modules": len(modules), "unused": len(unused), "entry_points": len(entry_points)}


__all__ = ["rebuild_graph", "describe_import", "kind_of"]
