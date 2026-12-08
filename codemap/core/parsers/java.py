"""Java adapter (tree-sitter-java)."""

from __future__ import annotations

from tree_sitter import Node

from codemap.core.models.types import Language, SymbolKind
from codemap.core.parsers._base import Ctx, TreeSitterAdapter
from codemap.core.parsers.javascript import strip_generics

_VIS = ("public", "private", "protected")
_TYPE_DECLS = {
    "class_declaration": SymbolKind.CLASS,
    "record_declaration": SymbolKind.CLASS,
    "interface_declaration": SymbolKind.INTERFACE,
    "annotation_type_declaration": SymbolKind.INTERFACE,
    "enum_declaration": SymbolKind.ENUM,
}


def modifiers_text(node: Node, ctx: Ctx, types: tuple[str, ...] = ("modifiers",)) -> list[str]:
    words: list[str] = []
    for c in node.children:
        if c.type in types:
            for m in c.children:
                if m.type not in ("marker_annotation", "annotation", "attribute_list"):
                    words.append(ctx.text(m).strip())
    return words


def type_list(node: Node | None, ctx: Ctx) -> list[str]:
    if node is None:
        return []
    out: list[str] = []
    for c in node.named_children:
        if c.type == "type_list":
            out.extend(strip_generics(ctx.text(x)) for x in c.named_children)
        elif c.type not in ("comment",):
            out.append(strip_generics(ctx.text(c)))
    return out


class JavaAdapter(TreeSitterAdapter):
    language = Language.JAVA.value
    extensions = (".java",)
    grammar_module = "tree_sitter_java"
    call_types = frozenset({"method_invocation", "object_creation_expression"})

    def handle(self, node: Node, ctx: Ctx) -> bool:
        t = node.type
        if t == "package_declaration":
            for c in node.named_children:
                if c.type in ("scoped_identifier", "identifier"):
                    ctx.result.package = ctx.text(c)
            return True
        if t == "import_declaration":
            target = ""
            wildcard = False
            for c in node.named_children:
                if c.type in ("scoped_identifier", "identifier"):
                    target = ctx.text(c)
                elif c.type == "asterisk":
                    wildcard = True
            if target:
                names = ["*"] if wildcard else [target.rsplit(".", 1)[-1]]
                ctx.add_import(target, node, "import", names=names)
            return True
        kind = _TYPE_DECLS.get(t)
        if kind is not None:
            name = ctx.text(node.child_by_field_name("name"))
            body = node.child_by_field_name("body")
            bases: list[str] = []
            sup = node.child_by_field_name("superclass")
            if sup is not None:
                bases.extend(type_list(sup, ctx))
            bases.extend(type_list(node.child_by_field_name("interfaces"), ctx))
            for c in node.named_children:
                if c.type == "extends_interfaces":
                    bases.extend(type_list(c, ctx))
            mods = modifiers_text(node, ctx)
            vis = next((m for m in mods if m in _VIS), None)
            sym = ctx.add_symbol(name, kind, node, bases=bases, visibility=vis, body=body)
            with ctx.push(sym.qualified_name, kind):
                self.visit_body(body, ctx)
            return True
        if t in ("method_declaration", "constructor_declaration", "compact_constructor_declaration"):
            name = ctx.text(node.child_by_field_name("name"))
            body = node.child_by_field_name("body")
            mods = modifiers_text(node, ctx)
            vis = next((m for m in mods if m in _VIS), None)
            sym = ctx.add_symbol(name, SymbolKind.METHOD, node, visibility=vis, body=body)
            if name == "main" and "static" in mods and ctx.text(node.child_by_field_name("type")) == "void":
                ctx.result.has_main = True
            with ctx.push(sym.qualified_name, SymbolKind.METHOD):
                self.visit_body(body, ctx)
            return True
        return False

    def call_target(self, node: Node, ctx: Ctx) -> tuple[str, str | None] | None:
        if node.type == "object_creation_expression":
            typ = node.child_by_field_name("type")
            return (strip_generics(ctx.text(typ)).rsplit(".", 1)[-1], None) if typ is not None else None
        name = node.child_by_field_name("name")
        if name is None:
            return None
        obj = node.child_by_field_name("object")
        return ctx.text(name), (ctx.text(obj) if obj is not None else None)
