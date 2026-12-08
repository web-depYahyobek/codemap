"""Lead-owned end-to-end tests: real scanner + indexer + store + API + export on samples/.

They only use the public contracts (docs/*.md), not module internals.
"""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from codemap.api.app import create_app
from codemap.core.graph.indexer import index_project
from codemap.core.storage import SqliteStore

from ..conftest import SAMPLES

SECRET_RE = re.compile(r"AKIA[0-9A-Z]{16}")
SAMPLE_NAMES = ["python-app", "web-app", "java-app", "polyglot"]
ALL_LANGUAGES = {
    "python", "javascript", "typescript", "java", "c", "cpp",
    "csharp", "go", "rust", "php", "ruby", "kotlin",
}


@pytest.fixture(scope="module")
def indexed(tmp_path_factory):
    db = tmp_path_factory.mktemp("e2e") / "index.sqlite"
    summaries = {name: index_project(db, SAMPLES / name) for name in SAMPLE_NAMES}
    return db, summaries


def test_samples_scan_and_cover_all_languages(indexed):
    _, summaries = indexed
    seen = set()
    for name, s in summaries.items():
        assert s["status"] == "completed", name
        assert s["files_parsed"] > 0, name
        assert s["symbols"] > 0, name
        assert s["edges"] > 0, name
        seen |= {lang for lang, v in s["languages"].items() if v.get("symbols", 0) > 0}
    missing = ALL_LANGUAGES - seen
    assert not missing, f"languages without symbols: {sorted(missing)}"


def test_every_edge_has_confidence_and_evidence(indexed):
    db, summaries = indexed
    store = SqliteStore(db)
    for s in summaries.values():
        g = store.get_graph(s["project_id"], level="symbol", include_external=True, limit=100000)
        assert g["edges"], "expected edges"
        for e in g["edges"]:
            assert e["confidence"] in ("parsed", "heuristic")
            assert e["evidence"]["file"]
            if e["kind"] != "contains":
                assert e["evidence"]["start_line"] >= 1


def test_python_sample_resolves_internal_imports(indexed):
    db, summaries = indexed
    pid = summaries["python-app"]["project_id"]
    g = SqliteStore(db).get_graph(pid, level="file")
    internal = [e for e in g["edges"] if e["kind"] == "imports" and e["target"].startswith("file:")]
    assert internal, "python-app should have file -> file import edges"
    metrics = SqliteStore(db).get_metrics(pid)
    assert metrics["cycles"], "python-app contains a deliberate import cycle"
    assert metrics["entry_points"], "python-app has an entry point"


def test_incremental_rescan_only_reparses_changes(tmp_path):
    proj = tmp_path / "proj"
    shutil.copytree(SAMPLES / "python-app", proj)
    db = tmp_path / "i.sqlite"
    first = index_project(db, proj)
    second = index_project(db, proj)
    assert second["files_changed"] == 0
    assert second["files_unchanged"] == first["files_parsed"]
    # Pick a file the index actually holds (python-app has a gitignored folder on purpose).
    records = SqliteStore(db).list_file_records(first["project_id"])
    rel = next(r["path"] for r in records
               if r["path"].endswith(".py") and r["scan_status"] == "parsed"
               and not r["path"].endswith("__init__.py"))
    target = proj / rel
    target.write_text(target.read_text(encoding="utf-8") + "\n\ndef added_later():\n    return 1\n", encoding="utf-8")
    third = index_project(db, proj)
    assert third["files_changed"] == 1
    assert third["symbols"] == second["symbols"] + 1


def test_api_end_to_end_and_no_secret_leaks(indexed):
    db, summaries = indexed
    pid = summaries["python-app"]["project_id"]
    client = TestClient(create_app(db))
    bodies = []
    for url in [
        "/api/health", "/api/projects", f"/api/projects/{pid}", f"/api/projects/{pid}/tree",
        f"/api/projects/{pid}/graph", f"/api/projects/{pid}/metrics",
        f"/api/projects/{pid}/findings", f"/api/projects/{pid}/search?q=a",
    ]:
        r = client.get(url)
        assert r.status_code == 200, url
        bodies.append(r.text)
    findings = client.get(f"/api/projects/{pid}/findings").json()["findings"]
    secret_files = {f["path"] for f in findings if f["category"] == "secret"}
    assert secret_files, "python-app contains a fake AWS key that must be detected"
    for path in secret_files:
        r = client.get(f"/api/projects/{pid}/source", params={"path": path})
        assert r.status_code == 200
        bodies.append(r.text)
    node_id = client.get(f"/api/projects/{pid}/graph").json()["nodes"][0]["id"]
    assert client.get(f"/api/projects/{pid}/node", params={"id": node_id}).status_code == 200
    assert client.get(f"/api/projects/{pid}/dependencies", params={"id": node_id, "direction": "in"}).status_code == 200
    r = client.post(f"/api/projects/{pid}/export", json={})
    assert r.status_code == 200
    bodies.append(r.text)
    for body in bodies:
        assert not SECRET_RE.search(body), "a secret value leaked into an API response"
    manifest = r.json()["manifest"]
    exported = {f["path"] for f in manifest["files"]}
    assert not (exported & secret_files), "files with secrets must be excluded from exports"
    assert not any(re.match(r"^([A-Za-z]:|/)", p) for p in exported), "manifest must hold relative paths"


def test_path_traversal_is_rejected(indexed):
    db, summaries = indexed
    pid = summaries["python-app"]["project_id"]
    client = TestClient(create_app(db))
    for bad in ["../../etc/passwd", "..\\..\\Windows\\win.ini", "C:/Windows/win.ini", "/etc/passwd"]:
        r = client.get(f"/api/projects/{pid}/source", params={"path": bad})
        assert r.status_code in (400, 404), bad


def test_cli_scan_and_export(tmp_path):
    from typer.testing import CliRunner

    from codemap.cli.main import app

    db = tmp_path / "cli.sqlite"
    out = tmp_path / "bundle"
    runner = CliRunner()
    r = runner.invoke(app, ["scan", str(SAMPLES / "python-app"), "--db", str(db)])
    assert r.exit_code == 0, r.output
    assert not SECRET_RE.search(r.output)
    r = runner.invoke(app, ["export-context", str(SAMPLES / "python-app"), "--db", str(db),
                            "--out", str(out), "--yes"])
    assert r.exit_code == 0, r.output
    md = (out / "CONTEXT.md").read_text(encoding="utf-8")
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["format"] == "codemap-context"
    assert not SECRET_RE.search(md) and not SECRET_RE.search(json.dumps(manifest))
