"""FastAPI application (docs/api-contract.md). Local-first: bind to 127.0.0.1 by default.

Scans run in background threads with an in-memory progress registry. All reads go through
``SqliteStore`` (one SQLite connection per call, safe from the FastAPI thread pool).
"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel

import codemap
from codemap.core.graph.indexer import default_db_path, normalize_root, root_key, run_scan, start_scan
from codemap.core.models.types import SCHEMA_VERSION
from codemap.core.storage import SqliteStore
from codemap.export.bundle import build_bundle
from codemap.export.safety import safe_join, secret_lines, validate_rel_path

SOURCE_MAX_BYTES = 1_000_000
REDACTED = "[secret redacted by CODEMAP]"
CORS_ORIGINS = ["http://localhost:5173", "http://127.0.0.1:5173"]


class ScanRequest(BaseModel):
    path: str
    full: bool = False


class ExportRequest(BaseModel):
    focus: list[str] | None = None
    max_bytes: int | None = None
    include_source: bool = True
    depth: int = 1


class ScanRegistry:
    """In-memory state of scans started by this process."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.running_roots: dict[str, int] = {}  # root key -> scan_id
        self.progress: dict[int, dict[str, Any]] = {}
        self.threads: dict[int, threading.Thread] = {}

    def update(self, scan_id: int):
        def cb(phase: str, done: int, total: int) -> None:
            with self.lock:
                self.progress[scan_id] = {"phase": phase, "done": int(done), "total": int(total)}
        return cb

    def wait(self, timeout: float | None = None) -> None:
        for t in list(self.threads.values()):
            t.join(timeout)


def web_dist_dir() -> Path:
    return Path(codemap.__file__).resolve().parent.parent / "web" / "dist"


def create_app(db_path: Path | None = None, *, scanner: Any = None, serve_web: bool = True) -> FastAPI:
    db = Path(db_path) if db_path is not None else default_db_path()
    store = SqliteStore(db)
    registry = ScanRegistry()
    app = FastAPI(title="CODEMAP", version=codemap.__version__)
    app.state.store = store
    app.state.registry = registry
    app.state.db_path = db
    app.add_middleware(CORSMiddleware, allow_origins=CORS_ORIGINS, allow_methods=["*"], allow_headers=["*"])

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        errs = exc.errors()
        msg = "invalid request"
        if errs:
            loc = ".".join(str(x) for x in errs[0].get("loc", ()) if x not in ("body", "query"))
            msg = f"invalid parameter {loc}: {errs[0].get('msg', 'invalid')}" if loc else errs[0].get("msg", msg)
        return JSONResponse(status_code=400, content={"detail": msg})

    def not_found(what: str = "project") -> HTTPException:
        return HTTPException(status_code=404, detail=f"{what} not found")

    def need(value, what: str = "project"):
        if value is None:
            raise not_found(what)
        return value

    def bad(msg: str) -> HTTPException:
        return HTTPException(status_code=400, detail=msg)

    def project_exists(pid: int) -> None:
        if store.get_project_root(pid) is None:
            raise not_found()

    # ------------------------------------------------------------------------- health/projects

    @app.get("/api/health")
    def health() -> dict:
        return {"status": "ok", "version": codemap.__version__, "schema_version": SCHEMA_VERSION,
                "db_path": db.resolve().as_posix()}

    @app.get("/api/projects")
    def projects() -> dict:
        return {"projects": store.list_projects()}

    # ------------------------------------------------------------------------- scans

    @app.post("/api/scans", status_code=202)
    def create_scan(req: ScanRequest) -> dict:
        raw = (req.path or "").strip()
        if not raw or "\x00" in raw:
            raise bad("path is required")
        try:
            root = normalize_root(raw)
        except (OSError, RuntimeError, ValueError):
            raise bad("invalid path")
        if not root.is_dir():
            raise bad("path must be an existing directory")
        key = root_key(root)
        with registry.lock:
            if key in registry.running_roots:
                raise HTTPException(status_code=409, detail="a scan for this project is already running")
            try:
                project_id, scan_id = start_scan(db, root, full=req.full)
            except ValueError as exc:
                raise bad(str(exc))
            registry.running_roots[key] = scan_id
            registry.progress[scan_id] = {"phase": "discover", "done": 0, "total": 0}

        def worker() -> None:
            try:
                run_scan(db, root, scan_id, full=req.full, progress=registry.update(scan_id), scanner=scanner)
            except Exception:
                pass  # run_scan already marked the scan failed (message stored without file content)
            finally:
                with registry.lock:
                    registry.running_roots.pop(key, None)
                    registry.progress.pop(scan_id, None)

        t = threading.Thread(target=worker, name=f"codemap-scan-{scan_id}", daemon=True)
        registry.threads[scan_id] = t
        t.start()
        return {"scan_id": scan_id, "project_id": project_id, "status": "running"}

    @app.get("/api/scans/{scan_id}")
    def get_scan(scan_id: int) -> dict:
        scan = need(store.get_scan(scan_id), "scan")
        with registry.lock:
            live = registry.progress.get(scan_id)
        if live is not None and scan["status"] == "running":
            scan["progress"] = dict(live)
        return scan

    # ------------------------------------------------------------------------- project reads

    @app.get("/api/projects/{project_id}")
    def overview(project_id: int) -> dict:
        return need(store.get_project_overview(project_id))

    @app.get("/api/projects/{project_id}/tree")
    def tree(project_id: int) -> dict:
        return need(store.get_tree(project_id))

    @app.get("/api/projects/{project_id}/graph")
    def graph(project_id: int, level: str = "file", language: list[str] | None = Query(None),
              path_prefix: str | None = None, edge_kinds: str | None = None, include_external: bool = False,
              include_directories: bool = True, limit: int = 5000) -> dict:
        if level not in ("file", "symbol"):
            raise bad("level must be 'file' or 'symbol'")
        if not 1 <= limit <= 200_000:
            raise bad("limit must be between 1 and 200000")
        langs = [x.strip() for v in (language or []) for x in v.split(",") if x.strip()]
        kinds = [k.strip() for k in edge_kinds.split(",") if k.strip()] if edge_kinds else None
        try:
            return need(store.get_graph(project_id, level=level, languages=langs or None, path_prefix=path_prefix,
                                        edge_kinds=kinds, include_external=include_external,
                                        include_directories=include_directories, limit=limit))
        except ValueError as exc:
            raise bad(str(exc))

    @app.get("/api/projects/{project_id}/node")
    def node(project_id: int, id: str = Query(...)) -> dict:  # noqa: A002 - contract name
        project_exists(project_id)
        return need(store.get_node(project_id, id), "node")

    @app.get("/api/projects/{project_id}/dependencies")
    def dependencies(project_id: int, id: str = Query(...), direction: str = "both",  # noqa: A002
                     depth: int = 1) -> dict:
        if direction not in ("in", "out", "both"):
            raise bad("direction must be in, out or both")
        if not 1 <= depth <= 10:
            raise bad("depth must be between 1 and 10")
        project_exists(project_id)
        return need(store.get_dependencies(project_id, id, direction=direction, depth=depth), "node")

    @app.get("/api/projects/{project_id}/source")
    def source(project_id: int, path: str = Query(...)) -> dict:
        root = need(store.get_project_root(project_id))
        try:
            rel = validate_rel_path(path)
        except ValueError as exc:
            raise bad(str(exc))
        rec = store.get_file_record(project_id, rel)
        if rec is None:
            raise not_found("file")
        try:
            full = safe_join(root, rel)
        except ValueError as exc:
            raise bad(str(exc))
        if rec.get("skip_reason") == "binary":
            raise bad("binary files cannot be previewed")
        try:
            with open(full, "rb") as fh:
                data = fh.read(SOURCE_MAX_BYTES + 1)
        except OSError:
            raise not_found("file")
        truncated = len(data) > SOURCE_MAX_BYTES
        data = data[:SOURCE_MAX_BYTES]
        text = data.decode("utf-8", errors="replace")
        lines = text.splitlines(keepends=True)
        redact = set(store.secret_lines(project_id, rel)) | secret_lines(text, rel)
        if rec.get("is_sensitive"):
            redact = set(range(1, len(lines) + 1))
        redacted: list[int] = []
        for i in sorted(redact):
            if 1 <= i <= len(lines):
                ending = "\r\n" if lines[i - 1].endswith("\r\n") else ("\n" if lines[i - 1].endswith("\n") else "")
                lines[i - 1] = REDACTED + ending
                redacted.append(i)
        return {"path": rel, "language": rec.get("language"), "lines": len(lines), "content": "".join(lines),
                "redacted_lines": redacted, "truncated": truncated}

    @app.get("/api/projects/{project_id}/search")
    def search(project_id: int, q: str = Query(...), kind: str | None = None,
               language: list[str] | None = Query(None), limit: int = 50) -> dict:
        if not 1 <= limit <= 1000:
            raise bad("limit must be between 1 and 1000")
        kinds = [k.strip() for k in kind.split(",") if k.strip()] if kind else None
        langs = [x.strip() for v in (language or []) for x in v.split(",") if x.strip()]
        try:
            return need(store.search(project_id, q, kinds=kinds, languages=langs or None, limit=limit))
        except ValueError as exc:
            raise bad(str(exc))

    @app.get("/api/projects/{project_id}/metrics")
    def metrics(project_id: int) -> dict:
        return need(store.get_metrics(project_id))

    @app.get("/api/projects/{project_id}/findings")
    def findings(project_id: int) -> dict:
        return need(store.get_findings(project_id))

    # ------------------------------------------------------------------------- export

    def _bundle(project_id: int, req: ExportRequest | None):
        req = req or ExportRequest()
        try:
            return build_bundle(store, project_id, focus=req.focus, max_bytes=req.max_bytes,
                                include_source=req.include_source, depth=req.depth)
        except LookupError:
            raise not_found()
        except ValueError as exc:
            raise bad(str(exc))

    @app.post("/api/projects/{project_id}/export/preview")
    def export_preview(project_id: int, req: ExportRequest | None = None) -> dict:
        return _bundle(project_id, req).preview()

    @app.post("/api/projects/{project_id}/export")
    def export(project_id: int, req: ExportRequest | None = None) -> dict:
        return _bundle(project_id, req).full()

    # ------------------------------------------------------------------------- built UI

    dist = web_dist_dir()
    if serve_web and dist.is_dir() and (dist / "index.html").is_file():
        from fastapi.staticfiles import StaticFiles

        app.mount("/", StaticFiles(directory=str(dist), html=True), name="web")

    return app


__all__ = ["create_app", "ScanRegistry"]
