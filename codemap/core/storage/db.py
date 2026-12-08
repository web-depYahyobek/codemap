"""SQLite connection helpers and schema management.

One connection per call/thread: callers use ``connect(db_path)`` as a context manager and never
share the connection across threads. WAL mode lets readers (API) run while a scan writes.
"""

from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from codemap.core.models.schema import SCHEMA_SQL
from codemap.core.models.types import SCANNER_VERSION, SCHEMA_VERSION

# Extra indexes (allowed by schema.py: storage may add indexes freely).
EXTRA_INDEXES_SQL = """
CREATE INDEX IF NOT EXISTS ix_files_project ON files(project_id);
CREATE INDEX IF NOT EXISTS ix_symbols_project ON symbols(project_id);
CREATE INDEX IF NOT EXISTS ix_imports_project ON imports(project_id);
CREATE INDEX IF NOT EXISTS ix_calls_project ON calls(project_id);
CREATE INDEX IF NOT EXISTS ix_findings_project ON findings(project_id, category);
CREATE INDEX IF NOT EXISTS ix_nodes_kind ON nodes(project_id, kind);
CREATE INDEX IF NOT EXISTS ix_scans_project ON scans(project_id);
"""

_TABLES = (
    "findings", "node_metrics", "edges", "nodes", "calls", "imports", "symbols",
    "directories", "files", "scans", "projects", "meta",
)

_init_lock = threading.Lock()
_initialized: set[str] = set()


def _raw_connect(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path), timeout=60, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 60000")
    conn.execute("PRAGMA synchronous = NORMAL")
    return conn


def ensure_schema(db_path: Path) -> None:
    """Create the database (and parent folder) if needed; rebuild it if schema_version differs."""
    db_path = Path(db_path)
    key = str(db_path.resolve()) if db_path.exists() else str(db_path.absolute())
    with _init_lock:
        if key in _initialized and db_path.exists():
            return
        db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = _raw_connect(db_path)
        try:
            try:
                conn.execute("PRAGMA journal_mode = WAL")
            except sqlite3.DatabaseError:
                pass
            has_meta = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='meta'"
            ).fetchone()
            version = None
            if has_meta:
                row = conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
                version = row[0] if row else None
            if has_meta and version != str(SCHEMA_VERSION):
                # Incompatible (or unknown) schema: drop everything and rebuild from scratch.
                conn.execute("PRAGMA foreign_keys = OFF")
                for table in _TABLES:
                    conn.execute(f"DROP TABLE IF EXISTS {table}")
                conn.commit()
                conn.execute("PRAGMA foreign_keys = ON")
            conn.executescript(SCHEMA_SQL)
            conn.executescript(EXTRA_INDEXES_SQL)
            conn.execute(
                "INSERT OR REPLACE INTO meta(key, value) VALUES ('schema_version', ?)",
                (str(SCHEMA_VERSION),),
            )
            conn.execute(
                "INSERT OR REPLACE INTO meta(key, value) VALUES ('scanner_version', ?)",
                (SCANNER_VERSION,),
            )
            conn.commit()
        finally:
            conn.close()
        _initialized.add(str(db_path.resolve()))


@contextmanager
def connect(db_path: Path) -> Iterator[sqlite3.Connection]:
    """Open a fresh connection (schema ensured). Commits on success, rolls back on error."""
    ensure_schema(db_path)
    conn = _raw_connect(Path(db_path))
    try:
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()
