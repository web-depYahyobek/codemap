"""Indexer (summary, incremental re-scan, progress, failures) and metrics."""

from __future__ import annotations

import json

import pytest

from codemap.core.graph.indexer import default_db_path, index_project, run_scan, start_scan
from codemap.core.graph.metrics import find_cycles, tarjan_scc
from codemap.core.models.scan import ParseResult
from codemap.core.storage import SqliteStore

from .helpers import FakeScanner, imp, sym, write_tree

SUMMARY_KEYS = {"scan_id", "project_id", "status", "root_path", "full_rescan", "files_total", "files_parsed",
                "files_changed", "files_unchanged", "files_removed", "files_skipped", "files_unsupported",
                "directories", "symbols", "imports", "edges", "languages", "secrets_found", "cycles",
                "duration_ms", "warnings"}


def py_parse(text: str) -> ParseResult:
    """Tiny 'parser' for tests: lines 'def X' -> function, 'import M' -> import."""
    res = ParseResult("python")
    for i, line in enumerate(text.splitlines(), 1):
        if line.startswith("def "):
            res.symbols.append(sym(line[4:].split("(")[0], "function", i, i))
        elif line.startswith("import "):
            res.imports.append(imp(line[7:].strip(), i))
        elif line.startswith("MAIN"):
            res.has_main = True
    return res


def project(tmp_path):
    root = tmp_path / "p"
    write_tree(root, {
        "app/main.py": "import app.a\nMAIN\n",
        "app/a.py": "import app.b\ndef fa()\n",
        "app/b.py": "import app.a\ndef fb()\n",
        "app/c.py": "def fc()\n",
        "app/__init__.py": "",
        "tests/test_x.py": "def test_x()\n",
        "README.md": "hello\n",
    })
    parses = {p: py_parse for p in ["app/main.py", "app/a.py", "app/b.py", "app/c.py", "app/__init__.py",
                                    "tests/test_x.py", "app/new.py"]}
    return root, FakeScanner(parses)


def test_summary_shape_and_progress(tmp_path, db_path):
    root, sc = project(tmp_path)
    phases = []
    s = index_project(db_path, root, scanner=sc, progress=lambda ph, d, t: phases.append(ph))
    assert set(s) == SUMMARY_KEYS
    assert s["status"] == "completed" and s["files_total"] == 7 and s["files_parsed"] == 6
    assert s["files_unsupported"] == 1 and s["files_changed"] == 6 and s["files_unchanged"] == 0
    assert s["languages"]["python"] == {"files": 6, "symbols": 4, "imports": 3, "parse_errors": 0}
    assert s["cycles"] == 1
    order = [p for i, p in enumerate(phases) if i == 0 or phases[i - 1] != p]
    assert order == ["discover", "parse", "resolve", "metrics", "done"]
    json.dumps(s)
    scan = SqliteStore(db_path).get_scan(s["scan_id"])
    assert scan["status"] == "completed" and scan["summary"] == s and scan["progress"]["phase"] == "done"


def test_incremental_add_modify_remove(tmp_path, db_path):
    root, sc = project(tmp_path)
    first = index_project(db_path, root, scanner=sc)
    sc.analyzed.clear()
    second = index_project(db_path, root, scanner=sc)
    assert sc.analyzed == [] and second["files_changed"] == 0 and second["files_unchanged"] == first["files_parsed"]
    (root / "app/c.py").write_text("def fc()\ndef fc2()\n", encoding="utf-8")
    (root / "app/new.py").write_text("import app.c\ndef fn()\n", encoding="utf-8")
    (root / "tests/test_x.py").unlink()
    sc.analyzed.clear()
    third = index_project(db_path, root, scanner=sc)
    assert sorted(sc.analyzed) == ["app/c.py", "app/new.py"]
    assert third["files_changed"] == 2 and third["files_removed"] == 1
    assert third["symbols"] == first["symbols"] + 1 + 1 - 1
    store = SqliteStore(db_path)
    pid = third["project_id"]
    assert store.get_node(pid, "file:tests/test_x.py") is None
    assert store.get_node(pid, "sym:app/c.py#fc2@2") is not None
    inc = store.get_node(pid, "file:app/c.py")["incoming"]
    assert [x["node"]["id"] for x in inc] == ["file:app/new.py"]
    sc.analyzed.clear()
    full = index_project(db_path, root, scanner=sc, full=True)
    assert full["full_rescan"] is True and len(sc.analyzed) == full["files_total"]


def test_secret_findings_survive_incremental_rescan(tmp_path, db_path):
    root, _ = project(tmp_path)
    sc = FakeScanner({"app/a.py": py_parse}, secrets={"app/a.py": [2]})
    s1 = index_project(db_path, root, scanner=sc)
    s2 = index_project(db_path, root, scanner=sc)
    assert s1["secrets_found"] == s2["secrets_found"] == 1
    f = SqliteStore(db_path).get_findings(s2["project_id"])["findings"]
    assert [(x["category"], x["path"], x["line"]) for x in f if x["category"] == "secret"] == [("secret", "app/a.py", 2)]


def test_metrics(tmp_path, db_path):
    root, sc = project(tmp_path)
    s = index_project(db_path, root, scanner=sc)
    m = SqliteStore(db_path).get_metrics(s["project_id"])
    fans = {f["path"]: (f["fan_in"], f["fan_out"]) for f in m["files"]}
    assert fans["app/a.py"] == (2, 1) and fans["app/b.py"] == (1, 1) and fans["app/main.py"] == (0, 1)
    assert m["files"][0]["path"] == "app/a.py"  # sorted by fan_in desc
    assert [c["nodes"] for c in m["cycles"]] == [["file:app/a.py", "file:app/b.py"]]
    assert {(e["source"], e["target"]) for e in m["cycles"][0]["edges"]} == {
        ("file:app/a.py", "file:app/b.py"), ("file:app/b.py", "file:app/a.py")}
    assert m["entry_points"] == [{"id": "file:app/main.py", "path": "app/main.py", "reason": "has_main"}]
    # c.py unused; __init__.py (package marker), tests and entry points are not
    assert [u["path"] for u in m["unused_files"]] == ["app/c.py"]
    node = SqliteStore(db_path).get_node(s["project_id"], "file:app/a.py")["node"]
    assert node["metrics"] == {"fan_in": 2, "fan_out": 1} and "in_cycle" in node["flags"]


def test_tarjan_is_iterative_on_long_chains():
    n = 20000
    adj = {f"n{i}": {f"n{i + 1}"} for i in range(n)}
    adj[f"n{n}"] = {"n0"}
    comps = tarjan_scc(list(adj), adj)
    assert len(comps) == 1 and len(comps[0]) == n + 1
    assert find_cycles(["a", "b"], {"a": {"a"}, "b": set()}) == [["a"]]


def test_failed_scan_is_marked(tmp_path, db_path):
    root = tmp_path / "p"
    root.mkdir()

    class Boom(FakeScanner):
        def discover(self, root, config=None):
            raise RuntimeError("boom")

    pid, sid = start_scan(db_path, root)
    with pytest.raises(RuntimeError):
        run_scan(db_path, root, sid, scanner=Boom())
    scan = SqliteStore(db_path).get_scan(sid)
    assert scan["status"] == "failed" and scan["summary"] is None and "boom" in scan["error"]


def test_start_scan_rejects_non_directory(tmp_path, db_path):
    with pytest.raises(ValueError):
        start_scan(db_path, tmp_path / "missing")


def test_default_db_path(monkeypatch, tmp_path):
    monkeypatch.setenv("CODEMAP_HOME", str(tmp_path))
    assert default_db_path() == tmp_path / "codemap.sqlite"
    monkeypatch.delenv("CODEMAP_HOME")
    assert default_db_path().parts[-2:] == (".codemap", "codemap.sqlite")
