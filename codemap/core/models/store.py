"""Read/write interfaces between the engine and its consumers. CONTRACT: change only via the lead.

- graph-agent implements GraphStore in codemap.core.storage (class SqliteStore) and the
  indexer functions in codemap.core.graph.indexer.
- api-agent and the export builder consume only these interfaces.

Every read method returns plain JSON-serializable dicts whose shapes are exactly the response
bodies in docs/api-contract.md, so API routes stay thin.
Implementations must be safe to call from several threads (FastAPI thread pool): open one
SQLite connection per call or per thread; never share a connection across threads.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Iterable, Protocol

from .scan import ScanConfig

JSON = dict[str, Any]
ProgressCallback = Callable[[str, int, int], None]  # (phase, done, total)


class GraphStore(Protocol):
    db_path: Path

    # --- projects and scans -------------------------------------------------------------
    def list_projects(self) -> list[JSON]: ...  # GET /api/projects -> {"projects": [...]}
    def get_project_overview(self, project_id: int) -> JSON | None: ...  # GET /api/projects/{id}
    def get_scan(self, scan_id: int) -> JSON | None: ...  # GET /api/scans/{id}

    # --- structure ------------------------------------------------------------------------
    def get_tree(self, project_id: int) -> JSON | None: ...
    def get_graph(
        self,
        project_id: int,
        level: str = "file",  # "file" | "symbol"
        languages: Iterable[str] | None = None,
        path_prefix: str | None = None,
        edge_kinds: Iterable[str] | None = None,
        include_external: bool = False,
        include_directories: bool = True,
        limit: int = 5000,
    ) -> JSON | None: ...
    def get_node(self, project_id: int, node_id: str) -> JSON | None: ...
    def get_dependencies(
        self, project_id: int, node_id: str, direction: str = "both", depth: int = 1
    ) -> JSON | None: ...

    # --- search, metrics, findings --------------------------------------------------------
    def search(
        self,
        project_id: int,
        query: str,
        kinds: Iterable[str] | None = None,  # "file" | "symbol" | "import"
        languages: Iterable[str] | None = None,
        limit: int = 50,
    ) -> JSON | None: ...
    def get_metrics(self, project_id: int) -> JSON | None: ...
    def get_findings(self, project_id: int) -> JSON | None: ...

    # --- helpers for export and source preview -------------------------------------------
    def get_project_root(self, project_id: int) -> Path | None: ...
    def list_file_records(self, project_id: int) -> list[JSON]: ...  # rows of `files` as dicts


# Indexer API (implemented in codemap.core.graph.indexer):
#
#   def start_scan(db_path: Path, root: Path, full: bool = False) -> tuple[int, int]:
#       """Create/refresh the project row and a scans row with status 'running'.
#       Returns (project_id, scan_id). Raises ValueError if root is not a directory."""
#
#   def run_scan(db_path: Path, root: Path, scan_id: int, config: ScanConfig | None = None,
#                full: bool = False, progress: ProgressCallback | None = None) -> JSON:
#       """Discover, parse only changed files (content_hash) unless full=True, drop removed
#       files, rebuild nodes/edges/metrics/findings, mark the scan completed (or failed and
#       re-raise). Returns the ScanSummary dict."""
#
#   def index_project(db_path: Path, root: Path, config: ScanConfig | None = None,
#                     full: bool = False, progress: ProgressCallback | None = None) -> JSON:
#       """start_scan + run_scan. Used by the CLI and tests."""
#
#   def default_db_path() -> Path:
#       """$CODEMAP_HOME/codemap.sqlite, default ~/.codemap/codemap.sqlite."""

__all__ = ["GraphStore", "JSON", "ProgressCallback", "ScanConfig"]
