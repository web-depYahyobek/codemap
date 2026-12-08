"""Path and secret safety helpers shared by the export builder, the API and the CLI.

Prefers the scanner's implementations (``codemap.core.scanner.safe_join`` / ``detect_secrets``);
falls back to strict local versions if the scanner is unavailable.
"""

from __future__ import annotations

import re
from pathlib import Path, PurePosixPath, PureWindowsPath

_DRIVE = re.compile(r"^[A-Za-z]:")

_FALLBACK_SECRET_PATTERNS = [
    re.compile(r"(?<![A-Z0-9])(?:AKIA|ASIA)[0-9A-Z]{16}(?![A-Z0-9])"),
    re.compile(r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY"),
    re.compile(r"gh[pousr]_[A-Za-z0-9]{36,}"),
    re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}"),
    re.compile(r"AIza[0-9A-Za-z_\-]{35}"),
    re.compile(r"[sr]k_live_[0-9A-Za-z]{16,}"),
    re.compile(r"""(?i)(?:secret|token|api[_\-]?key|apikey|password|passwd)\w{0,40}["']?\s{0,8}(?::=|=>|=|:)\s{0,8}["'`][^"'`\s]{8,}"""),
]


def validate_rel_path(rel_path: str) -> str:
    """Lexical check of a project-relative path. Returns the posix form or raises ValueError."""
    if not isinstance(rel_path, str) or not rel_path.strip():
        raise ValueError("empty path")
    if "\x00" in rel_path:
        raise ValueError("invalid path")
    norm = rel_path.strip().replace("\\", "/")
    if norm.startswith("/") or _DRIVE.match(norm) or PureWindowsPath(rel_path).drive:
        raise ValueError("absolute paths are not allowed")
    if ":" in norm:
        raise ValueError("invalid path")
    parts = [p for p in PurePosixPath(norm).parts if p not in ("", ".")]
    if any(p == ".." for p in parts):
        raise ValueError("path escapes the project root")
    return "/".join(parts) or "."


def safe_join(root: Path, rel_path: str) -> Path:
    """Resolve ``rel_path`` under ``root``; ValueError on traversal, absolute paths or symlink escape."""
    try:
        from codemap.core.scanner import safe_join as scanner_safe_join
    except Exception:  # pragma: no cover - scanner always present in practice
        scanner_safe_join = None
    validate_rel_path(rel_path)
    if scanner_safe_join is not None:
        return scanner_safe_join(Path(root), rel_path)
    root_resolved = Path(root).resolve()
    resolved = root_resolved.joinpath(validate_rel_path(rel_path)).resolve(strict=False)
    if resolved != root_resolved and not resolved.is_relative_to(root_resolved):
        raise ValueError("path escapes the project root")
    return resolved


def secret_lines(text: str, rel_path: str) -> set[int]:
    """1-based line numbers that look like they contain a secret (values are never returned)."""
    try:
        from codemap.core.scanner import detect_secrets
    except Exception:  # pragma: no cover
        detect_secrets = None
    lines: set[int] = set()
    if detect_secrets is not None:
        try:
            return {f.line for f in detect_secrets(text, rel_path) if f.kind != "sensitive_file"}
        except Exception:
            pass  # fall through to the conservative local patterns
    for i, line in enumerate(text.splitlines(), 1):
        if any(p.search(line) for p in _FALLBACK_SECRET_PATTERNS):
            lines.add(i)
    return lines
