"""Export bundle builder and the typer CLI."""

from __future__ import annotations

import json
import re

import pytest
from typer.testing import CliRunner

from codemap.cli.main import app
from codemap.core.graph.indexer import index_project
from codemap.core.storage import SqliteStore
from codemap.export import build_bundle, write_bundle

from .helpers import write_tree

FAKE_KEY = "AKIA" + "QRSTUVWXYZ123456"
ABS_RE = re.compile(r"(^|[\s\"'`(])([A-Za-z]:[\\/]|/(home|Users|tmp|etc)/)")


@pytest.fixture
def proj(tmp_path):
    root = tmp_path / "shop"
    write_tree(root, {
        "src/main.py": "from src import core\nfrom src import big\n\nif __name__ == '__main__':\n    core.go()\n",
        "src/__init__.py": "",
        "src/core.py": "from src import util\n\n\ndef go():\n    return util.helper()\n",
        "src/util.py": "def helper():\n    return 42\n",
        "src/big.py": "X = 1\n" + "# filler line\n" * 400,
        "src/settings.py": f"KEY = '{FAKE_KEY}'\n",
        ".env": "DB_PASSWORD=supersecretvalue123\n",
        "src/app.min.js": "var a=1;",
    })
    (root / "src" / "logo.png").write_bytes(b"\x89PNG\x00\x00binary")
    return root


def test_bundle_selection_exclusions_and_safety(proj, db_path):
    s = index_project(db_path, proj)
    store = SqliteStore(db_path)
    b = build_bundle(store, s["project_id"])
    included = {f["path"]: f["reason"] for f in b.files}
    excluded = {x["path"]: x["reason"] for x in b.excluded}
    assert included["src/main.py"] == "entry_point"
    assert "src/core.py" in included and "src/util.py" in included
    assert excluded["src/settings.py"] == "secret"
    assert excluded[".env"] == "sensitive"
    text = b.markdown + json.dumps(b.manifest)
    assert FAKE_KEY not in text and "supersecretvalue123" not in text
    assert str(proj) not in text and proj.as_posix() not in text
    m = b.manifest
    assert m["format"] == "codemap-context" and m["format_version"] == 1 and m["schema_version"] == 1
    assert set(m) == {"format", "format_version", "generated_at", "codemap_version", "schema_version", "project",
                      "files", "excluded", "symbols", "edges", "totals"}
    assert m["totals"] == {"files": len(b.files), "bytes": b.total_bytes}
    for f in m["files"]:
        assert set(f) == {"path", "language", "sha256", "lines", "bytes", "reason", "excerpt"}
        assert not ABS_RE.search(f["path"])
    for e in m["edges"]:
        assert set(e) == {"source", "target", "kind", "confidence", "evidence"}
    for section in ["## Project overview", "## Directory tree", "## Entry points", "## Key symbols",
                    "## Dependency relationships", "## Source excerpts", "## Excluded files", "## Limitations"]:
        assert section in b.markdown


def test_bundle_focus_depth_and_budget(proj, db_path):
    s = index_project(db_path, proj)
    store = SqliteStore(db_path)
    b = build_bundle(store, s["project_id"], focus=["src/core.py"], depth=1)
    assert {f["path"]: f["reason"] for f in b.files} == {"src/core.py": "focus", "src/util.py": "dependency",
                                                        "src/__init__.py": "dependency", "src/main.py": "dependant"}
    b0 = build_bundle(store, s["project_id"], focus=["src/core.py"], depth=0)
    assert [f["path"] for f in b0.files] == ["src/core.py"]
    small = build_bundle(store, s["project_id"], focus=["src"], max_bytes=300)
    reasons = {x["path"]: x["reason"] for x in small.excluded}
    assert reasons["src/big.py"] == "too_large"
    assert "budget" in reasons.values() or small.total_bytes <= 300
    assert small.total_bytes <= 300
    assert reasons.get("src/logo.png") == "binary"
    assert reasons.get("src/app.min.js") == "generated"
    with pytest.raises(ValueError):
        build_bundle(store, s["project_id"], focus=["../outside"])
    with pytest.raises(ValueError):
        build_bundle(store, s["project_id"], focus=["C:/Windows"])
    with pytest.raises(LookupError):
        build_bundle(store, 999)


def test_secret_added_after_scan_is_still_excluded(proj, db_path):
    s = index_project(db_path, proj)
    (proj / "src" / "util.py").write_text(f"def helper():\n    k = '{FAKE_KEY}'\n", encoding="utf-8")
    b = build_bundle(SqliteStore(db_path), s["project_id"])
    assert {"path": "src/util.py", "reason": "secret"} in b.excluded
    assert FAKE_KEY not in b.markdown


def test_write_bundle(proj, db_path, tmp_path):
    s = index_project(db_path, proj)
    md, mf = write_bundle(build_bundle(SqliteStore(db_path), s["project_id"]), tmp_path / "out" / "nested")
    assert md.name == "CONTEXT.md" and json.loads(mf.read_text(encoding="utf-8"))["format"] == "codemap-context"


# ----------------------------------------------------------------------------------------- CLI

def test_cli_scan_json_and_list(proj, db_path):
    r = CliRunner().invoke(app, ["scan", str(proj), "--db", str(db_path), "--json"])
    assert r.exit_code == 0, r.output
    data = json.loads(r.output)
    assert data["status"] == "completed" and data["languages"]["python"]["files"] == 6
    r = CliRunner().invoke(app, ["scan", str(proj), "--db", str(db_path), "--list"])
    assert r.exit_code == 0, r.output
    assert "python" in r.output and "src/core.py" in r.output and "function go" in r.output
    assert "imports: -> file:src/util.py  [parsed]" in r.output
    assert FAKE_KEY not in r.output and "supersecretvalue123" not in r.output
    r.output.encode("cp1252")  # Windows console safe


def test_cli_scan_bad_path(tmp_path, db_path):
    r = CliRunner().invoke(app, ["scan", str(tmp_path / "missing"), "--db", str(db_path)])
    assert r.exit_code == 2


def test_cli_export_preview_confirm_and_yes(proj, db_path, tmp_path):
    out = tmp_path / "bundle"
    r = CliRunner().invoke(app, ["export-context", str(proj), "--db", str(db_path), "--out", str(out),
                                 "--preview-only"])
    assert r.exit_code == 0, r.output
    assert "Project not indexed yet" in r.output and "excluded: secret" in r.output and not out.exists()
    r = CliRunner().invoke(app, ["export-context", str(proj), "--db", str(db_path), "--out", str(out)], input="n\n")
    assert r.exit_code == 1 and not out.exists()
    r = CliRunner().invoke(app, ["export-context", str(proj), "--db", str(db_path), "--out", str(out),
                                 "--focus", "src/core.py", "--depth", "0", "--max-bytes", "5000", "--yes"])
    assert r.exit_code == 0, r.output
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert [f["path"] for f in manifest["files"]] == ["src/core.py"]
    assert FAKE_KEY not in (out / "CONTEXT.md").read_text(encoding="utf-8") and FAKE_KEY not in r.output
    r = CliRunner().invoke(app, ["export-context", str(proj), "--db", str(db_path), "--focus", "../x", "--yes",
                                 "--out", str(out)])
    assert r.exit_code == 2


def test_cli_help_lists_commands():
    r = CliRunner().invoke(app, ["--help"])
    assert r.exit_code == 0
    for cmd in ("scan", "export-context", "serve"):
        assert cmd in r.output
