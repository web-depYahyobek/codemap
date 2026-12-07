"""Stable node id helpers. CONTRACT: every component builds ids through these functions.

Formats (see docs/graph-schema.md):
    directory  dir:<path>                       root directory is "dir:."
    file       file:<path>
    symbol     sym:<path>#<qualified_name>@<start_line>
    module     mod:<language>:<name>
Paths are posix-style and relative to the project root.
"""

from __future__ import annotations

from pathlib import PurePosixPath

ROOT_DIR_ID = "dir:."


def normalize_rel_path(path: str) -> str:
    """Return a posix relative path without leading './' or trailing '/'. '' and '.' mean root."""
    p = path.replace("\\", "/").strip()
    while p.startswith("./"):
        p = p[2:]
    p = p.rstrip("/")
    return p or "."


def dir_id(path: str) -> str:
    return f"dir:{normalize_rel_path(path)}"


def file_id(path: str) -> str:
    return f"file:{normalize_rel_path(path)}"


def symbol_id(path: str, qualified_name: str, start_line: int) -> str:
    return f"sym:{normalize_rel_path(path)}#{qualified_name}@{start_line}"


def module_id(language: str, name: str) -> str:
    return f"mod:{language}:{name}"


def parent_dir_id(path: str) -> str:
    """Directory id that contains the given file or directory path."""
    parent = str(PurePosixPath(normalize_rel_path(path)).parent)
    return dir_id(parent)


def kind_of(node_id: str) -> str:
    """Return the node kind prefix: 'directory', 'file', 'symbol' or 'module'."""
    prefix = node_id.split(":", 1)[0]
    return {"dir": "directory", "file": "file", "sym": "symbol", "mod": "module"}.get(prefix, "unknown")


def path_of(node_id: str) -> str | None:
    """Relative path for dir/file/symbol ids, None for module ids."""
    prefix, _, rest = node_id.partition(":")
    if prefix in ("dir", "file"):
        return rest
    if prefix == "sym":
        return rest.split("#", 1)[0]
    return None
