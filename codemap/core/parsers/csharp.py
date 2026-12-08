"""C# adapter (tree-sitter-c-sharp)."""

from __future__ import annotations

from tree_sitter import Node

from codemap.core.models.types import Language, SymbolKind
from codemap.core.parsers._base import Ctx, TreeSitterAdapter
from codemap.core.parsers.javascript import strip_generics

_VIS = ("public", "private", "protected", "internal")
_TYPES = {
    "class_declaration": SymbolKind.CLASS,
    "record_declaration": SymbolKind.CLASS,
    "record_struct_declaration": SymbolKind.STRUCT,
    "struct_declaration": SymbolKind.STRUCT,
    "interface_declaration": SymbolKind.INTERFACE,
    "enum_declaration": SymbolKind.ENUM,
}
_METHODS = frozenset({"method_declaration", "constructor_declaration", "destructor_declaration", "local_function_statement"})


def _modifiers(node: Node, ctx: Ctx) -> list[str]:
    return [ctx.text(c).strip() for c in node.children if c.type == "modifier"]


def _name_text(ctx: Ctx, node: Node | None) -> str:
    if node is None:
        return ""
    return strip_generics(ctx.text(node))


class CSharpAdapter(TreeSitterAdapter):
    language = Language.CSHARP.value
    extensions = (".cs",)
    grammar_module = "tree_sitter_c_sharp"
    call_types = frozenset({"invocation_expression", "object_creation_expression"})

    def handle(self, node: Node, ctx: Ctx) -> bool:
        t = node.type
        if t == "using_directive":
            alias_node = node.child_by_field_name("name")
            target = None
            for c in node.named_children:
                if c is not None and alias_node is not None and c.id == alias_node.id:
                    continue
                if c.type in ("identifier", "qualified_name", "generic_name", "alias_qualified_name"):
                    target = c
            if target is None and alias_node is not None:
                target, alias_node = alias_node, None
            if target is not None:
                module = ctx.text(target).replace(" ", "")
                alias = ctx.text(alias_node) if alias_node is not None else None
                ctx.add_import(module, node, "using", alias=alias)
            return True
        if t == "file_scoped_namespace_declaration":
            if ctx.result.package is None:
                ctx.result.package = ctx.text(node.child_by_field_name("name")).replace(" ", "")
            self.visit_children(node, ctx)
            return True
        if t == "namespace_declaration":
            name = ctx.text(node.child_by_field_name("name")).replace(" ", "")
            if ctx.result.package is None:
                ctx.result.package = name
            body = node.child_by_field_name("body")
            sym = ctx.add_symbol(name, SymbolKind.NAMESPACE, node, body=body)
            with ctx.push(sym.qualified_name, SymbolKind.NAMESPACE):
                self.visit_body(body, ctx)
            return True
        kind = _TYPES.get(t)
        if kind is not None:
            name = ctx.text(node.child_by_field_name("name"))
            body = node.child_by_field_name("body")
            bases: list[str] = []
            for c in node.named_children:
                if c.type == "base_list":
                    for b in c.named_children:
                        if b.type == "primary_constructor_base_type":
                            b = b.named_children[0] if b.named_children else b
                        if b.type not in ("argument_list", "comment"):
                            bases.append(_name_text(ctx, b))
            vis = next((m for m in _modifiers(node, ctx) if m in _VIS), None)
            sym = ctx.add_symbol(name, kind, node, bases=bases, visibility=vis, body=body)
            if kind != SymbolKind.ENUM:
                with ctx.push(sym.qualified_name, kind):
                    self.visit_body(body, ctx)
            return True
        if t in _METHODS:
            name = ctx.text(node.child_by_field_name("name"))
            if not name:
                return False
            body = node.child_by_field_name("body")
            mods = _modifiers(node, ctx)
            vis = next((m for m in mods if m in _VIS), None)
            kind = SymbolKind.METHOD if ctx.in_type() else SymbolKind.FUNCTION
            sym = ctx.add_symbol(name, kind, node, visibility=vis, body=body)
            if name == "Main" and "static" in mods and t == "method_declaration":
                ctx.result.has_main = True
            with ctx.push(sym.qualified_name, kind):
                self.visit_body(body, ctx)
            return True
        return False

    def call_target(self, node: Node, ctx: Ctx) -> tuple[str, str | None] | None:
        if node.type == "object_creation_expression":
            typ = node.child_by_field_name("type")
            return (_name_text(ctx, typ).rsplit(".", 1)[-1], None) if typ is not None else None
        fn = node.child_by_field_name("function")
        if fn is None:
            return None
        if fn.type in ("identifier", "generic_name"):
            return _name_text(ctx, fn), None
        if fn.type == "member_access_expression":
            name = fn.child_by_field_name("name")
            expr = fn.child_by_field_name("expression")
            if name is None:
                return None
            return _name_text(ctx, name), (ctx.text(expr) if expr is not None else None)
        return None
