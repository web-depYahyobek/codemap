"""safe_join must reject every way of escaping the project root."""

from __future__ import annotations

import os

import pytest

from codemap.core.scanner import safe_join


def test_valid_paths(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.py").write_text("x = 1\n")
    root = tmp_path.resolve()
    assert safe_join(tmp_path, "src/a.py") == root / "src" / "a.py"
    assert safe_join(tmp_path, "src\\a.py") == root / "src" / "a.py"
    assert safe_join(tmp_path, "./src/a.py") == root / "src" / "a.py"
    assert safe_join(tmp_path, "src/new_file.py") == root / "src" / "new_file.py"  # need not exist
    assert safe_join(tmp_path, "my..file.py") == root / "my..file.py"


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "   ",
        "../etc/passwd",
        "src/../../x",
        "..",
        "..\\..\\windows\\system32",
        "/etc/passwd",
        "\\Windows\\win.ini",
        "C:/Windows/win.ini",
        "c:\\x",
        "C:relative.txt",
        "//server/share/x",
        "\\\\server\\share\\x",
        "a.py:stream",
        "a\x00b.py",
    ],
)
def test_rejects_traversal(tmp_path, bad):
    with pytest.raises(ValueError):
        safe_join(tmp_path, bad)


def test_rejects_symlink_escaping_root(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_text("x")
    root = tmp_path / "root"
    root.mkdir()
    try:
        os.symlink(outside, root / "link", target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks not available on this system")
    with pytest.raises(ValueError):
        safe_join(root, "link/secret.txt")


def test_error_message_does_not_echo_input(tmp_path):
    with pytest.raises(ValueError) as exc:
        safe_join(tmp_path, "../very-secret-name")
    assert "very-secret-name" not in str(exc.value)


@pytest.mark.skipif(os.name != "nt", reason="NTFS junctions are Windows-only")
def test_rejects_junction_escaping_root(tmp_path):
    import _winapi

    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_text("x")
    root = tmp_path / "root"
    root.mkdir()
    _winapi.CreateJunction(str(outside), str(root / "junction"))
    with pytest.raises(ValueError):
        safe_join(root, "junction/secret.txt")
