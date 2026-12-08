"""Shared machinery for tree-sitter based adapters.

Adapters walk the syntax tree manually (node.type / child_by_field_name) instead of using
Query objects, which keeps them robust across grammar versions. A new ``Parser`` is created per
``parse`` call (cheap), so adapters are safe to use from several threads; ``Language`` objects
are cached per process.

Nothing here executes, imports or evaluates the scanned source.
"""

from __future__ import annotations

import importlib
import re
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from typing import ClassVar

from tree_sitter import Language, Node, Parser

from codemap.core.models.scan import CallInfo, ImportInfo, ParseResult, SymbolInfo
from codemap.core.models.types import SymbolKind
from codemap.core.parsers.base import LanguageAdapter

MAX_DEPTH = 400  # recursion guard for pathological (deeply nested / minified) sources
MAX_SIGNATURE = 200
_WS = re.compile(r"\s+")
_TRAILER = re.compile(r"\s*(\{|:|=>|=|;)\s*$")

_LANG_CACHE: dict[tuple[str, str], Language] = {}
_LANG_LOCK = threading.Lock()


def load_language(module: str, func: str = "language") -> Language:
    """Load and cache a tree-sitter Language from a grammar wheel."""
    key = (module, func)
    lang = _LANG_CACHE.get(key)
    if lang is None:
        with _LANG_LOCK:
            lang = _LANG_CACHE.get(key)
            if lang is None:
                mod = importlib.import_module(module)
                lang = Language(getattr(mod, func)())
                _LANG_CACHE[key] = lang
    return lang


def start_line(node: Node) -> int:
    return node.start_point[0] + 1


def end_line(node: Node) -> int:
    """1-based inclusive end line; a node ending at column 0 of the next line ends one line earlier."""
    row, col = node.end_point
    if col == 0 and row > node.start_point[0]:
        return row
    return row + 1


def count_errors(root: Node) -> int:
    """Count ERROR and MISSING nodes, only descending into subtrees that contain errors."""
    if not root.has_error:
        return 0
    count = 0
    stack = [root]
    while stack:
        node = stack.pop()
        if node.is_error or node.is_missing:
            count += 1
        for child in node.children:
            if child.has_error or child.is_missing:
                stack.append(child)
    return count


def strip_quotes(text: str) -> str:
    text = text.strip()
    for q in ('"""', "'''", '"', "'", "`"):
        if len(text) >= 2 * len(q) and text.startswith(q) and text.endswith(q):
            return text[len(q) : -len(q)]
    return text


class Ctx:
    """Per-parse state: source bytes, the result being built and the enclosing-symbol stack."""

    def __init__(self, source: bytes, result: ParseResult, rel_path: str) -> None:
        self.src = source
        self.result = result
        self.rel_path = rel_path
        self._scopes: list[tuple[str, SymbolKind]] = []
        self.depth = 0

    # ---------------------------------------------------------------- text helpers
    def text(self, node: Node | None) -> str:
        if node is None:
            return ""
        return self.src[node.start_byte : node.end_byte].decode("utf-8", errors="replace")

    def signature(self, node: Node, body: Node | None = None) -> str:
        end = body.start_byte if body is not None else node.end_byte
        end = min(end, node.start_byte + 2000)
        raw = self.src[node.start_byte : end].decode("utf-8", errors="replace")
        sig = _WS.sub(" ", raw).strip()
        prev = None
        while prev != sig:
            prev = sig
            sig = _TRAILER.sub("", sig)
        if len(sig) > MAX_SIGNATURE:
            sig = sig[: MAX_SIGNATURE - 3].rstrip() + "..."
        return sig

    # ---------------------------------------------------------------- scopes
    @property
    def scope(self) -> str | None:
        return self._scopes[-1][0] if self._scopes else None

    @property
    def scope_kind(self) -> SymbolKind | None:
        return self._scopes[-1][1] if self._scopes else None

    def in_type(self) -> bool:
        return self.scope_kind in (
            SymbolKind.CLASS,
            SymbolKind.INTERFACE,
            SymbolKind.STRUCT,
            SymbolKind.ENUM,
            SymbolKind.TRAIT,
        )

    @contextmanager
    def push(self, qualified_name: str, kind: SymbolKind) -> Iterator[None]:
        self._scopes.append((qualified_name, kind))
        try:
            yield
        finally:
            self._scopes.pop()

    def qualify(self, name: str, parent: str | None = None) -> str:
        parent = self.scope if parent is None else parent
        return f"{parent}.{name}" if parent else name

    # ---------------------------------------------------------------- recording
    def add_symbol(
        self,
        name: str,
        kind: SymbolKind,
        node: Node,
        *,
        parent: str | None = None,
        use_scope: bool = True,
        bases: list[str] | None = None,
        visibility: str | None = None,
        body: Node | None = None,
        signature: str | None = None,
        name_node: Node | None = None,
    ) -> SymbolInfo:
        if parent is None and use_scope:
            parent = self.scope
        qn = f"{parent}.{name}" if parent else name
        if signature is None:
            signature = self.signature(node, body)
        sym = SymbolInfo(
            name=name,
            kind=kind,
            qualified_name=qn,
            start_line=start_line(node),
            end_line=end_line(node),
            parent=parent,
            bases=[b for b in (bases or []) if b],
            visibility=visibility,
            signature=signature or None,
        )
        self.result.symbols.append(sym)
        return sym

    def add_import(
        self,
        module: str,
        node: Node,
        kind: str,
        *,
        names: list[str] | None = None,
        alias: str | None = None,
        is_relative: bool = False,
        level: int = 0,
        is_system: bool = False,
    ) -> None:
        module = module.strip()
        if not module:
            return
        self.result.imports.append(
            ImportInfo(
                module=module,
                line=start_line(node),
                end_line=end_line(node),
                kind=kind,
                names=list(names or []),
                alias=alias,
                is_relative=is_relative,
                level=level,
                is_system=is_system,
            )
        )

    def add_call(self, name: str, node: Node, receiver: str | None = None) -> None:
        name = name.strip()
        if not name or len(name) > 200:
            return
        if receiver is not None:
            receiver = _WS.sub(" ", receiver).strip()
            if len(receiver) > 100:
                receiver = receiver[:100]
        self.result.calls.append(
            CallInfo(name=name, line=start_line(node), receiver=receiver or None, caller=self.scope)
        )


class TreeSitterAdapter(LanguageAdapter):
    """Base class: subclasses define ``_language_for``, ``handle`` and optionally ``call_target``."""

    language: ClassVar[str]
    extensions: ClassVar[tuple[str, ...]]
    grammar_module: ClassVar[str]
    grammar_func: ClassVar[str] = "language"
    call_types: ClassVar[frozenset[str]] = frozenset()

    def _language_for(self, rel_path: str) -> Language:
        return load_language(self.grammar_module, self.grammar_func)

    def parse(self, source: bytes, rel_path: str) -> ParseResult:
        result = ParseResult(language=self.language)
        try:
            parser = Parser(self._language_for(rel_path))
            tree = parser.parse(source)
        except Exception:  # noqa: BLE001 - adapters never raise
            result.error_nodes = 1
            return result
        root = tree.root_node
        try:
            result.error_nodes = count_errors(root)
        except Exception:  # noqa: BLE001
            result.error_nodes = max(result.error_nodes, 1)
        ctx = Ctx(source, result, rel_path)
        try:
            self.extract(root, ctx)
        except RecursionError:
            result.error_nodes += 1
        except Exception:  # noqa: BLE001 - keep partial result
            result.error_nodes += 1
        return result

    # ------------------------------------------------------------------ walking
    def extract(self, root: Node, ctx: Ctx) -> None:
        self.visit_children(root, ctx)
        self.finish(root, ctx)

    def finish(self, root: Node, ctx: Ctx) -> None:
        """Hook for post-processing (e.g. has_main)."""

    def visit(self, node: Node, ctx: Ctx) -> None:
        if ctx.depth > MAX_DEPTH:
            return
        if self.handle(node, ctx):
            return
        if node.type in self.call_types:
            try:
                target = self.call_target(node, ctx)
            except Exception:  # noqa: BLE001
                target = None
            if target:
                ctx.add_call(target[0], node, target[1])
        self.visit_children(node, ctx)

    def visit_children(self, node: Node | None, ctx: Ctx) -> None:
        if node is None:
            return
        ctx.depth += 1
        try:
            for child in node.named_children:
                self.visit(child, ctx)
        finally:
            ctx.depth -= 1

    def visit_body(self, node: Node | None, ctx: Ctx) -> None:
        """Visit a declaration body (block or bare expression) one level deeper."""
        if node is None:
            return
        ctx.depth += 1
        try:
            self.visit(node, ctx)
        finally:
            ctx.depth -= 1

    def handle(self, node: Node, ctx: Ctx) -> bool:
        """Handle declaration/import nodes. Return True if the subtree was fully handled."""
        return False

    def call_target(self, node: Node, ctx: Ctx) -> tuple[str, str | None] | None:
        """Return (callee name, receiver) for a call node."""
        return None


def split_callee(ctx: Ctx, fn: Node | None, member_types: dict[str, tuple[str, str]]) -> tuple[str, str | None] | None:
    """Generic callee splitter.

    member_types maps a member-access node type to (object_field, property_field).
    """
    if fn is None:
        return None
    spec = member_types.get(fn.type)
    if spec is not None:
        obj = fn.child_by_field_name(spec[0])
        prop = fn.child_by_field_name(spec[1])
        if prop is None:
            return None
        return ctx.text(prop), (ctx.text(obj) if obj is not None else None)
    if fn.type in ("identifier", "name", "simple_identifier", "field_identifier", "constant"):
        return ctx.text(fn), None
    return None
