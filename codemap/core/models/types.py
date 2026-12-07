"""Shared enums and graph value objects. CONTRACT: change only via the lead.

See docs/graph-schema.md for the meaning of every value.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum


SCHEMA_VERSION = 1
"""Version of the SQLite schema and graph format. Bump when either changes incompatibly."""

SCANNER_VERSION = "0.1.0"
"""Version of the scanner/parser output. Stored with every scan."""


class NodeKind(StrEnum):
    DIRECTORY = "directory"
    FILE = "file"
    SYMBOL = "symbol"
    MODULE = "module"  # external or unresolved import target (e.g. "requests", "java.util")


class SymbolKind(StrEnum):
    FUNCTION = "function"
    METHOD = "method"
    CLASS = "class"
    INTERFACE = "interface"
    STRUCT = "struct"
    ENUM = "enum"
    TRAIT = "trait"
    NAMESPACE = "namespace"  # namespaces, Ruby/Rust modules, Kotlin objects
    TYPE = "type"  # type aliases, TS type declarations


class EdgeKind(StrEnum):
    IMPORTS = "imports"  # file -> file | file -> module
    CALLS = "calls"  # symbol -> symbol (always heuristic in Phase 1)
    CONTAINS = "contains"  # directory -> directory | directory -> file | file -> symbol | symbol -> symbol
    EXTENDS = "extends"  # symbol -> symbol (inheritance and interface implementation)


class Confidence(StrEnum):
    PARSED = "parsed"  # read directly from the syntax tree and resolved deterministically
    HEURISTIC = "heuristic"  # name-based or ambiguous resolution; a likely relationship


class Language(StrEnum):
    PYTHON = "python"
    JAVASCRIPT = "javascript"
    TYPESCRIPT = "typescript"
    JAVA = "java"
    C = "c"
    CPP = "cpp"
    CSHARP = "csharp"
    GO = "go"
    RUST = "rust"
    PHP = "php"
    RUBY = "ruby"
    KOTLIN = "kotlin"


@dataclass(frozen=True, slots=True)
class Evidence:
    """Where an edge comes from. Line numbers are 1-based and inclusive."""

    file: str  # posix path relative to the project root
    start_line: int | None
    end_line: int | None


@dataclass(slots=True)
class GraphEdge:
    source: str  # node id
    target: str  # node id
    kind: EdgeKind
    confidence: Confidence
    evidence: Evidence
    detail: str | None = None  # e.g. the import string as written
    weight: int = 1  # number of occurrences merged into this edge


@dataclass(slots=True)
class GraphNode:
    id: str
    kind: NodeKind
    label: str
    path: str | None = None  # posix relative path (directory/file/symbol's file)
    language: str | None = None
    parent: str | None = None  # containing node id (directory or file or symbol)
    attrs: dict = field(default_factory=dict)
