"""Path safety helpers."""

from __future__ import annotations

import re
from pathlib import Path, PurePosixPath, PureWindowsPath

_DRIVE = re.compile(r"^[A-Za-z]:")


def safe_join(root: Path, rel_path: str) -> Path:
    """Join a project-relative path to ``root`` and return the resolved absolute path.

    Raises ValueError for absolute paths, drive letters, UNC paths, ``..`` components, NUL
    bytes, alternate data streams, or a result (after resolving symlinks) outside ``root``.
    """
    if not isinstance(rel_path, str) or not rel_path.strip():
        raise ValueError("empty path")
    if "\x00" in rel_path:
        raise ValueError("invalid path")
    norm = rel_path.replace("\\", "/")
    if norm.startswith("/") or _DRIVE.match(norm) or PureWindowsPath(rel_path).drive or PureWindowsPath(rel_path).root:
        raise ValueError("absolute paths are not allowed")
    if ":" in norm:
        raise ValueError("invalid path")
    parts = PurePosixPath(norm).parts
    if any(p == ".." for p in parts):
        raise ValueError("path escapes the project root")
    root_resolved = Path(root).resolve()
    candidate = root_resolved.joinpath(*[p for p in parts if p not in ("", ".")])
    resolved = candidate.resolve(strict=False)
    if resolved != root_resolved and not resolved.is_relative_to(root_resolved):
        raise ValueError("path escapes the project root")
    return resolved
