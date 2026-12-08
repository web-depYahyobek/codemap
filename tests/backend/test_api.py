"""Every endpoint of docs/api-contract.md via TestClient (real scanner on a temp project)."""

from __future__ import annotations

import threading
import time

import pytest
from fastapi.testclient import TestClient

from codemap.api.app import create_app
from codemap.core.graph.indexer import index_project

from .helpers import FakeScanner, write_tree

FAKE_KEY = "AKIA" + "ABCDEFGHIJKLMNOP"
NODE_KEYS = {"id", "kind", "label", "path", "language", "parent", "attrs", "metrics", "flags"}
EDGE_KEYS = {"id", "source", "target", "kind", "confidence", "evidence", "detail", "weight"}
FINDING_KEYS = {"id", "category", "kind", "severity_hint", "path", "line", "description", "confidence"}


@pytest.fixture
def proj(tmp_path):
    root = tmp_path / "demo"
    write_tree(root, {
        "app/__init__.py": "",
        "app/main.py": "from app.models import User\nimport requests\n\n\ndef run():\n    return User().save()\n\n\n"
                       "if __name__ == '__main__':\n    run()\n",
        "app/models.py": "class Base:\n    pass\n\n\nclass User(Base):\n    def save(self):\n        return 1\n",
        "app/config.py": f"NAME = 'x'\nAWS_KEY = '{FAKE_KEY}'\nOTHER = 2\n",
        "app/old.py": "def unused():\n    pass\n",
        "docs/readme.md": "# hi\n",
    })
    return root


@pytest.fixture
def client(proj, db_path):
    summary = index_project(db_path, proj)
    c = TestClient(create_app(db_path, serve_web=False))
    c.pid = summary["project_id"]
    return c


def check_node(n):
    assert set(n) == NODE_KEYS
    assert n["kind"] in ("directory", "file", "symbol", "module")


def check_edge(e):
    assert set(e) == EDGE_KEYS and e["id"].startswith("e:")
    assert e["confidence"] in ("parsed", "heuristic")
    assert set(e["evidence"]) == {"file", "start_line", "end_line"}


def test_health_and_projects(client, db_path, proj):
    h = client.get("/api/health").json()
    assert h["status"] == "ok" and h["version"] == "0.1.0" and h["schema_version"] == 1
    assert h["db_path"].endswith("index.sqlite")
    ps = client.get("/api/projects").json()["projects"]
    assert len(ps) == 1
    assert set(ps[0]) == {"id", "name", "root_path", "languages", "last_scanned_at", "files", "symbols"}
    assert ps[0]["name"] == "demo" and ps[0]["languages"] == ["python"] and ps[0]["files"] == 6


def test_overview(client):
    o = client.get(f"/api/projects/{client.pid}").json()
    assert set(o) == {"project", "counts", "languages", "entry_points", "health", "last_scan"}
    assert set(o["project"]) == {"id", "name", "root_path", "created_at", "last_scanned_at"}
    assert set(o["counts"]) == {"files", "parsed_files", "directories", "symbols", "edges", "external_modules", "lines"}
    assert o["counts"]["external_modules"] == 1
    lang = o["languages"][0]
    assert set(lang) == {"language", "files", "lines", "symbols", "imports", "parse_errors", "coverage"}
    assert lang["coverage"] == "parsed"
    assert o["entry_points"] == [{"id": "file:app/main.py", "path": "app/main.py", "reason": "has_main"}]
    assert set(o["health"]) == {"cycles", "unused_files", "secrets", "parse_error_files", "largest_files", "top_fan_in"}
    assert o["health"]["secrets"] == 1
    assert o["last_scan"]["status"] == "completed"


def test_tree(client):
    t = client.get(f"/api/projects/{client.pid}/tree").json()
    assert t["name"] == "demo" and t["path"] == "." and t["type"] == "directory" and t["id"] == "dir:."
    assert [c["name"] for c in t["children"]] == ["app", "docs"]
    app = t["children"][0]
    names = [c["name"] for c in app["children"]]
    assert names == sorted(names, key=str.casefold)
    main = next(c for c in app["children"] if c["name"] == "main.py")
    assert set(main) == {"name", "path", "type", "id", "language", "lines", "size_bytes", "symbols", "imports",
                         "status", "flags"}
    assert main["imports"] == 2 and "entry_point" in main["flags"]


def test_graph_file_and_symbol_level(client):
    g = client.get(f"/api/projects/{client.pid}/graph").json()
    assert set(g) == {"level", "nodes", "edges", "truncated", "total_nodes", "total_edges"}
    ids = {n["id"] for n in g["nodes"]}
    for n in g["nodes"]:
        check_node(n)
        assert n["parent"] is None or n["parent"] in ids
    for e in g["edges"]:
        check_edge(e)
        assert e["kind"] == "imports" and e["source"] in ids and e["target"] in ids
    assert any(e["target"] == "file:app/models.py" for e in g["edges"])
    assert not any(n["kind"] == "module" for n in g["nodes"])
    g2 = client.get(f"/api/projects/{client.pid}/graph",
                    params={"include_external": "true", "include_directories": "false"}).json()
    assert "mod:python:requests" in {n["id"] for n in g2["nodes"]}
    assert not any(n["kind"] == "directory" for n in g2["nodes"])
    s = client.get(f"/api/projects/{client.pid}/graph", params={"level": "symbol"}).json()
    kinds = {e["kind"] for e in s["edges"]}
    assert {"contains", "extends"} <= kinds
    assert not any(e["source"].startswith("dir:") for e in s["edges"])
    f = client.get(f"/api/projects/{client.pid}/graph",
                   params={"path_prefix": "docs", "include_directories": "false"}).json()
    assert [n["id"] for n in f["nodes"]] == ["file:docs/readme.md"]
    lim = client.get(f"/api/projects/{client.pid}/graph", params={"limit": 3}).json()
    assert lim["truncated"] is True and len(lim["nodes"]) <= 3 and lim["total_nodes"] > 3
    lang = client.get(f"/api/projects/{client.pid}/graph", params={"language": "python",
                                                                    "include_directories": "false"}).json()
    assert all(n["language"] == "python" for n in lang["nodes"])


def test_node_and_dependencies(client):
    r = client.get(f"/api/projects/{client.pid}/node", params={"id": "file:app/main.py"}).json()
    assert set(r) == {"node", "symbols", "imports", "incoming", "outgoing", "findings"}
    check_node(r["node"])
    assert [s["label"] for s in r["symbols"]] == ["run"]
    imp0 = r["imports"][0]
    assert set(imp0) == {"module", "line", "kind", "names", "resolved", "confidence"}
    assert imp0["resolved"] == "file:app/models.py" and imp0["confidence"] == "parsed"
    for x in r["outgoing"] + r["incoming"]:
        check_edge(x["edge"])
        check_node(x["node"])
    sym = client.get(f"/api/projects/{client.pid}/node", params={"id": "sym:app/models.py#User@5"}).json()
    assert sym["node"]["attrs"]["symbol_kind"] == "class" and sym["symbols"] == [] and sym["imports"] == []
    d = client.get(f"/api/projects/{client.pid}/dependencies",
                   params={"id": "file:app/models.py", "direction": "in", "depth": 2}).json()
    assert d["root"] == "file:app/models.py" and d["direction"] == "in" and d["depth"] == 2
    assert [(x["node"]["id"], x["distance"]) for x in d["nodes"]] == [("file:app/main.py", 1)]
    for e in d["edges"]:
        check_edge(e)
    out = client.get(f"/api/projects/{client.pid}/dependencies", params={"id": "file:app/main.py",
                                                                          "direction": "out"}).json()
    assert {x["node"]["id"] for x in out["nodes"]} >= {"file:app/models.py", "mod:python:requests"}


def test_search(client):
    r = client.get(f"/api/projects/{client.pid}/search", params={"q": "user"}).json()
    assert r["query"] == "user" and r["total"] == len(r["results"]) >= 1
    assert r["results"][0]["label"] == "User" and r["results"][0]["type"] == "symbol"
    for x in r["results"]:
        assert set(x) == {"type", "id", "label", "path", "language", "line", "symbol_kind", "context"}
    imp = client.get(f"/api/projects/{client.pid}/search", params={"q": "requests", "kind": "import"}).json()
    assert imp["results"][0]["context"] == "import requests" and imp["results"][0]["id"] == "file:app/main.py"
    files = client.get(f"/api/projects/{client.pid}/search", params={"q": "old", "kind": "file"}).json()
    assert [x["path"] for x in files["results"]] == ["app/old.py"]
    assert client.get(f"/api/projects/{client.pid}/search", params={"q": "zzz_nothing"}).json()["total"] == 0


def test_metrics_and_findings(client):
    m = client.get(f"/api/projects/{client.pid}/metrics").json()
    assert set(m) == {"files", "cycles", "entry_points", "unused_files"}
    assert {"id", "path", "fan_in", "fan_out"} == set(m["files"][0])
    assert [u["path"] for u in m["unused_files"]] == ["app/config.py", "app/old.py"]
    f = client.get(f"/api/projects/{client.pid}/findings").json()["findings"]
    for x in f:
        assert set(x) == FINDING_KEYS
    sec = [x for x in f if x["category"] == "secret"]
    assert sec[0]["path"] == "app/config.py" and sec[0]["line"] == 2 and sec[0]["kind"] == "aws_access_key"


def test_source_redaction_and_traversal(client):
    r = client.get(f"/api/projects/{client.pid}/source", params={"path": "app/config.py"})
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"path", "language", "lines", "content", "redacted_lines", "truncated"}
    assert body["redacted_lines"] == [2] and FAKE_KEY not in r.text
    assert "[secret redacted by CODEMAP]" in body["content"] and "NAME = 'x'" in body["content"]
    ok = client.get(f"/api/projects/{client.pid}/source", params={"path": "app\\main.py"})
    assert ok.status_code == 200 and ok.json()["lines"] == 10
    for bad in ["../../etc/passwd", "..\\..\\Windows\\win.ini", "C:/Windows/win.ini", "/etc/passwd",
                "app/../../x.py", "app/main.py:stream"]:
        assert client.get(f"/api/projects/{client.pid}/source", params={"path": bad}).status_code == 400, bad
    assert client.get(f"/api/projects/{client.pid}/source", params={"path": "app/nope.py"}).status_code == 404


def test_errors_404_400(client):
    pid = client.pid
    for url in ["/api/projects/999", "/api/projects/999/tree", "/api/projects/999/graph",
                "/api/projects/999/metrics", "/api/projects/999/findings", "/api/scans/999"]:
        assert client.get(url).status_code == 404, url
    assert client.get("/api/projects/999/search", params={"q": "x"}).status_code == 404
    assert client.get("/api/projects/999/source", params={"path": "a.py"}).status_code == 404
    assert client.get(f"/api/projects/{pid}/node", params={"id": "file:nope.py"}).status_code == 404
    assert client.get(f"/api/projects/{pid}/dependencies", params={"id": "file:nope.py"}).status_code == 404
    r = client.get(f"/api/projects/{pid}/graph", params={"level": "bogus"})
    assert r.status_code == 400 and isinstance(r.json()["detail"], str)
    assert client.get(f"/api/projects/{pid}/graph", params={"edge_kinds": "imports,bogus"}).status_code == 400
    assert client.get(f"/api/projects/{pid}/graph", params={"limit": "abc"}).status_code == 400
    assert client.get(f"/api/projects/{pid}/dependencies",
                      params={"id": "file:app/main.py", "depth": 11}).status_code == 400
    assert client.get(f"/api/projects/{pid}/dependencies",
                      params={"id": "file:app/main.py", "direction": "up"}).status_code == 400
    assert client.get(f"/api/projects/{pid}/node").status_code == 400
    assert client.get(f"/api/projects/{pid}/search").status_code == 400
    assert client.post("/api/scans", json={"path": "/definitely/not/here"}).status_code == 400
    assert client.post("/api/scans", json={}).status_code == 400
    assert client.post(f"/api/projects/{pid}/export/preview", json={"focus": ["../x"]}).status_code == 400
    assert client.post(f"/api/projects/{pid}/export/preview", json={"focus": ["nope"]}).status_code == 400
    assert client.post("/api/projects/999/export", json={}).status_code == 404


def test_cors(client):
    r = client.get("/api/health", headers={"Origin": "http://localhost:5173"})
    assert r.headers.get("access-control-allow-origin") == "http://localhost:5173"
    r = client.get("/api/health", headers={"Origin": "http://evil.example"})
    assert "access-control-allow-origin" not in r.headers


def test_background_scan_progress_and_409(tmp_path, db_path):
    root = tmp_path / "p"
    write_tree(root, {"a.py": "x = 1\n"})
    gate = threading.Event()

    class Slow(FakeScanner):
        def discover(self, root, config=None):
            gate.wait(10)
            return super().discover(root, config)

    app = create_app(db_path, scanner=Slow(), serve_web=False)
    c = TestClient(app)
    r = c.post("/api/scans", json={"path": str(root)})
    assert r.status_code == 202
    body = r.json()
    assert set(body) == {"scan_id", "project_id", "status"} and body["status"] == "running"
    running = c.get(f"/api/scans/{body['scan_id']}").json()
    assert running["status"] == "running" and running["summary"] is None
    assert running["progress"]["phase"] in ("discover", "parse", "resolve", "metrics", "done")
    assert c.post("/api/scans", json={"path": str(root)}).status_code == 409
    gate.set()
    app.state.registry.wait(10)
    done = c.get(f"/api/scans/{body['scan_id']}").json()
    assert set(done) == {"scan_id", "project_id", "status", "started_at", "completed_at", "progress", "summary",
                         "error"}
    assert done["status"] == "completed" and done["summary"]["files_total"] == 1
    assert done["progress"] == {"phase": "done", "done": 1, "total": 1}
    # a new scan is allowed once the previous one finished
    r2 = c.post("/api/scans", json={"path": str(root), "full": True})
    assert r2.status_code == 202
    app.state.registry.wait(10)
    deadline = time.time() + 10
    while c.get(f"/api/scans/{r2.json()['scan_id']}").json()["status"] == "running" and time.time() < deadline:
        time.sleep(0.05)
    assert c.get(f"/api/scans/{r2.json()['scan_id']}").json()["summary"]["full_rescan"] is True


def test_export_endpoints(client):
    pid = client.pid
    p = client.post(f"/api/projects/{pid}/export/preview", json={})
    assert p.status_code == 200
    pv = p.json()
    assert set(pv) == {"files", "excluded", "total_bytes", "max_bytes", "markdown_preview"}
    assert {"path": "app/config.py", "reason": "secret"} in pv["excluded"]
    assert all(set(f) == {"path", "language", "bytes", "lines", "reason"} for f in pv["files"])
    full = client.post(f"/api/projects/{pid}/export", json={"focus": ["app/models.py"], "depth": 1})
    assert full.status_code == 200 and FAKE_KEY not in full.text
    body = full.json()
    assert set(body) == {"markdown", "manifest"}
    reasons = {f["path"]: f["reason"] for f in body["manifest"]["files"]}
    assert reasons["app/models.py"] == "focus" and reasons["app/main.py"] == "dependant"
    assert client.post(f"/api/projects/{pid}/export").status_code == 200  # body optional
