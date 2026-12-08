"""Rust adapter (tree-sitter-rust)."""

from __future__ import annotations

from tree_sitter import Node

from codemap.core.models.types import Language, SymbolKind
from codemap.core.parsers._base import Ctx, TreeSitterAdapter
from codemap.core.parsers.javascript import strip_generics

_TYPES = {
    "struct_item": SymbolKind.STRUCT,
    "union_item": SymbolKind.STRUCT,
    "enum_item": SymbolKind.ENUM,
    "type_item": SymbolKind.TYPE,
}


def _vis(node: Node, ctx: Ctx) -> str:
    for c in node.children:
        if c.type == "visibility_modifier":
            txt = ctx.text(c).replace(" ", "")
            return "public" if txt == "pub" else "internal"
    return "private"


def _is_relative(module: str) -> bool:
    return module in ("self", "super") or module.startswith("self::") or module.startswith("super::")


class RustAdapter(TreeSitterAdapter):
    language = Language.RUST.value
    extensions = (".rs",)
    grammar_module = "tree_sitter_rust"
    call_types = frozenset({"call_expression"})

    def extract(self, root: Node, ctx: Ctx) -> None:
        ctx.impl_traits = {}
        super().extract(root, ctx)
        impls: dict[str, list[str]] = ctx.impl_traits
        for sym in ctx.result.symbols:
            if sym.kind in (SymbolKind.STRUCT, SymbolKind.ENUM) and sym.qualified_name in impls:
                for trait in impls[sym.qualified_name]:
                    if trait not in sym.bases:
                        sym.bases.append(trait)

    def handle(self, node: Node, ctx: Ctx) -> bool:
        t = node.type
        if t == "use_declaration":
            arg = node.child_by_field_name("argument")
            if arg is not None:
                self._use(arg, node, ctx, "")
            return True
        if t == "mod_item":
            name = ctx.text(node.child_by_field_name("name"))
            body = node.child_by_field_name("body")
            if body is None:
                ctx.add_import(name, node, "include", is_relative=True)
                return True
            sym = ctx.add_symbol(name, SymbolKind.NAMESPACE, node, visibility=_vis(node, ctx), body=body)
            with ctx.push(sym.qualified_name, SymbolKind.NAMESPACE):
                self.visit_body(body, ctx)
            return True
        if t in ("function_item", "function_signature_item"):
            name = ctx.text(node.child_by_field_name("name"))
            body = node.child_by_field_name("body")
            kind = SymbolKind.METHOD if ctx.in_type() else SymbolKind.FUNCTION
            sym = ctx.add_symbol(name, kind, node, visibility=_vis(node, ctx), body=body)
            if name == "main" and ctx.scope is None and body is not None:
                ctx.result.has_main = True
            if body is not None:
                with ctx.push(sym.qualified_name, kind):
                    self.visit_body(body, ctx)
            return True
        kind = _TYPES.get(t)
        if kind is not None:
            name = ctx.text(node.child_by_field_name("name"))
            body = node.child_by_field_name("body") if kind != SymbolKind.TYPE else node.child_by_field_name("type")
            ctx.add_symbol(name, kind, node, visibility=_vis(node, ctx), body=body)
            return True
        if t == "trait_item":
            name = ctx.text(node.child_by_field_name("name"))
            body = node.child_by_field_name("body")
            bases: list[str] = []
            bounds = node.child_by_field_name("bounds")
            if bounds is not None:
                bases = [strip_generics(ctx.text(b)) for b in bounds.named_children if b.type != "lifetime"]
            sym = ctx.add_symbol(name, SymbolKind.TRAIT, node, bases=bases, visibility=_vis(node, ctx), body=body)
            with ctx.push(sym.qualified_name, SymbolKind.TRAIT):
                self.visit_body(body, ctx)
            return True
        if t == "impl_item":
            typ = node.child_by_field_name("type")
            trait = node.child_by_field_name("trait")
            body = node.child_by_field_name("body")
            type_name = strip_generics(ctx.text(typ)).lstrip("&").strip() if typ is not None else ""
            if not type_name:
                self.visit_body(body, ctx)
                return True
            qn = ctx.qualify(type_name)
            if trait is not None:
                ctx.impl_traits.setdefault(qn, []).append(strip_generics(ctx.text(trait)))
            with ctx.push(qn, SymbolKind.STRUCT):
                self.visit_body(body, ctx)
            return True
        return False

    def _use(self, arg: Node, stmt: Node, ctx: Ctx, prefix: str) -> None:
        t = arg.type
        join = (lambda p: f"{prefix}::{p}" if prefix and p else (prefix or p))
        if t == "use_as_clause":
            path = ctx.text(arg.child_by_field_name("path")).replace(" ", "")
            alias = arg.child_by_field_name("alias")
            module = join(path)
            ctx.add_import(module, stmt, "use", names=[module.rsplit("::", 1)[-1]],
                           alias=ctx.text(alias) if alias is not None else None, is_relative=_is_relative(module))
        elif t == "scoped_use_list":
            path_node = arg.child_by_field_name("path")
            path = join(ctx.text(path_node).replace(" ", "") if path_node is not None else "")
            lst = arg.child_by_field_name("list")
            simple: list[str] = []
            if lst is not None:
                for item in lst.named_children:
                    if item.type in ("identifier", "self", "crate", "super"):
                        simple.append(ctx.text(item))
                    elif item.type != "comment":
                        self._use(item, stmt, ctx, path)
            if simple or lst is None:
                ctx.add_import(path, stmt, "use", names=simple, is_relative=_is_relative(path))
        elif t == "use_list":
            for item in arg.named_children:
                if item.type != "comment":
                    self._use(item, stmt, ctx, prefix)
        elif t == "use_wildcard":
            txt = ctx.text(arg).replace(" ", "")
            module = join(txt[:-3] if txt.endswith("::*") else txt.rstrip("*"))
            ctx.add_import(module, stmt, "use", names=["*"], is_relative=_is_relative(module))
        else:
            module = join(ctx.text(arg).replace(" ", ""))
            ctx.add_import(module, stmt, "use", names=[module.rsplit("::", 1)[-1]], is_relative=_is_relative(module))

    def call_target(self, node: Node, ctx: Ctx) -> tuple[str, str | None] | None:
        fn = node.child_by_field_name("function")
        if fn is None:
            return None
        if fn.type == "generic_function":
            fn = fn.child_by_field_name("function") or fn
        if fn.type == "identifier":
            return ctx.text(fn), None
        if fn.type == "field_expression":
            field = fn.child_by_field_name("field")
            value = fn.child_by_field_name("value")
            return (ctx.text(field), ctx.text(value) if value is not None else None) if field is not None else None
        if fn.type == "scoped_identifier":
            name = fn.child_by_field_name("name")
            path = fn.child_by_field_name("path")
            return (ctx.text(name), ctx.text(path) if path is not None else None) if name is not None else None
        return None
