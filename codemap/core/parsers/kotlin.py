"""Kotlin adapter (tree-sitter-kotlin)."""

from __future__ import annotations

from tree_sitter import Node

from codemap.core.models.types import Language, SymbolKind
from codemap.core.parsers._base import Ctx, TreeSitterAdapter
from codemap.core.parsers.javascript import strip_generics

_BODIES = ("class_body", "enum_class_body")
_VIS = ("public", "private", "protected", "internal")


def _child(node: Node, *types: str) -> Node | None:
    for c in node.named_children:
        if c.type in types:
            return c
    return None


def _modifier_words(node: Node, ctx: Ctx) -> list[str]:
    mods = _child(node, "modifiers")
    if mods is None:
        return []
    return [ctx.text(c).strip() for c in mods.named_children if c.type not in ("annotation",)]


class KotlinAdapter(TreeSitterAdapter):
    language = Language.KOTLIN.value
    extensions = (".kt", ".kts")
    grammar_module = "tree_sitter_kotlin"
    call_types = frozenset({"call_expression"})

    def handle(self, node: Node, ctx: Ctx) -> bool:
        t = node.type
        if t == "package_header":
            q = _child(node, "qualified_identifier", "identifier")
            if q is not None:
                ctx.result.package = ctx.text(q).replace(" ", "")
            return True
        if t in ("import", "import_header"):
            q = _child(node, "qualified_identifier", "identifier")
            if q is None:
                return True
            module = ctx.text(q).replace(" ", "")
            wildcard = any(c.type == "*" or ctx.text(c) == ".*" for c in node.children if not c.is_named)
            alias = None
            for c in node.named_children:
                if c.id != q.id and c.type in ("identifier", "import_alias"):
                    alias = ctx.text(c).replace("as", "", 1).strip() if c.type == "import_alias" else ctx.text(c)
            names = ["*"] if wildcard else [module.rsplit(".", 1)[-1]]
            ctx.add_import(module, node, "import", names=names, alias=alias)
            return True
        if t == "class_declaration":
            name_node = node.child_by_field_name("name") or _child(node, "type_identifier", "identifier")
            if name_node is None:
                return False
            mods = _modifier_words(node, ctx)
            body = _child(node, *_BODIES)
            if any(not c.is_named and c.type == "interface" for c in node.children):
                kind = SymbolKind.INTERFACE
            elif "enum" in mods or (body is not None and body.type == "enum_class_body"):
                kind = SymbolKind.ENUM
            else:
                kind = SymbolKind.CLASS
            self._type(node, ctx, ctx.text(name_node), kind, body, mods)
            return True
        if t == "object_declaration":
            name_node = node.child_by_field_name("name") or _child(node, "type_identifier", "identifier")
            if name_node is None:
                return False
            self._type(node, ctx, ctx.text(name_node), SymbolKind.NAMESPACE, _child(node, "class_body"), _modifier_words(node, ctx))
            return True
        if t == "companion_object":
            self.visit_body(_child(node, "class_body"), ctx)
            return True
        if t == "function_declaration":
            name_node = node.child_by_field_name("name") or _child(node, "simple_identifier", "identifier")
            if name_node is None:
                return False
            name = ctx.text(name_node)
            body = _child(node, "function_body")
            mods = _modifier_words(node, ctx)
            kind = SymbolKind.METHOD if (ctx.in_type() or ctx.scope_kind == SymbolKind.NAMESPACE) else SymbolKind.FUNCTION
            vis = next((m for m in mods if m in _VIS), "public")
            sym = ctx.add_symbol(name, kind, node, visibility=vis, body=body)
            if name == "main" and ctx.scope is None:
                ctx.result.has_main = True
            with ctx.push(sym.qualified_name, kind):
                self.visit_body(body, ctx)
            return True
        return False

    def _type(self, node: Node, ctx: Ctx, name: str, kind: SymbolKind, body: Node | None, mods: list[str]) -> None:
        bases: list[str] = []
        specs = _child(node, "delegation_specifiers")
        holders = [specs] if specs is not None else []
        holders.extend(c for c in node.named_children if c.type == "delegation_specifier")
        for holder in holders:
            items = holder.named_children if holder.type == "delegation_specifiers" else [holder]
            for spec in items:
                target = spec
                if target.type == "delegation_specifier" and target.named_children:
                    target = target.named_children[0]
                if target.type in ("constructor_invocation", "explicit_delegation") and target.named_children:
                    target = target.named_children[0]
                txt = strip_generics(ctx.text(target)).strip()
                if txt:
                    bases.append(txt)
        vis = next((m for m in mods if m in _VIS), "public")
        sym = ctx.add_symbol(name, kind, node, bases=bases, visibility=vis, body=body)
        with ctx.push(sym.qualified_name, kind):
            self.visit_body(body, ctx)

    def call_target(self, node: Node, ctx: Ctx) -> tuple[str, str | None] | None:
        fn = node.named_children[0] if node.named_children else None
        if fn is None:
            return None
        if fn.type in ("identifier", "simple_identifier"):
            return ctx.text(fn), None
        if fn.type == "navigation_expression":
            parts = fn.named_children
            if len(parts) >= 2:
                last = parts[-1]
                if last.type == "navigation_suffix" and last.named_children:
                    last = last.named_children[-1]
                if last.type in ("identifier", "simple_identifier"):
                    return ctx.text(last), ctx.text(parts[0])
        return None
