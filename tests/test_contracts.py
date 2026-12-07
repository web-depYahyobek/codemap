"""Step 0 contract smoke tests."""

import sqlite3

from codemap import __version__
from codemap.core.models import file_id, kind_of, parent_dir_id, path_of, symbol_id
from codemap.core.models.schema import SCHEMA_SQL


def test_version():
    assert __version__ == "0.1.0"


def test_ids_roundtrip():
    sid = symbol_id("src" + "\\" + "app.py", "App.run", 12)
    assert sid == "sym:src/app.py#App.run@12"
    assert kind_of(sid) == "symbol"
    assert path_of(sid) == "src/app.py"
    assert file_id("./a/b.py") == "file:a/b.py"
    assert parent_dir_id("a.py") == "dir:."


def test_schema_creates():
    con = sqlite3.connect(":memory:")
    con.executescript(SCHEMA_SQL)
    tables = {r[0] for r in con.execute("select name from sqlite_master where type='table'")}
    assert {"projects", "files", "symbols", "nodes", "edges", "findings"} <= tables
