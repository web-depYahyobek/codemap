"""Adapter registry: language detection by extension and lazily created, cached adapters.

See docs/parser-interface.md (section "Registry").
"""

from __future__ import annotations

import importlib
import threading
from pathlib import PurePosixPath

from codemap.core.parsers.base import LanguageAdapter

# language -> (module, class name). Modules are imported lazily on first use.
_ADAPTERS: dict[str, tuple[str, str]] = {
    "python": ("codemap.core.parsers.python", "PythonAdapter"),
    "javascript": ("codemap.core.parsers.javascript", "JavaScriptAdapter"),
    "typescript": ("codemap.core.parsers.javascript", "TypeScriptAdapter"),
    "java": ("codemap.core.parsers.java", "JavaAdapter"),
    "c": ("codemap.core.parsers.c_family", "CAdapter"),
    "cpp": ("codemap.core.parsers.c_family", "CppAdapter"),
    "csharp": ("codemap.core.parsers.csharp", "CSharpAdapter"),
    "go": ("codemap.core.parsers.go", "GoAdapter"),
    "rust": ("codemap.core.parsers.rust", "RustAdapter"),
    "php": ("codemap.core.parsers.php", "PhpAdapter"),
    "ruby": ("codemap.core.parsers.ruby", "RubyAdapter"),
    "kotlin": ("codemap.core.parsers.kotlin", "KotlinAdapter"),
}

# extension (lower-case, with dot) -> language. Kept in sync with each adapter's `extensions`.
EXTENSIONS: dict[str, str] = {
    ".py": "python", ".pyi": "python",
    ".js": "javascript", ".mjs": "javascript", ".cjs": "javascript", ".jsx": "javascript",
    ".ts": "typescript", ".mts": "typescript", ".cts": "typescript", ".tsx": "typescript",
    ".java": "java",
    ".c": "c", ".h": "c",
    ".cpp": "cpp", ".cc": "cpp", ".cxx": "cpp", ".hpp": "cpp", ".hh": "cpp", ".hxx": "cpp",
    ".cs": "csharp",
    ".go": "go",
    ".rs": "rust",
    ".php": "php",
    ".rb": "ruby",
    ".kt": "kotlin", ".kts": "kotlin",
}

# extension-less files recognised by name
FILENAMES: dict[str, str] = {
    "rakefile": "ruby",
    "gemfile": "ruby",
}

_CACHE: dict[str, LanguageAdapter] = {}
_LOCK = threading.Lock()


def supported_languages() -> list[str]:
    return sorted(_ADAPTERS)


def detect_language(rel_path: str) -> str | None:
    path = PurePosixPath(rel_path.replace("\\", "/"))
    lower = path.name.lower()
    if lower in FILENAMES:
        return FILENAMES[lower]
    return EXTENSIONS.get(path.suffix.lower())


def get_adapter(language: str) -> LanguageAdapter | None:
    adapter = _CACHE.get(language)
    if adapter is not None:
        return adapter
    spec = _ADAPTERS.get(language)
    if spec is None:
        return None
    with _LOCK:
        adapter = _CACHE.get(language)
        if adapter is None:
            module = importlib.import_module(spec[0])
            adapter = getattr(module, spec[1])()
            _CACHE[language] = adapter
    return adapter


def adapter_for_path(rel_path: str) -> LanguageAdapter | None:
    language = detect_language(rel_path)
    return get_adapter(language) if language else None
