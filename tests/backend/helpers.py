"""Test helpers: a fake scanner returning hand-made ParseResults for files on disk."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Callable

from codemap.core.models.scan import (
    CallInfo,
    DiscoveredFile,
    DiscoveryResult,
    FileScan,
    FileStatus,
    ImportInfo,
    ParseResult,
    SecretFinding,
    SymbolInfo,
)
from codemap.core.models.types import SymbolKind

EXT_LANG = {
    ".py": "python", ".js": "javascript", ".jsx": "javascript", ".mjs": "javascript", ".cjs": "javascript",
    ".ts": "typescript", ".tsx": "typescript", ".java": "java", ".kt": "kotlin", ".c": "c", ".h": "c",
    ".cpp": "cpp", ".hpp": "cpp", ".cs": "csharp", ".go": "go", ".rs": "rust", ".php": "php", ".rb": "ruby",
}


def sym(name: str, kind: str = "function", start: int = 1, end: int | None = None, parent: str | None = None,
        bases: list[str] | None = None, signature: str | None = None) -> SymbolInfo:
    qn = f"{parent}.{name}" if parent else name
    return SymbolInfo(name=name, kind=SymbolKind(kind), qualified_name=qn, start_line=start,
                      end_line=end or start, parent=parent, bases=list(bases or []), signature=signature)


def imp(module: str, line: int = 1, kind: str = "import", **kw) -> ImportInfo:
    return ImportInfo(module=module, line=line, end_line=line, kind=kind, **kw)


def call(name: str, line: int, caller: str | None, receiver: str | None = None) -> CallInfo:
    return CallInfo(name=name, line=line, receiver=receiver, caller=caller)


class FakeScanner:
    """discover() walks real files under root; analyze_file() returns ``parses[rel_path]``.

    ``parses`` values are ParseResult objects or callables(text) -> ParseResult.
    Records which files were analyzed in ``analyzed``.
    """

    def __init__(self, parses: dict[str, ParseResult | Callable[[str], ParseResult]] | None = None,
                 secrets: dict[str, list[int]] | None = None, sensitive: set[str] | None = None) -> None:
        self.parses = dict(parses or {})
        self.secrets = dict(secrets or {})
        self.sensitive = set(sensitive or ())
        self.analyzed: list[str] = []

    def discover(self, root: Path, config=None) -> DiscoveryResult:
        files, dirs = [], ["."]
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames.sort()
            rel_dir = Path(dirpath).relative_to(root).as_posix()
            if rel_dir != ".":
                dirs.append(rel_dir)
            for fn in sorted(filenames):
                p = Path(dirpath) / fn
                rel = p.relative_to(root).as_posix()
                data = p.read_bytes()
                files.append(DiscoveredFile(
                    rel_path=rel, abs_path=p, language=EXT_LANG.get(p.suffix), size_bytes=len(data),
                    content_hash=hashlib.sha256(data).hexdigest(), is_sensitive=rel in self.sensitive,
                    is_binary=b"\x00" in data[:8192], skip_reason="binary" if b"\x00" in data[:8192] else None))
        return DiscoveryResult(root=root, files=sorted(files, key=lambda f: f.rel_path), directories=sorted(dirs))

    def analyze_file(self, root: Path, d: DiscoveredFile) -> FileScan:
        self.analyzed.append(d.rel_path)
        if d.skip_reason:
            return FileScan(file=d, status=FileStatus.SKIPPED)
        text = d.abs_path.read_text(encoding="utf-8", errors="replace")
        lines = text.count("\n") + (0 if text.endswith("\n") or not text else 1)
        secrets = [SecretFinding(d.rel_path, ln, "aws_access_key") for ln in self.secrets.get(d.rel_path, [])]
        if d.is_sensitive:
            secrets.append(SecretFinding(d.rel_path, 1, "sensitive_file"))
        if d.language is None:
            return FileScan(file=d, status=FileStatus.UNSUPPORTED, line_count=lines, secrets=secrets)
        spec = self.parses.get(d.rel_path)
        if callable(spec):
            parse = spec(text)
        elif spec is not None:
            parse = spec
        else:
            parse = ParseResult(language=d.language)
        return FileScan(file=d, status=FileStatus.PARSED, line_count=lines, parse=parse, secrets=secrets)


def write_tree(root: Path, files: dict[str, str]) -> None:
    for rel, text in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
