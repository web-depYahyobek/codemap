"""SqliteStore schema management and thread safety."""

from __future__ import annotations

import sqlite3
import threading

from codemap.core.models.types import SCANNER_VERSION, SCHEMA_VERSION
from codemap.core.storage import SqliteStore, connect
from codemap.core.storage import db as dbmod


def test_schema_and_meta_rows(db_path):
    SqliteStore(db_path)
    con = sqlite3.connect(db_path)
    meta = dict(con.execute("SELECT key, value FROM meta"))
    tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    con.close()
    assert meta == {"schema_version": str(SCHEMA_VERSION), "scanner_version": SCANNER_VERSION}
    assert {"projects", "scans", "files", "symbols", "imports", "calls", "nodes", "edges", "node_metrics",
            "findings", "directories"} <= tables


def test_schema_version_mismatch_rebuilds(db_path):
    store = SqliteStore(db_path)
    with connect(db_path) as c:
        c.execute("INSERT INTO projects(root_path, display_name, created_at) VALUES ('/x', 'x', 'now')")
        c.execute("UPDATE meta SET value='999' WHERE key='schema_version'")
    assert len(store.list_projects()) == 1
    dbmod._initialized.clear()  # simulate a new process
    store2 = SqliteStore(db_path)
    assert store2.list_projects() == []
    with connect(db_path) as c:
        assert c.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()[0] == str(SCHEMA_VERSION)


def test_unknown_ids_return_none(db_path):
    store = SqliteStore(db_path)
    assert store.list_projects() == []
    for fn in (store.get_project_overview, store.get_tree, store.get_graph, store.get_metrics,
               store.get_findings, store.get_project_root):
        assert fn(42) is None
    assert store.get_scan(1) is None
    assert store.get_node(1, "file:a.py") is None
    assert store.search(1, "x") is None


def test_concurrent_reads_from_threads(db_path):
    store = SqliteStore(db_path)
    errors = []

    def work():
        try:
            for _ in range(20):
                store.list_projects()
        except Exception as exc:  # pragma: no cover
            errors.append(exc)

    threads = [threading.Thread(target=work) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
