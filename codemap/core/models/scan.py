"""Data produced by the scanner and parser adapters. CONTRACT: change only via the lead.

The scanner (core/scanner, core/parsers) produces these objects.
The graph/indexer (core/graph, core/storage) consumes them. Nothing here touches the disk.
See docs/parser-interface.md.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path

from .types import SymbolKind


# --------------------------------------------------------------------------- parser output


@dataclass(slots=True)
class SymbolInfo:
    """A declaration found in a file. Lines are 1-based and inclusive."""

    name: str  # simple name, e.g. "run"
    kind: SymbolKind
    qualified_name: str  # dotted path inside the file, e.g. "App.run"; unique per file+start_line
    start_line: int
    end_line: int
    parent: str | None = None  # qualified_name of the enclosing symbol, None at top level
    bases: list[str] = field(default_factory=list)  # superclasses/interfaces exactly as written
    visibility: str | None = None  # "public" | "private" | "protected" | "internal" | None
    signature: str | None = None  # declaration header on one line, max 200 chars, no body


@dataclass(slots=True)
class ImportInfo:
    """One import-like statement. One statement importing several modules gives several ImportInfo."""

    module: str  # target as written: "os.path", "./utils", "java.util.List", "stdio.h", "crate::db"
    line: int
    end_line: int
    kind: str  # "import" | "from" | "require" | "include" | "use" | "using" | "dynamic"
    names: list[str] = field(default_factory=list)  # imported names, e.g. ["join", "exists"]
    alias: str | None = None  # "np" in "import numpy as np"
    is_relative: bool = False  # "./x", "../x", "from . import x", "require_relative"
    level: int = 0  # Python relative-import dot count; 0 elsewhere
    is_system: bool = False  # C/C++ "#include <...>"


@dataclass(slots=True)
class CallInfo:
    """A call site. Resolution to a symbol happens later and is always heuristic."""

    name: str  # callee's last identifier: "helper" for utils.helper(x)
    line: int
    receiver: str | None = None  # "utils" for utils.helper(x), "self" for self.save()
    caller: str | None = None  # qualified_name of the enclosing symbol; None at module level


@dataclass(slots=True)
class ParseResult:
    language: str  # a codemap.core.models.types.Language value
    symbols: list[SymbolInfo] = field(default_factory=list)
    imports: list[ImportInfo] = field(default_factory=list)
    calls: list[CallInfo] = field(default_factory=list)
    package: str | None = None  # declared package/namespace (Java, Kotlin, Go, C#, PHP), else None
    has_main: bool = False  # file defines a program entry (main(), if __name__ == "__main__", ...)
    error_nodes: int = 0  # number of tree-sitter ERROR/MISSING nodes (0 = clean parse)


# --------------------------------------------------------------------------- scanner output


class FileStatus(StrEnum):
    PARSED = "parsed"  # supported language, parsed (possibly with error_nodes > 0)
    UNSUPPORTED = "unsupported"  # text file in a language we do not parse; counted, not parsed
    SKIPPED = "skipped"  # binary, too large, generated: see skip_reason
    ERROR = "error"  # unexpected failure while reading/parsing; see FileScan.error


@dataclass(slots=True)
class ScanConfig:
    max_file_bytes: int = 1_000_000
    respect_gitignore: bool = True
    extra_ignores: list[str] = field(default_factory=list)  # gitignore-style patterns
    include_hidden: bool = False  # dot-files/dot-dirs (".github" etc.)
    follow_symlinks: bool = False


@dataclass(slots=True)
class DiscoveredFile:
    """A file found by discovery. Discovery reads bytes to hash them but never parses."""

    rel_path: str  # posix, relative to root
    abs_path: Path
    language: str | None  # Language value or None if not a supported source language
    size_bytes: int
    content_hash: str  # sha256 hex of the raw bytes ("" when skipped for size)
    is_binary: bool = False
    is_generated: bool = False  # minified, lockfiles, "generated" headers, build output
    is_sensitive: bool = False  # .env, *.pem, id_rsa, credentials files: never exported
    skip_reason: str | None = None  # "binary" | "too_large" | "generated" | None


@dataclass(slots=True)
class DiscoveryResult:
    root: Path
    files: list[DiscoveredFile]
    directories: list[str]  # posix relative paths of every visited directory, root is "."
    ignored_count: int = 0  # entries excluded by ignore rules


@dataclass(slots=True)
class SecretFinding:
    """A likely secret. NEVER carries the secret value or any part of it."""

    rel_path: str
    line: int
    kind: str  # e.g. "aws_access_key", "private_key", "generic_api_key", "sensitive_file"


@dataclass(slots=True)
class FileScan:
    file: DiscoveredFile
    status: FileStatus
    line_count: int = 0
    parse: ParseResult | None = None
    secrets: list[SecretFinding] = field(default_factory=list)
    error: str | None = None  # short message, never file content
