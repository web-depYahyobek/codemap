"""Discovery: ignore rules, hidden/sensitive/binary/generated/too_large detection, determinism."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

import pytest

from codemap.core.models.scan import FileStatus, ScanConfig
from codemap.core.parsers.registry import detect_language
from codemap.core.scanner import analyze_file, count_lines, discover, scan


def write(root: Path, rel: str, content: str | bytes = "x = 1\n") -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(content, encoding="utf-8", newline="\n")
    return path


def rel_paths(root: Path, config: ScanConfig | None = None) -> list[str]:
    return [f.rel_path for f in discover(root, config).files]


def test_ignore_dirs_are_skipped(tmp_path):
    write(tmp_path, "src/app.py")
    for d in ("node_modules", ".git", ".venv", "venv", "__pycache__", "dist", "build", "target", "vendor", ".codemap", "obj"):
        write(tmp_path, f"{d}/inner.py")
        write(tmp_path, f"src/{d}/nested.py")
    assert rel_paths(tmp_path) == ["src/app.py"]


def test_nested_gitignore(tmp_path):
    write(tmp_path, ".gitignore", "*.log\nsecret_dir/\n")
    write(tmp_path, "a.py")
    write(tmp_path, "debug.log", "x\n")
    write(tmp_path, "secret_dir/x.py")
    write(tmp_path, "pkg/.gitignore", "generated_*.py\n!keep.log\n")
    write(tmp_path, "pkg/generated_one.py")
    write(tmp_path, "pkg/real.py")
    write(tmp_path, "pkg/keep.log", "kept\n")
    write(tmp_path, "pkg/other.log", "x\n")
    write(tmp_path, "other/generated_two.py")  # pkg/.gitignore does not apply here
    files = rel_paths(tmp_path)
    assert files == ["a.py", "other/generated_two.py", "pkg/keep.log", "pkg/real.py"]
    result = discover(tmp_path)
    assert result.ignored_count >= 5
    assert "secret_dir" not in result.directories


def test_gitignore_can_be_disabled(tmp_path):
    write(tmp_path, ".gitignore", "*.py\n")
    write(tmp_path, "a.py")
    assert rel_paths(tmp_path) == []
    assert rel_paths(tmp_path, ScanConfig(respect_gitignore=False)) == ["a.py"]


def test_codemapignore_and_extra_ignores(tmp_path):
    write(tmp_path, ".codemapignore", "fixtures/\n")
    write(tmp_path, "a.py")
    write(tmp_path, "b.py")
    write(tmp_path, "fixtures/c.py")
    assert rel_paths(tmp_path) == ["a.py", "b.py"]
    assert rel_paths(tmp_path, ScanConfig(extra_ignores=["b.py"])) == ["a.py"]


def test_hidden_files_and_dirs(tmp_path):
    write(tmp_path, "a.py")
    write(tmp_path, ".hidden.py")
    write(tmp_path, ".github/workflow.py")
    write(tmp_path, ".env", "PASSWORD=hunter2hunter2\n")
    assert rel_paths(tmp_path) == [".env", "a.py"]
    assert rel_paths(tmp_path, ScanConfig(include_hidden=True)) == [".env", ".github/workflow.py", ".hidden.py", "a.py"]


@pytest.mark.parametrize(
    "name",
    [".env", ".env.local", "server.pem", "tls.key", "cert.p12", "cert.pfx", "id_rsa", "id_rsa.pub", "id_ed25519",
     "credentials.json", "secrets.yaml", "release.keystore"],
)
def test_sensitive_files(tmp_path, name):
    write(tmp_path, name, "data\n")
    (f,) = discover(tmp_path).files
    assert f.is_sensitive
    fs = analyze_file(tmp_path, f)
    assert any(s.kind == "sensitive_file" and s.line == 1 for s in fs.secrets)


def test_non_sensitive_files(tmp_path):
    write(tmp_path, "keys.py")
    write(tmp_path, "environment.ts", "export const a = 1;\n")
    assert not any(f.is_sensitive for f in discover(tmp_path).files)


def test_binary_detection(tmp_path):
    write(tmp_path, "image.png", b"\x89PNG\r\n")
    write(tmp_path, "data.py", b"abc\x00def")
    write(tmp_path, "ok.py", "print(1)\n")
    files = {f.rel_path: f for f in discover(tmp_path).files}
    assert files["image.png"].is_binary and files["image.png"].skip_reason == "binary"
    assert files["data.py"].is_binary and files["data.py"].skip_reason == "binary"
    assert not files["ok.py"].is_binary and files["ok.py"].skip_reason is None
    scans = {s.file.rel_path: s for s in scan(tmp_path)}
    assert scans["data.py"].status == FileStatus.SKIPPED and scans["data.py"].parse is None
    assert scans["ok.py"].status == FileStatus.PARSED


def test_too_large(tmp_path):
    write(tmp_path, "big.py", "x = 1\n" * 100)
    write(tmp_path, "small.py", "x = 1\n")
    files = {f.rel_path: f for f in discover(tmp_path, ScanConfig(max_file_bytes=100)).files}
    big = files["big.py"]
    assert big.skip_reason == "too_large" and big.content_hash == "" and big.size_bytes == 600
    assert files["small.py"].skip_reason is None
    fs = analyze_file(tmp_path, big)
    assert fs.status == FileStatus.SKIPPED and fs.line_count == 0


@pytest.mark.parametrize(
    "name,content",
    [
        ("app.min.js", "var a=1;"),
        ("style.min.css", "a{}"),
        ("app.js.map", "{}"),
        ("package-lock.json", "{}"),
        ("yarn.lock", "x"),
        ("poetry.lock", "x"),
        ("Cargo.lock", "x"),
        ("msg_pb2.py", "x = 1"),
        ("api.pb.go", "package api"),
        ("Form1.Designer.cs", "class A {}"),
        ("models.py", "# Code generated by a tool. DO NOT EDIT.\nx = 1\n"),
        ("schema.ts", "// @generated\nexport const a = 1;\n"),
    ],
)
def test_generated_detection(tmp_path, name, content):
    write(tmp_path, name, content)
    (f,) = discover(tmp_path).files
    assert f.is_generated and f.skip_reason == "generated"
    assert f.content_hash  # generated files are still hashed and listed
    assert analyze_file(tmp_path, f).status == FileStatus.SKIPPED


def test_generated_marker_only_in_first_lines(tmp_path):
    write(tmp_path, "a.py", "x = 1\n" * 10 + "# generated by hand\n")
    (f,) = discover(tmp_path).files
    assert not f.is_generated


def test_hash_language_and_line_count(tmp_path):
    content = "import os\n\ndef f():\n    return 1\n"
    write(tmp_path, "pkg/a.py", content)
    write(tmp_path, "notes.txt", "one\ntwo")
    files = {f.rel_path: f for f in discover(tmp_path).files}
    a = files["pkg/a.py"]
    assert a.language == "python"
    assert a.content_hash == hashlib.sha256(content.encode()).hexdigest()
    assert a.size_bytes == len(content.encode())
    scans = {s.file.rel_path: s for s in scan(tmp_path)}
    assert scans["pkg/a.py"].line_count == 4 and scans["pkg/a.py"].status == FileStatus.PARSED
    assert scans["notes.txt"].status == FileStatus.UNSUPPORTED and scans["notes.txt"].line_count == 2
    assert scans["notes.txt"].file.language is None


def test_directories_listed(tmp_path):
    write(tmp_path, "a/b/c.py")
    write(tmp_path, "d/e.py")
    result = discover(tmp_path)
    assert result.directories == [".", "a", "a/b", "d"]
    assert result.root == tmp_path.resolve()


def test_deterministic_order(tmp_path):
    names = ["zeta.py", "Alpha.py", "beta/x.py", "beta/a.py", "a_dir/z.ts", "m.go"]
    for n in names:
        write(tmp_path, n)
    first = [(s.file.rel_path, s.file.content_hash, s.status) for s in scan(tmp_path)]
    second = [(s.file.rel_path, s.file.content_hash, s.status) for s in scan(tmp_path)]
    assert first == second
    assert [r for r, _, _ in first] == sorted(r for r, _, _ in first)


def test_scan_does_not_write(tmp_path):
    write(tmp_path, "a.py")
    write(tmp_path, "b/c.ts", "export const x = 1;\n")
    before = sorted((p.relative_to(tmp_path).as_posix(), p.stat().st_mtime_ns) for p in tmp_path.rglob("*"))
    list(scan(tmp_path))
    after = sorted((p.relative_to(tmp_path).as_posix(), p.stat().st_mtime_ns) for p in tmp_path.rglob("*"))
    assert before == after


def test_count_lines():
    assert count_lines("") == 0
    assert count_lines("a") == 1
    assert count_lines("a\n") == 1
    assert count_lines("a\nb") == 2
    assert count_lines("a\r\nb\r\n") == 2


def test_detect_language():
    assert detect_language("src/a.py") == "python"
    assert detect_language("A.JAVA") == "java"
    assert detect_language("x.tsx") == "typescript"
    assert detect_language("x.mjs") == "javascript"
    assert detect_language("inc/x.h") == "c"
    assert detect_language("x.hpp") == "cpp"
    assert detect_language("x.kts") == "kotlin"
    assert detect_language("Rakefile") == "ruby"
    assert detect_language("README.md") is None
    assert detect_language(".env") is None
    assert detect_language("Makefile") is None


def test_symlink_outside_root_not_followed(tmp_path):
    outside = tmp_path / "outside"
    write(outside, "leak.py")
    root = tmp_path / "root"
    write(root, "a.py")
    try:
        os.symlink(outside, root / "link", target_is_directory=True)
        os.symlink(outside / "leak.py", root / "leak_link.py")
    except (OSError, NotImplementedError):
        pytest.skip("symlinks not available on this system")
    assert rel_paths(root) == ["a.py"]
    assert rel_paths(root, ScanConfig(follow_symlinks=True)) == ["a.py"]


def test_symlink_inside_root_followed_only_when_enabled(tmp_path):
    write(tmp_path, "real/a.py")
    try:
        os.symlink(tmp_path / "real", tmp_path / "alias", target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks not available on this system")
    assert rel_paths(tmp_path) == ["real/a.py"]
    followed = rel_paths(tmp_path, ScanConfig(follow_symlinks=True))
    assert "real/a.py" in followed and len(followed) == 1  # same real dir is visited once


def test_discover_rejects_non_directory(tmp_path):
    f = write(tmp_path, "a.py")
    with pytest.raises(NotADirectoryError):
        discover(f)


def _junction(target, link) -> None:
    import _winapi  # Windows only; junctions need no special privilege

    _winapi.CreateJunction(str(target), str(link))


@pytest.mark.skipif(os.name != "nt", reason="NTFS junctions are Windows-only")
def test_junction_outside_root_not_followed(tmp_path):
    outside = tmp_path / "outside"
    write(outside, "leak.py")
    root = tmp_path / "root"
    write(root, "a.py")
    _junction(outside, root / "junction")
    assert rel_paths(root) == ["a.py"]
    assert rel_paths(root, ScanConfig(follow_symlinks=True)) == ["a.py"]


@pytest.mark.skipif(os.name != "nt", reason="NTFS junctions are Windows-only")
def test_junction_inside_root(tmp_path):
    write(tmp_path, "real/a.py")
    _junction(tmp_path / "real", tmp_path / "alias")
    assert rel_paths(tmp_path) == ["real/a.py"]
    assert rel_paths(tmp_path, ScanConfig(follow_symlinks=True)) == ["real/a.py"]
