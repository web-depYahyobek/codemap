"""SqliteStore: read side of the index. Every public read returns exactly the JSON bodies
documented in docs/api-contract.md (or ``None`` when the project/node does not exist).

Thread safety: every call opens its own connection (see ``db.connect``).
"""

from __future__ import annotations

import json
import sqlite3
from collections import defaultdict
from pathlib import Path
from typing import Any, Iterable

from codemap.core.models.ids import ROOT_DIR_ID, kind_of, normalize_rel_path
from codemap.core.models.store import JSON

from .db import connect, ensure_schema

FILE_DEFAULT_KINDS = ("imports",)
SYMBOL_DEFAULT_KINDS = ("contains", "extends", "calls", "imports")
VALID_EDGE_KINDS = {"imports", "calls", "contains", "extends"}
SEVERITY_ORDER = {"high": 0, "warning": 1, "info": 2}
UNUSED_REASON = "no project file imports it (review candidate)"


def node_from_row(row: sqlite3.Row | dict) -> JSON:
    attrs = json.loads(row["attrs"] or "{}")
    flags = attrs.pop("_flags", [])
    metrics = attrs.pop("_metrics", None)
    for k in [k for k in attrs if k.startswith("_")]:
        attrs.pop(k)
    return {
        "id": row["id"], "kind": row["kind"], "label": row["label"], "path": row["path"],
        "language": row["language"], "parent": row["parent_id"], "attrs": attrs,
        "metrics": metrics, "flags": list(flags),
    }


def edge_from_row(row: sqlite3.Row | dict) -> JSON:
    return {
        "id": f"e:{row['id']}", "source": row["source_id"], "target": row["target_id"], "kind": row["kind"],
        "confidence": row["confidence"],
        "evidence": {"file": row["evidence_file"], "start_line": row["evidence_start"],
                     "end_line": row["evidence_end"]},
        "detail": row["detail"], "weight": row["weight"],
    }


def finding_from_row(row: sqlite3.Row | dict) -> JSON:
    return {
        "id": row["id"], "category": row["category"], "kind": row["kind"], "severity_hint": row["severity_hint"],
        "path": row["path"], "line": row["line"], "description": row["description"],
        "confidence": row["confidence"],
    }


def _chunks(items: list, n: int = 500):
    for i in range(0, len(items), n):
        yield items[i:i + n]


def _like_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _norm_prefix(prefix: str | None) -> str | None:
    if prefix is None:
        return None
    p = normalize_rel_path(prefix)
    return None if p == "." else p


def _in_prefix(path: str | None, prefix: str | None) -> bool:
    if prefix is None:
        return True
    if path is None:
        return False
    return path == prefix or path.startswith(prefix + "/")


def _ancestor_dirs(path: str) -> list[str]:
    """dir ids from the root down to the file's directory."""
    parts = path.split("/")[:-1]
    out = [ROOT_DIR_ID]
    for i in range(1, len(parts) + 1):
        out.append("dir:" + "/".join(parts[:i]))
    return out


class SqliteStore:
    """GraphStore implementation over the SQLite index."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)
        ensure_schema(self.db_path)

    def _conn(self):
        return connect(self.db_path)

    # ================================================================== projects and scans

    def list_projects(self) -> list[JSON]:
        with self._conn() as c:
            rows = c.execute("SELECT * FROM projects ORDER BY display_name COLLATE NOCASE, id").fetchall()
            files = dict(c.execute("SELECT project_id, COUNT(*) FROM files GROUP BY project_id").fetchall())
            syms = dict(c.execute("SELECT project_id, COUNT(*) FROM symbols GROUP BY project_id").fetchall())
        return [{
            "id": r["id"], "name": r["display_name"], "root_path": r["root_path"],
            "languages": json.loads(r["detected_languages"] or "[]"), "last_scanned_at": r["last_scanned_at"],
            "files": files.get(r["id"], 0), "symbols": syms.get(r["id"], 0),
        } for r in rows]

    def find_project(self, root_path: str) -> JSON | None:
        with self._conn() as c:
            r = c.execute("SELECT id FROM projects WHERE root_path=?", (root_path,)).fetchone()
        return {"id": r[0]} if r else None

    def _project(self, c: sqlite3.Connection, project_id: int) -> sqlite3.Row | None:
        return c.execute("SELECT * FROM projects WHERE id=?", (project_id,)).fetchone()

    def _last_summary(self, c: sqlite3.Connection, project_id: int) -> JSON | None:
        r = c.execute("SELECT summary FROM scans WHERE project_id=? AND status='completed' AND summary IS NOT NULL "
                      "ORDER BY id DESC LIMIT 1", (project_id,)).fetchone()
        return json.loads(r[0]) if r else None

    def get_scan(self, scan_id: int) -> JSON | None:
        with self._conn() as c:
            r = c.execute("SELECT * FROM scans WHERE id=?", (scan_id,)).fetchone()
        if r is None:
            return None
        summary = json.loads(r["summary"]) if r["summary"] else None
        if r["status"] == "completed":
            n = (summary or {}).get("files_total", 0)
            progress = {"phase": "done", "done": n, "total": n}
        elif r["status"] == "running":
            progress = {"phase": "discover", "done": 0, "total": 0}
        else:
            progress = {"phase": "done", "done": 0, "total": 0}
        return {
            "scan_id": r["id"], "project_id": r["project_id"], "status": r["status"],
            "started_at": r["started_at"], "completed_at": r["completed_at"], "progress": progress,
            "summary": summary if r["status"] == "completed" else None, "error": r["error"],
        }

    def get_project_overview(self, project_id: int) -> JSON | None:
        with self._conn() as c:
            p = self._project(c, project_id)
            if p is None:
                return None
            q = lambda sql, *a: c.execute(sql, (project_id, *a))  # noqa: E731
            files = [dict(r) for r in q(
                "SELECT path, language, line_count, scan_status, error_nodes FROM files WHERE project_id=?")]
            n_dirs = q("SELECT COUNT(*) FROM directories WHERE project_id=?").fetchone()[0]
            n_syms = q("SELECT COUNT(*) FROM symbols WHERE project_id=?").fetchone()[0]
            n_edges = q("SELECT COUNT(*) FROM edges WHERE project_id=?").fetchone()[0]
            n_mods = q("SELECT COUNT(*) FROM nodes WHERE project_id=? AND kind='module'").fetchone()[0]
            sym_by_lang = dict(q("SELECT f.language, COUNT(*) FROM symbols s JOIN files f ON f.id=s.file_id "
                                 "WHERE s.project_id=? GROUP BY f.language").fetchall())
            imp_by_lang = dict(q("SELECT f.language, COUNT(*) FROM imports i JOIN files f ON f.id=i.file_id "
                                 "WHERE i.project_id=? GROUP BY f.language").fetchall())
            metrics = [dict(r) for r in q("SELECT * FROM node_metrics WHERE project_id=?")]
            fcounts = dict(q("SELECT category, COUNT(*) FROM findings WHERE project_id=? GROUP BY category").fetchall())
            last = self._last_summary(c, project_id)
        langs: dict[str, dict[str, Any]] = {}
        for f in files:
            lang = f["language"]
            if not lang:
                continue
            d = langs.setdefault(lang, {"language": lang, "files": 0, "lines": 0, "symbols": 0, "imports": 0,
                                        "parse_errors": 0, "_parsed": 0})
            d["files"] += 1
            d["lines"] += f["line_count"] or 0
            if f["scan_status"] == "parsed":
                d["_parsed"] += 1
            if (f["error_nodes"] or 0) > 0 or f["scan_status"] == "error":
                d["parse_errors"] += 1
        languages = []
        for lang, d in sorted(langs.items(), key=lambda kv: (-kv[1]["files"], kv[0])):
            d["symbols"] = sym_by_lang.get(lang, 0)
            d["imports"] = imp_by_lang.get(lang, 0)
            parsed = d.pop("_parsed")
            d["coverage"] = "unsupported" if parsed == 0 else ("partial" if d["parse_errors"] else "parsed")
            languages.append(d)
        entry = sorted((m for m in metrics if m["is_entry_point"]), key=lambda m: m["node_id"])
        largest = sorted(files, key=lambda f: (-(f["line_count"] or 0), f["path"]))[:5]
        top_in = sorted((m for m in metrics if m["fan_in"] > 0), key=lambda m: (-m["fan_in"], m["node_id"]))[:5]
        return {
            "project": {"id": p["id"], "name": p["display_name"], "root_path": p["root_path"],
                        "created_at": p["created_at"], "last_scanned_at": p["last_scanned_at"]},
            "counts": {"files": len(files), "parsed_files": sum(1 for f in files if f["scan_status"] == "parsed"),
                       "directories": n_dirs, "symbols": n_syms, "edges": n_edges, "external_modules": n_mods,
                       "lines": sum(f["line_count"] or 0 for f in files)},
            "languages": languages,
            "entry_points": [{"id": m["node_id"], "path": m["node_id"][5:], "reason": m["entry_reason"]}
                             for m in entry],
            "health": {
                "cycles": fcounts.get("cycle", 0), "unused_files": fcounts.get("unused_file", 0),
                "secrets": fcounts.get("secret", 0), "parse_error_files": fcounts.get("parse_error", 0),
                "largest_files": [{"id": "file:" + f["path"], "path": f["path"], "lines": f["line_count"]}
                                  for f in largest],
                "top_fan_in": [{"id": m["node_id"], "path": m["node_id"][5:], "fan_in": m["fan_in"]}
                               for m in top_in],
            },
            "last_scan": last,
        }

    # ================================================================== structure

    def get_tree(self, project_id: int) -> JSON | None:
        with self._conn() as c:
            p = self._project(c, project_id)
            if p is None:
                return None
            rows = c.execute("SELECT * FROM nodes WHERE project_id=? AND kind IN ('directory','file')",
                             (project_id,)).fetchall()
        children: dict[str | None, list[JSON]] = defaultdict(list)
        dirs: dict[str, JSON] = {}
        for r in rows:
            n = node_from_row(r)
            if n["kind"] == "directory":
                entry = {"name": n["label"], "path": n["path"], "type": "directory", "id": n["id"], "children": []}
                dirs[n["id"]] = entry
            else:
                a = json.loads(r["attrs"] or "{}")
                entry = {"name": n["label"], "path": n["path"], "type": "file", "id": n["id"],
                         "language": n["language"], "lines": a.get("lines", 0), "size_bytes": a.get("size_bytes", 0),
                         "symbols": a.get("symbols", 0), "imports": a.get("_imports", 0),
                         "status": a.get("status"), "flags": n["flags"]}
            children[n["parent"]].append(entry)
        root = dirs.get(ROOT_DIR_ID) or {"name": ".", "path": ".", "type": "directory", "id": ROOT_DIR_ID,
                                          "children": []}
        for did, d in dirs.items():
            kids = children.get(did, [])
            kids.sort(key=lambda e: (0 if e["type"] == "directory" else 1, e["name"].casefold(), e["name"]))
            d["children"] = kids
        root["name"] = p["display_name"]
        root["path"] = "."
        return root

    def _load_nodes(self, c: sqlite3.Connection, project_id: int, kinds: Iterable[str]) -> list[sqlite3.Row]:
        kinds = list(kinds)
        marks = ",".join("?" * len(kinds))
        return c.execute(f"SELECT * FROM nodes WHERE project_id=? AND kind IN ({marks})",
                         (project_id, *kinds)).fetchall()

    def get_graph(self, project_id: int, level: str = "file", languages: Iterable[str] | None = None,
                  path_prefix: str | None = None, edge_kinds: Iterable[str] | None = None,
                  include_external: bool = False, include_directories: bool = True, limit: int = 5000) -> JSON | None:
        if level not in ("file", "symbol"):
            raise ValueError("level must be 'file' or 'symbol'")
        kinds = [k.strip() for k in (edge_kinds or []) if k and k.strip()]
        if not kinds:
            kinds = list(FILE_DEFAULT_KINDS if level == "file" else SYMBOL_DEFAULT_KINDS)
        bad = [k for k in kinds if k not in VALID_EDGE_KINDS]
        if bad:
            raise ValueError(f"unknown edge kind: {bad[0]}")
        limit = max(1, int(limit))
        langs = {l for l in (languages or []) if l} or None
        prefix = _norm_prefix(path_prefix)
        with self._conn() as c:
            if self._project(c, project_id) is None:
                return None
            node_kinds = ["file"] + (["symbol"] if level == "symbol" else []) + \
                         (["directory"] if include_directories else []) + (["module"] if include_external else [])
            rows = self._load_nodes(c, project_id, node_kinds)
            marks = ",".join("?" * len(kinds))
            edge_rows = c.execute(f"SELECT * FROM edges WHERE project_id=? AND kind IN ({marks})",
                                  (project_id, *kinds)).fetchall()
        by_kind: dict[str, list[sqlite3.Row]] = defaultdict(list)
        for r in rows:
            by_kind[r["kind"]].append(r)
        keep = lambda r: (langs is None or r["language"] in langs) and _in_prefix(r["path"], prefix)  # noqa: E731
        files = sorted((r for r in by_kind["file"] if keep(r)), key=lambda r: r["path"])
        syms_by_path: dict[str, list[sqlite3.Row]] = defaultdict(list)
        if level == "symbol":
            for r in by_kind["symbol"]:
                if keep(r):
                    syms_by_path[r["path"]].append(r)
            for v in syms_by_path.values():
                v.sort(key=lambda r: (json.loads(r["attrs"]).get("start_line", 0), r["id"]))
        dir_rows = {r["id"]: r for r in by_kind["directory"]}
        primary: list[sqlite3.Row] = []
        for f in files:
            primary.append(f)
            primary.extend(syms_by_path.get(f["path"], []))
        primary_ids = {r["id"] for r in primary}
        # external modules attached to the selected nodes
        module_rows = {r["id"]: r for r in by_kind["module"]}
        mod_ids: list[str] = []
        if include_external:
            seen = set()
            for e in edge_rows:
                if e["source_id"] in primary_ids and e["target_id"] in module_rows and e["target_id"] not in seen:
                    seen.add(e["target_id"])
                    mod_ids.append(e["target_id"])
            mod_ids.sort()
        all_dirs: set[str] = set()
        if include_directories:
            for f in files:
                all_dirs.update(d for d in _ancestor_dirs(f["path"]) if d in dir_rows)
        total_nodes = len(primary) + len(all_dirs) + len(mod_ids)

        selected: list[sqlite3.Row] = []
        sel_ids: set[str] = set()
        truncated = False
        for r in primary:
            new_dirs = []
            if include_directories and r["kind"] == "file":
                new_dirs = [d for d in _ancestor_dirs(r["path"]) if d in dir_rows and d not in sel_ids]
            if len(selected) + len(new_dirs) + 1 > limit:
                truncated = True
                break
            for d in new_dirs:
                selected.append(dir_rows[d])
                sel_ids.add(d)
            selected.append(r)
            sel_ids.add(r["id"])
        if not truncated:
            for m in mod_ids:
                if len(selected) >= limit:
                    truncated = True
                    break
                selected.append(module_rows[m])
                sel_ids.add(m)
        all_ids = primary_ids | all_dirs | set(mod_ids)

        def edge_ok(e, ids) -> bool:
            if e["source_id"] not in ids or e["target_id"] not in ids:
                return False
            if e["kind"] == "contains" and e["source_id"].startswith("dir:"):
                return False
            return True

        edges = [edge_from_row(e) for e in edge_rows if edge_ok(e, sel_ids)]
        total_edges = sum(1 for e in edge_rows if edge_ok(e, all_ids))
        nodes = []
        for r in selected:
            n = node_from_row(r)
            if n["parent"] is not None and n["parent"] not in sel_ids:
                n["parent"] = None
            nodes.append(n)
        edges.sort(key=lambda e: (e["kind"], e["source"], e["target"]))
        return {"level": level, "nodes": nodes, "edges": edges, "truncated": truncated,
                "total_nodes": total_nodes, "total_edges": total_edges}

    def _nodes_by_ids(self, c: sqlite3.Connection, project_id: int, ids: Iterable[str]) -> dict[str, JSON]:
        out: dict[str, JSON] = {}
        ids = list(dict.fromkeys(ids))
        for chunk in _chunks(ids):
            marks = ",".join("?" * len(chunk))
            for r in c.execute(f"SELECT * FROM nodes WHERE project_id=? AND id IN ({marks})", (project_id, *chunk)):
                out[r["id"]] = node_from_row(r)
        return out

    def get_node(self, project_id: int, node_id: str) -> JSON | None:
        with self._conn() as c:
            if self._project(c, project_id) is None:
                return None
            r = c.execute("SELECT * FROM nodes WHERE project_id=? AND id=?", (project_id, node_id)).fetchone()
            if r is None:
                return None
            node = node_from_row(r)
            symbols: list[JSON] = []
            imports: list[JSON] = []
            findings: list[JSON] = []
            if node["kind"] == "file":
                srows = c.execute("SELECT * FROM nodes WHERE project_id=? AND kind='symbol' AND path=?",
                                  (project_id, node["path"])).fetchall()
                symbols = sorted((node_from_row(s) for s in srows),
                                 key=lambda n: (n["attrs"].get("start_line", 0), n["id"]))
                for i in c.execute(
                        "SELECT i.* FROM imports i JOIN files f ON f.id=i.file_id WHERE f.project_id=? AND f.path=? "
                        "ORDER BY i.line, i.id", (project_id, node["path"])):
                    imports.append({"module": i["module"], "line": i["line"], "kind": i["kind"],
                                    "names": json.loads(i["names"] or "[]"), "resolved": i["resolved_node_id"],
                                    "confidence": i["confidence"]})
                findings = [finding_from_row(f) for f in c.execute(
                    "SELECT * FROM findings WHERE project_id=? AND path=? ORDER BY line, id",
                    (project_id, node["path"]))]
            elif node["kind"] == "symbol":
                a = node["attrs"]
                findings = [finding_from_row(f) for f in c.execute(
                    "SELECT * FROM findings WHERE project_id=? AND path=? AND line BETWEEN ? AND ? ORDER BY line, id",
                    (project_id, node["path"], a.get("start_line", 0), a.get("end_line", 0)))]
            inc = c.execute("SELECT * FROM edges WHERE project_id=? AND target_id=? AND kind != 'contains' "
                            "ORDER BY kind, source_id", (project_id, node_id)).fetchall()
            out = c.execute("SELECT * FROM edges WHERE project_id=? AND source_id=? AND kind != 'contains' "
                            "ORDER BY kind, target_id", (project_id, node_id)).fetchall()
            if node["kind"] == "file":
                out = list(out) + c.execute(
                    "SELECT * FROM edges WHERE project_id=? AND source_id=? AND kind='contains' ORDER BY evidence_start",
                    (project_id, node_id)).fetchall()
            others = self._nodes_by_ids(c, project_id, [e["source_id"] for e in inc] + [e["target_id"] for e in out])
        incoming = [{"edge": edge_from_row(e), "node": others[e["source_id"]]} for e in inc if e["source_id"] in others]
        outgoing = [{"edge": edge_from_row(e), "node": others[e["target_id"]]} for e in out if e["target_id"] in others]
        return {"node": node, "symbols": symbols, "imports": imports, "incoming": incoming,
                "outgoing": outgoing, "findings": findings}

    def get_dependencies(self, project_id: int, node_id: str, direction: str = "both",
                         depth: int = 1) -> JSON | None:
        if direction not in ("in", "out", "both"):
            raise ValueError("direction must be in, out or both")
        depth = int(depth)
        if not 1 <= depth <= 10:
            raise ValueError("depth must be between 1 and 10")
        with self._conn() as c:
            if self._project(c, project_id) is None:
                return None
            r = c.execute("SELECT kind FROM nodes WHERE project_id=? AND id=?", (project_id, node_id)).fetchone()
            if r is None:
                return None
            kinds = ("calls", "extends") if r["kind"] == "symbol" else ("imports",)
            km = ",".join("?" * len(kinds))
            dist: dict[str, int] = {node_id: 0}
            edges: dict[int, sqlite3.Row] = {}
            frontier = [node_id]
            for level in range(1, depth + 1):
                nxt: list[str] = []
                for chunk in _chunks(frontier):
                    marks = ",".join("?" * len(chunk))
                    queries = []
                    if direction in ("out", "both"):
                        queries.append(("source_id", "target_id"))
                    if direction in ("in", "both"):
                        queries.append(("target_id", "source_id"))
                    for here, there in queries:
                        for e in c.execute(f"SELECT * FROM edges WHERE project_id=? AND kind IN ({km}) "
                                           f"AND {here} IN ({marks})", (project_id, *kinds, *chunk)):
                            edges[e["id"]] = e
                            other = e[there]
                            if other not in dist:
                                dist[other] = level
                                nxt.append(other)
                frontier = nxt
                if not frontier:
                    break
            nodes = self._nodes_by_ids(c, project_id, [n for n in dist if n != node_id])
        result_nodes = [{"node": nodes[n], "distance": d} for n, d in sorted(dist.items(), key=lambda kv: (kv[1], kv[0]))
                        if n != node_id and n in nodes]
        return {"root": node_id, "direction": direction, "depth": depth, "nodes": result_nodes,
                "edges": [edge_from_row(e) for _, e in sorted(edges.items())]}

    # ================================================================== search, metrics, findings

    def search(self, project_id: int, query: str, kinds: Iterable[str] | None = None,
               languages: Iterable[str] | None = None, limit: int = 50) -> JSON | None:
        from codemap.core.graph.builder import describe_import

        kinds_set = {k.strip() for k in (kinds or []) if k and k.strip()} or {"file", "symbol", "import"}
        bad = kinds_set - {"file", "symbol", "import"}
        if bad:
            raise ValueError(f"unknown search kind: {sorted(bad)[0]}")
        langs = {l for l in (languages or []) if l} or None
        q = (query or "").strip()
        ql = q.lower()
        pattern = f"%{_like_escape(ql)}%"
        results: list[tuple[tuple, JSON]] = []

        def rank(label: str) -> int:
            lab = (label or "").lower()
            return 0 if lab == ql else (1 if lab.startswith(ql) else 2)

        with self._conn() as c:
            if self._project(c, project_id) is None:
                return None
            if not ql:
                return {"query": q, "total": 0, "results": []}
            if "symbol" in kinds_set:
                for r in c.execute("SELECT * FROM nodes WHERE project_id=? AND kind='symbol' AND "
                                   "lower(label) LIKE ? ESCAPE '\\'", (project_id, pattern)):
                    if langs and r["language"] not in langs:
                        continue
                    a = json.loads(r["attrs"] or "{}")
                    results.append(((rank(r["label"]), 0, len(r["label"]), r["label"], r["path"] or "",
                                     a.get("start_line") or 0), {
                        "type": "symbol", "id": r["id"], "label": r["label"], "path": r["path"],
                        "language": r["language"], "line": a.get("start_line"), "symbol_kind": a.get("symbol_kind"),
                        "context": a.get("signature")}))
            if "file" in kinds_set:
                for r in c.execute("SELECT * FROM nodes WHERE project_id=? AND kind='file' AND "
                                   "lower(path) LIKE ? ESCAPE '\\'", (project_id, pattern)):
                    if langs and r["language"] not in langs:
                        continue
                    results.append(((rank(r["label"]), 1, len(r["label"]), r["label"], r["path"] or "", 0), {
                        "type": "file", "id": r["id"], "label": r["label"], "path": r["path"],
                        "language": r["language"], "line": None, "symbol_kind": None, "context": None}))
            if "import" in kinds_set:
                for r in c.execute("SELECT i.*, f.path AS fpath, f.language AS flang FROM imports i JOIN files f "
                                   "ON f.id=i.file_id WHERE i.project_id=? AND lower(i.module) LIKE ? ESCAPE '\\'",
                                   (project_id, pattern)):
                    if langs and r["flang"] not in langs:
                        continue
                    ctx = describe_import(r["flang"], r["module"], r["kind"], json.loads(r["names"] or "[]"),
                                          r["alias"], bool(r["is_relative"]), bool(r["is_system"]))
                    results.append(((rank(r["module"]), 2, len(r["module"]), r["module"], r["fpath"], r["line"]), {
                        "type": "import", "id": "file:" + r["fpath"], "label": r["module"], "path": r["fpath"],
                        "language": r["flang"], "line": r["line"], "symbol_kind": None, "context": ctx}))
        results.sort(key=lambda t: t[0])
        limit = max(1, int(limit))
        return {"query": q, "total": len(results), "results": [r for _, r in results[:limit]]}

    def _file_import_edges(self, c: sqlite3.Connection, project_id: int) -> list[sqlite3.Row]:
        return c.execute("SELECT * FROM edges WHERE project_id=? AND kind='imports' AND target_id LIKE 'file:%'",
                         (project_id,)).fetchall()

    def get_metrics(self, project_id: int) -> JSON | None:
        from codemap.core.graph.metrics import find_cycles

        with self._conn() as c:
            if self._project(c, project_id) is None:
                return None
            metrics = [dict(r) for r in c.execute(
                "SELECT m.* FROM node_metrics m JOIN nodes n ON n.project_id=m.project_id AND n.id=m.node_id "
                "WHERE m.project_id=? AND json_extract(n.attrs, '$.status')='parsed'", (project_id,))]
            entry = [dict(r) for r in c.execute(
                "SELECT node_id, entry_reason FROM node_metrics WHERE project_id=? AND is_entry_point=1 "
                "ORDER BY node_id", (project_id,))]
            unused = [r[0] for r in c.execute(
                "SELECT node_id FROM node_metrics WHERE project_id=? AND is_unused=1 ORDER BY node_id", (project_id,))]
            imp_edges = self._file_import_edges(c, project_id)
        adj: dict[str, set[str]] = defaultdict(set)
        nodes: set[str] = set()
        for e in imp_edges:
            adj[e["source_id"]].add(e["target_id"])
            nodes.update((e["source_id"], e["target_id"]))
        cycles = []
        for cyc in find_cycles(nodes, adj):
            members = set(cyc)
            cedges = [edge_from_row(e) for e in imp_edges if e["source_id"] in members and e["target_id"] in members]
            cedges.sort(key=lambda e: (cyc.index(e["source"]), e["target"]))
            cycles.append({"nodes": cyc, "edges": cedges})
        files = sorted(({"id": m["node_id"], "path": m["node_id"][5:], "fan_in": m["fan_in"],
                         "fan_out": m["fan_out"]} for m in metrics), key=lambda f: (-f["fan_in"], f["path"]))
        return {
            "files": files, "cycles": cycles,
            "entry_points": [{"id": e["node_id"], "path": e["node_id"][5:], "reason": e["entry_reason"]} for e in entry],
            "unused_files": [{"id": u, "path": u[5:], "reason": UNUSED_REASON} for u in unused],
        }

    def get_findings(self, project_id: int) -> JSON | None:
        with self._conn() as c:
            if self._project(c, project_id) is None:
                return None
            rows = [finding_from_row(r) for r in c.execute("SELECT * FROM findings WHERE project_id=?", (project_id,))]
        rows.sort(key=lambda f: (SEVERITY_ORDER.get(f["severity_hint"], 9), f["category"], f["path"] or "",
                                 f["line"] or 0, f["id"]))
        return {"findings": rows}

    # ================================================================== helpers (export / source)

    def get_project_root(self, project_id: int) -> Path | None:
        with self._conn() as c:
            p = self._project(c, project_id)
        return Path(p["root_path"]) if p else None

    def get_project_name(self, project_id: int) -> str | None:
        with self._conn() as c:
            p = self._project(c, project_id)
        return p["display_name"] if p else None

    def list_file_records(self, project_id: int) -> list[JSON]:
        with self._conn() as c:
            return [dict(r) for r in c.execute("SELECT * FROM files WHERE project_id=? ORDER BY path", (project_id,))]

    def get_file_record(self, project_id: int, path: str) -> JSON | None:
        with self._conn() as c:
            r = c.execute("SELECT * FROM files WHERE project_id=? AND path=?", (project_id, path)).fetchone()
        return dict(r) if r else None

    def secret_lines(self, project_id: int, path: str) -> set[int]:
        with self._conn() as c:
            return {r[0] for r in c.execute(
                "SELECT line FROM findings WHERE project_id=? AND category='secret' AND path=? AND line IS NOT NULL",
                (project_id, path))}

    def secret_paths(self, project_id: int) -> set[str]:
        with self._conn() as c:
            return {r[0] for r in c.execute(
                "SELECT DISTINCT path FROM findings WHERE project_id=? AND category='secret'", (project_id,))}

    def list_edges(self, project_id: int, kinds: Iterable[str]) -> list[JSON]:
        kinds = list(kinds)
        marks = ",".join("?" * len(kinds))
        with self._conn() as c:
            return [edge_from_row(e) for e in c.execute(
                f"SELECT * FROM edges WHERE project_id=? AND kind IN ({marks}) ORDER BY id", (project_id, *kinds))]

    def list_nodes(self, project_id: int, kinds: Iterable[str]) -> list[JSON]:
        with self._conn() as c:
            return [node_from_row(r) for r in self._load_nodes(c, project_id, kinds)]

    def file_metrics(self, project_id: int) -> dict[str, JSON]:
        with self._conn() as c:
            return {r["node_id"]: dict(r) for r in c.execute(
                "SELECT * FROM node_metrics WHERE project_id=?", (project_id,))}


__all__ = ["SqliteStore", "node_from_row", "edge_from_row", "finding_from_row", "kind_of"]
