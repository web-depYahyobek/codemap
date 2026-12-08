"""Indexer: discover -> parse changed files -> store facts -> rebuild graph/metrics/findings.

Public API (docs/graph-schema.md): ``start_scan``, ``run_scan``, ``index_project``, ``default_db_path``.
``run_scan``/``index_project`` accept an optional keyword-only ``scanner`` (any object with
``discover(root, config)`` and ``analyze_file(root, discovered)``), defaulting to
``codemap.core.scanner``. Tests inject fakes through it.

Scanned code is never executed: the indexer only stores what the scanner returns.
"""

from __future__ import annotations

import json
import os
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol

from codemap.core.models.ids import normalize_rel_path, symbol_id
from codemap.core.models.scan import DiscoveredFile, DiscoveryResult, FileScan, FileStatus, ScanConfig
from codemap.core.models.store import JSON, ProgressCallback
from codemap.core.models.types import SCANNER_VERSION
from codemap.core.storage.db import _raw_connect, connect, ensure_schema

from .builder import rebuild_graph

BATCH_FILES = 400
MANIFEST_READ_LIMIT = 256 * 1024

SECRET_TEXT = {
    "aws_access_key": "Possible AWS access key",
    "private_key": "Possible private key block",
    "github_token": "Possible GitHub token",
    "slack_token": "Possible Slack token",
    "google_api_key": "Possible Google API key",
    "stripe_key": "Possible Stripe secret key",
    "jwt": "Possible JSON Web Token",
    "generic_api_key": "Possible hard-coded credential",
    "sensitive_file": "Sensitive file (keys, credentials or environment)",
}


class Scanner(Protocol):
    def discover(self, root: Path, config: ScanConfig | None = None) -> DiscoveryResult: ...
    def analyze_file(self, root: Path, discovered: DiscoveredFile) -> FileScan: ...


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def default_db_path() -> Path:
    home = os.environ.get("CODEMAP_HOME")
    base = Path(home).expanduser() if home else Path.home() / ".codemap"
    return base / "codemap.sqlite"


def normalize_root(root: Path | str) -> Path:
    return Path(root).expanduser().resolve()


def root_key(root: Path) -> str:
    """How a project root is stored in projects.root_path (absolute, posix separators)."""
    return normalize_root(root).as_posix()


def find_project_id(db_path: Path, root: Path | str) -> int | None:
    with connect(Path(db_path)) as conn:
        row = conn.execute("SELECT id FROM projects WHERE root_path=?", (root_key(Path(root)),)).fetchone()
        return int(row[0]) if row else None


def secret_description(kind: str) -> str:
    return f"{SECRET_TEXT.get(kind, 'Possible secret (' + kind + ')')} (value hidden)"


def _default_scanner() -> Scanner:
    from codemap.core import scanner as real_scanner  # imported lazily (owned by scanner-agent)

    return real_scanner  # type: ignore[return-value]


def start_scan(db_path: Path, root: Path, full: bool = False) -> tuple[int, int]:
    """Create/refresh the project row and a 'running' scan row. Returns (project_id, scan_id)."""
    root_p = normalize_root(root)
    if not root_p.is_dir():
        raise ValueError("scan path must be an existing directory")
    key = root_p.as_posix()
    with connect(Path(db_path)) as conn:
        row = conn.execute("SELECT id FROM projects WHERE root_path=?", (key,)).fetchone()
        if row:
            project_id = int(row[0])
        else:
            cur = conn.execute(
                "INSERT INTO projects(root_path, display_name, detected_languages, created_at) VALUES (?,?,?,?)",
                (key, root_p.name or key, "[]", now_iso()))
            project_id = int(cur.lastrowid)
        cur = conn.execute(
            "INSERT INTO scans(project_id, started_at, scanner_version, status, full_rescan) VALUES (?,?,?,?,?)",
            (project_id, now_iso(), SCANNER_VERSION, "running", 1 if full else 0))
        return project_id, int(cur.lastrowid)


def _safe_reader(root: Path):
    root_resolved = root.resolve()

    def read_text(rel: str) -> str | None:
        try:
            p = (root_resolved / rel).resolve()
            p.relative_to(root_resolved)
            if not p.is_file() or p.stat().st_size > MANIFEST_READ_LIMIT:
                return None
            return p.read_text(encoding="utf-8", errors="replace")
        except (OSError, ValueError):
            return None

    return read_text


def _file_values(fs: FileScan) -> tuple:
    d = fs.file
    parse = fs.parse
    lang = d.language or (parse.language if parse else None)
    return (
        lang, int(fs.line_count or 0), int(d.size_bytes or 0), d.content_hash or "",
        FileStatus(fs.status).value if fs.status else FileStatus.ERROR.value, d.skip_reason,
        1 if d.is_generated else 0, 1 if d.is_sensitive else 0,
        parse.package if parse else None, 1 if (parse and parse.has_main) else 0,
        int(parse.error_nodes) if parse else 0,
    )


def _store_file(conn: sqlite3.Connection, project_id: int, fs: FileScan, existing_id: int | None) -> int:
    path = normalize_rel_path(fs.file.rel_path)
    values = _file_values(fs)
    if existing_id is not None:
        conn.execute(
            "UPDATE files SET language=?, line_count=?, size_bytes=?, content_hash=?, scan_status=?, skip_reason=?, "
            "is_generated=?, is_sensitive=?, package=?, has_main=?, error_nodes=? WHERE id=?",
            (*values, existing_id))
        fid = existing_id
        conn.execute("DELETE FROM symbols WHERE file_id=?", (fid,))
        conn.execute("DELETE FROM imports WHERE file_id=?", (fid,))
        conn.execute("DELETE FROM calls WHERE file_id=?", (fid,))
    else:
        cur = conn.execute(
            "INSERT INTO files(project_id, path, language, line_count, size_bytes, content_hash, scan_status, "
            "skip_reason, is_generated, is_sensitive, package, has_main, error_nodes) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", (project_id, path, *values))
        fid = int(cur.lastrowid)
    conn.execute("DELETE FROM findings WHERE project_id=? AND category='secret' AND path=?", (project_id, path))

    parse = fs.parse
    if parse is not None:
        by_qn: dict[str, list[tuple[int, int, str]]] = {}
        for s in parse.symbols:
            by_qn.setdefault(s.qualified_name, []).append(
                (s.start_line, s.end_line, symbol_id(path, s.qualified_name, s.start_line)))
        rows = []
        for s in parse.symbols:
            parent_node = None
            if s.parent:
                cands = by_qn.get(s.parent, [])
                inside = [c for c in cands if c[0] <= s.start_line <= c[1]]
                pick = inside or cands
                if pick:
                    parent_node = pick[-1][2] if inside else pick[0][2]
            kind = s.kind.value if hasattr(s.kind, "value") else str(s.kind)
            rows.append((project_id, fid, symbol_id(path, s.qualified_name, s.start_line), s.name, kind,
                         s.qualified_name, s.start_line, max(s.end_line, s.start_line), parent_node,
                         json.dumps(list(s.bases or [])), s.visibility, (s.signature or None)))
        conn.executemany(
            "INSERT OR IGNORE INTO symbols(project_id, file_id, node_id, name, kind, qualified_name, start_line, "
            "end_line, parent_node_id, bases, visibility, signature) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", rows)
        conn.executemany(
            "INSERT INTO imports(project_id, file_id, module, names, alias, kind, line, end_line, is_relative, level, "
            "is_system) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            [(project_id, fid, i.module, json.dumps(list(i.names or [])), i.alias, i.kind, i.line,
              max(i.end_line or i.line, i.line), 1 if i.is_relative else 0, int(i.level or 0),
              1 if i.is_system else 0) for i in parse.imports])
        conn.executemany(
            "INSERT INTO calls(project_id, file_id, name, receiver, caller_qualified_name, line) VALUES (?,?,?,?,?,?)",
            [(project_id, fid, c.name, c.receiver, c.caller, c.line) for c in parse.calls])
    secret_rows = []
    seen = set()
    for sf in fs.secrets:
        key = (sf.line, sf.kind)
        if key in seen:
            continue
        seen.add(key)
        severity = "warning" if sf.kind == "sensitive_file" else "high"
        secret_rows.append((project_id, "secret", sf.kind, severity, path, int(sf.line),
                            secret_description(sf.kind), "heuristic"))
    conn.executemany(
        "INSERT INTO findings(project_id, category, kind, severity_hint, path, line, description, confidence) "
        "VALUES (?,?,?,?,?,?,?,?)", secret_rows)
    return fid


def _analyze_safe(scanner: Scanner, root: Path, d: DiscoveredFile) -> FileScan:
    try:
        return scanner.analyze_file(root, d)
    except Exception as exc:  # never let one file break the scan; never echo file content
        return FileScan(file=d, status=FileStatus.ERROR, error=type(exc).__name__)


def run_scan(db_path: Path, root: Path, scan_id: int, config: ScanConfig | None = None, full: bool = False,
             progress: ProgressCallback | None = None, *, scanner: Scanner | None = None,
             workers: int | None = None) -> JSON:
    """Run a scan created by ``start_scan``. Returns the ScanSummary dict (also stored)."""
    db_path = Path(db_path)
    root_p = normalize_root(root)
    t0 = time.perf_counter()
    ensure_schema(db_path)

    def report(phase: str, done: int, total: int) -> None:
        if progress is not None:
            try:
                progress(phase, done, total)
            except Exception:
                pass

    try:
        sc = scanner or _default_scanner()
        with connect(db_path) as conn:
            row = conn.execute("SELECT project_id FROM scans WHERE id=?", (scan_id,)).fetchone()
            if row is None:
                raise ValueError(f"unknown scan id {scan_id}")
            project_id = int(row[0])
            prev = {r["path"]: (r["id"], r["content_hash"], r["size_bytes"], r["scan_status"]) for r in conn.execute(
                "SELECT id, path, content_hash, size_bytes, scan_status FROM files WHERE project_id=?", (project_id,))}
            last = conn.execute(
                "SELECT scanner_version FROM scans WHERE project_id=? AND status='completed' ORDER BY id DESC LIMIT 1",
                (project_id,)).fetchone()
            if last is not None and last[0] != SCANNER_VERSION:
                full = True

        report("discover", 0, 0)
        disc = sc.discover(root_p, config)
        discovered = sorted(disc.files, key=lambda d: d.rel_path)
        report("discover", len(discovered), len(discovered))

        to_analyze: list[DiscoveredFile] = []
        unchanged_parsed = 0
        seen_paths: set[str] = set()
        for d in discovered:
            path = normalize_rel_path(d.rel_path)
            seen_paths.add(path)
            p = prev.get(path)
            same = (p is not None and not full and p[3] != FileStatus.ERROR.value and p[1] == (d.content_hash or "")
                    and (d.content_hash or p[2] == d.size_bytes))
            if same:
                if p[3] == FileStatus.PARSED.value:
                    unchanged_parsed += 1
            else:
                to_analyze.append(d)
        removed = sorted(set(prev) - seen_paths)

        with connect(db_path) as conn:
            for i in range(0, len(removed), 500):
                chunk = removed[i:i + 500]
                marks = ",".join("?" * len(chunk))
                conn.execute(f"DELETE FROM files WHERE project_id=? AND path IN ({marks})", (project_id, *chunk))
                conn.execute(f"DELETE FROM findings WHERE project_id=? AND category='secret' AND path IN ({marks})",
                             (project_id, *chunk))

        total = len(to_analyze)
        report("parse", 0, total)
        changed_parsed = 0
        errors = 0
        n_workers = workers or min(8, (os.cpu_count() or 2))
        conn = _raw_connect(db_path)
        try:
            step = max(1, total // 100)
            results = (map(lambda d: _analyze_safe(sc, root_p, d), to_analyze) if n_workers <= 1 or total < 16
                       else None)
            executor = None
            if results is None:
                executor = ThreadPoolExecutor(max_workers=n_workers, thread_name_prefix="codemap-parse")
                results = executor.map(lambda d: _analyze_safe(sc, root_p, d), to_analyze)
            try:
                for i, fs in enumerate(results, 1):
                    path = normalize_rel_path(fs.file.rel_path)
                    existing = prev.get(path)
                    _store_file(conn, project_id, fs, existing[0] if existing else None)
                    if fs.status == FileStatus.PARSED:
                        changed_parsed += 1
                    elif fs.status == FileStatus.ERROR:
                        errors += 1
                    if i % BATCH_FILES == 0:
                        conn.commit()
                    if i % step == 0 or i == total:
                        report("parse", i, total)
            finally:
                if executor is not None:
                    executor.shutdown(wait=True)
            conn.commit()

            report("resolve", 0, 1)
            dirs = sorted({normalize_rel_path(d) for d in disc.directories} | {"."})
            conn.execute("DELETE FROM directories WHERE project_id=?", (project_id,))
            conn.executemany("INSERT OR IGNORE INTO directories(project_id, path) VALUES (?,?)",
                             [(project_id, d) for d in dirs])
            stats = rebuild_graph(conn, project_id, _safe_reader(root_p))
            report("resolve", 1, 1)
            report("metrics", 0, 1)
            summary = _summarize(conn, project_id, scan_id, root_p, full, changed_parsed, unchanged_parsed,
                                 len(removed), len(dirs), stats, errors, t0)
            langs = sorted(summary["languages"])
            conn.execute("UPDATE projects SET last_scanned_at=?, detected_languages=? WHERE id=?",
                         (now_iso(), json.dumps(langs), project_id))
            conn.execute("UPDATE scans SET status='completed', completed_at=?, summary=?, warnings=? WHERE id=?",
                         (now_iso(), json.dumps(summary), json.dumps(summary["warnings"]), scan_id))
            conn.commit()
            report("metrics", 1, 1)
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()
        report("done", len(discovered), len(discovered))
        return summary
    except Exception as exc:
        try:
            with connect(db_path) as conn:
                conn.execute("UPDATE scans SET status='failed', completed_at=?, error=? WHERE id=?",
                             (now_iso(), f"{type(exc).__name__}: {str(exc)[:300]}", scan_id))
        except Exception:
            pass
        raise


def _summarize(conn: sqlite3.Connection, project_id: int, scan_id: int, root: Path, full: bool,
               changed: int, unchanged: int, removed: int, n_dirs: int, stats: dict, errors: int,
               t0: float) -> JSON:
    q = conn.execute
    status_counts = {r[0]: r[1] for r in q(
        "SELECT scan_status, COUNT(*) FROM files WHERE project_id=? GROUP BY scan_status", (project_id,))}
    languages: dict[str, dict[str, int]] = {}
    for r in q("SELECT language, COUNT(*), SUM(CASE WHEN error_nodes>0 OR scan_status='error' THEN 1 ELSE 0 END) "
               "FROM files WHERE project_id=? AND language IS NOT NULL AND scan_status IN ('parsed','error') "
               "GROUP BY language", (project_id,)):
        languages[r[0]] = {"files": r[1], "symbols": 0, "imports": 0, "parse_errors": r[2] or 0}
    for r in q("SELECT f.language, COUNT(*) FROM symbols s JOIN files f ON f.id=s.file_id WHERE s.project_id=? "
               "GROUP BY f.language", (project_id,)):
        if r[0] in languages:
            languages[r[0]]["symbols"] = r[1]
    for r in q("SELECT f.language, COUNT(*) FROM imports i JOIN files f ON f.id=i.file_id WHERE i.project_id=? "
               "GROUP BY f.language", (project_id,)):
        if r[0] in languages:
            languages[r[0]]["imports"] = r[1]
    one = lambda sql: q(sql, (project_id,)).fetchone()[0]  # noqa: E731
    files_total = sum(status_counts.values())
    warnings: list[str] = []
    if errors:
        warnings.append(f"{errors} file(s) could not be analyzed")
    parse_err = sum(v["parse_errors"] for v in languages.values())
    if parse_err:
        warnings.append(f"{parse_err} file(s) had syntax errors; results for them may be partial")
    too_large = one("SELECT COUNT(*) FROM files WHERE project_id=? AND skip_reason='too_large'")
    if too_large:
        warnings.append(f"{too_large} file(s) exceeded the size limit and were not parsed")
    secrets = one("SELECT COUNT(*) FROM findings WHERE project_id=? AND category='secret'")
    if secrets:
        warnings.append(f"{secrets} possible secret(s) detected (values hidden)")
    return {
        "scan_id": scan_id, "project_id": project_id, "status": "completed", "root_path": root.as_posix(),
        "full_rescan": bool(full),
        "files_total": files_total,
        "files_parsed": status_counts.get("parsed", 0),
        "files_changed": changed, "files_unchanged": unchanged, "files_removed": removed,
        "files_skipped": status_counts.get("skipped", 0),
        "files_unsupported": status_counts.get("unsupported", 0),
        "directories": n_dirs,
        "symbols": one("SELECT COUNT(*) FROM symbols WHERE project_id=?"),
        "imports": one("SELECT COUNT(*) FROM imports WHERE project_id=?"),
        "edges": stats["edges"],
        "languages": dict(sorted(languages.items())),
        "secrets_found": secrets, "cycles": stats["cycles"],
        "duration_ms": int((time.perf_counter() - t0) * 1000), "warnings": warnings,
    }


def index_project(db_path: Path, root: Path, config: ScanConfig | None = None, full: bool = False,
                  progress: ProgressCallback | None = None, *, scanner: Scanner | None = None,
                  workers: int | None = None) -> JSON:
    """start_scan + run_scan."""
    _, scan_id = start_scan(db_path, root, full=full)
    return run_scan(db_path, root, scan_id, config=config, full=full, progress=progress, scanner=scanner,
                    workers=workers)


__all__ = ["start_scan", "run_scan", "index_project", "default_db_path", "find_project_id", "root_key",
           "normalize_root", "secret_description", "Scanner", "Any"]
