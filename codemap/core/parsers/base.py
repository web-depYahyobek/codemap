"""Language adapter interface. CONTRACT: change only via the lead. See docs/parser-interface.md."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import ClassVar

from codemap.core.models.scan import ParseResult


class LanguageAdapter(ABC):
    """One adapter per language. Adapters are pure: bytes in, ParseResult out.

    They must never execute, import, or evaluate the scanned source, never touch the disk or
    network, and never raise on malformed input (return a partial result with error_nodes > 0).
    """

    language: ClassVar[str]  # a codemap.core.models.types.Language value
    extensions: ClassVar[tuple[str, ...]]  # lower-case, with dot: (".py", ".pyi")

    @abstractmethod
    def parse(self, source: bytes, rel_path: str) -> ParseResult:
        """Parse one file. rel_path is posix and relative to the project root (for context only)."""
