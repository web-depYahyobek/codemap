"""1000-file synthetic project and end-to-end runs over samples/ with the real scanner."""

from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from codemap.api.app import create_app
from codemap.core.graph.indexer import index_project
from codemap.core.storage import SqliteStore

from ..conftest import SAMPLES


def test_thousand_file_project(tmp_path, db_path):
    root = tmp_path / "big"
    n = 1200
    for i in range(n):
        pkg = root / f"pkg{i // 100}"
        pkg.mkdir(parents=True, exist_ok=True)
        dep = f"from pkg{(i + 1) % n // 100}.mod{(i + 1) % n} import f{(i + 1) % n}\n" if i % 7 else ""
        (pkg / f"mod{i}.py").write_text(
            f"{dep}\n\nclass C{i}:\n    def run(self):\n        return {i}\n\n\ndef f{i}():\n    return C{i}().run()\n",
            encoding="utf-8")
    t0 = time.perf_counter()
    s = index_project(db_path, root)
    first = time.perf_counter() - t0
    assert s["files_parsed"] == n and s["symbols"] == 3 * n
    t0 = time.perf_counter()
    again = index_project(db_path, root)
    second = time.perf_counter() - t0
    assert again["files_changed"] == 0
    assert first < 120 and second < 60, (first, second)
    client = TestClient(create_app(db_path, serve_web=False))
    t0 = time.perf_counter()
    r = client.get(f"/api/projects/{s['project_id']}/graph")
    assert r.status_code == 200
    g = r.json()
    assert len(g["nodes"]) > 1000 and not g["truncated"] and len(g["edges"]) > 900
    assert time.perf_counter() - t0 < 15
    sym = client.get(f"/api/projects/{s['project_id']}/graph", params={"level": "symbol", "limit": 2000}).json()
    assert sym["truncated"] is True and len(sym["nodes"]) <= 2000 and sym["total_nodes"] > 4000


SAMPLE_NAMES = ["python-app", "web-app", "java-app", "polyglot"]


@pytest.fixture(scope="module")
def samples_db(tmp_path_factory):
    missing = [n for n in SAMPLE_NAMES if not (SAMPLES / n).is_dir()]
    if missing:
        pytest.skip(f"samples missing: {missing}")
    db = tmp_path_factory.mktemp("samples") / "s.sqlite"
    return db, {n: index_project(db, SAMPLES / n) for n in SAMPLE_NAMES}


def _edges(db, pid):
    return {(e["source"], e["target"], e["kind"]): e["confidence"]
            for e in SqliteStore(db).list_edges(pid, ["imports", "extends"])}


def test_samples_python(samples_db):
    db, s = samples_db
    pid = s["python-app"]["project_id"]
    e = _edges(db, pid)
    assert e[("file:shop/services/cart.py", "file:shop/models/product.py", "imports")] == "parsed"
    assert e[("file:shop/models/__init__.py", "file:shop/models/base.py", "imports")] == "parsed"
    m = SqliteStore(db).get_metrics(pid)
    assert [c["nodes"] for c in m["cycles"]] == [["file:shop/services/cart.py", "file:shop/services/pricing.py"]]
    assert [u["path"] for u in m["unused_files"]] == ["shop/legacy.py"]
    assert s["python-app"]["secrets_found"] >= 1


def test_samples_web_and_java(samples_db):
    db, s = samples_db
    e = _edges(db, s["web-app"]["project_id"])
    assert e[("file:src/index.ts", "file:src/utils/format.js", "imports")] == "parsed"
    assert e[("file:src/components/App.tsx", "mod:typescript:react", "imports")] == "parsed"
    j = _edges(db, s["java-app"]["project_id"])
    app = "file:src/main/java/com/example/shop/App.java"
    assert j[(app, "file:src/main/java/com/example/shop/model/Book.java", "imports")] == "parsed"
    assert j[(app, "mod:java:java.util", "imports")] == "parsed"


def test_samples_polyglot_every_language(samples_db):
    db, s = samples_db
    poly = s["polyglot"]
    assert {"c", "cpp", "csharp", "go", "rust", "php", "ruby", "kotlin"} <= set(poly["languages"])
    e = _edges(db, poly["project_id"])
    assert e[("file:c/main.c", "file:c/util.h", "imports")] == "parsed"
    assert e[("file:go/main.go", "file:go/greet/greet.go", "imports")] == "parsed"
    assert e[("file:rust/src/main.rs", "file:rust/src/util.rs", "imports")] == "parsed"
    assert e[("file:csharp/Program.cs", "file:csharp/Models.cs", "imports")] == "heuristic"
    assert e[("file:ruby/app.rb", "file:ruby/shop/cart.rb", "imports")] == "parsed"
    assert e[("file:php/index.php", "file:php/src/User.php", "imports")] == "parsed"
    assert e[("file:kotlin/Main.kt", "file:kotlin/Util.kt", "imports")] == "parsed"
    entry = {x["path"] for x in SqliteStore(db).get_metrics(poly["project_id"])["entry_points"]}
    assert {"c/main.c", "go/main.go", "rust/src/main.rs", "csharp/Program.cs"} <= entry


def test_samples_all_api_reads_ok(samples_db):
    db, s = samples_db
    c = TestClient(create_app(db, serve_web=False))
    for summary in s.values():
        pid = summary["project_id"]
        for url in ["", "/tree", "/graph?level=symbol&include_external=true", "/metrics", "/findings",
                    "/search?q=a"]:
            assert c.get(f"/api/projects/{pid}{url}").status_code == 200, url
        assert c.post(f"/api/projects/{pid}/export/preview", json={}).status_code == 200
