"""Ruby adapter (tree-sitter-ruby)."""

from __future__ import annotations

from tree_sitter import Node

from codemap.core.models.types import Language, SymbolKind
from codemap.core.parsers._base import Ctx, TreeSitterAdapter, strip_quotes

_REQUIRE = {"require": False, "require_relative": True, "load": False}
_VIS_WORDS = ("private", "protected", "public")


def _literal_string(node: Node | None, ctx: Ctx) -> str | None:
    if node is None or node.type != "string":
        return None
    if any(c.type == "interpolation" for c in node.named_children):
        return None
    return strip_quotes(ctx.text(node))


class RubyAdapter(TreeSitterAdapter):
    language = Language.RUBY.value
    extensions = (".rb",)
    grammar_module = "tree_sitter_ruby"
    call_types = frozenset({"call"})

    def handle(self, node: Node, ctx: Ctx) -> bool:
        t = node.type
        if t == "call":
            method = node.child_by_field_name("method")
            if node.child_by_field_name("receiver") is None and method is not None:
                word = ctx.text(method)
                if word in _REQUIRE:
                    args = node.child_by_field_name("arguments")
                    first = args.named_children[0] if args is not None and args.named_children else None
                    module = _literal_string(first, ctx)
                    if module:
                        rel = _REQUIRE[word] or module.startswith("./") or module.startswith("../")
                        ctx.add_import(module, node, "require", is_relative=rel)
                        return True
            return False
        if t in ("class", "module"):
            name_node = node.child_by_field_name("name")
            if name_node is None:
                return False
            raw = ctx.text(name_node).replace(" ", "").lstrip(":")
            parts = [p for p in raw.split("::") if p]
            name = parts[-1] if parts else raw
            prefix = ".".join(parts[:-1])
            parent = (f"{ctx.scope}.{prefix}" if ctx.scope else prefix) if prefix else ctx.scope
            kind = SymbolKind.CLASS if t == "class" else SymbolKind.NAMESPACE
            bases: list[str] = []
            sup = node.child_by_field_name("superclass")
            if sup is not None:
                bases.append(ctx.text(sup).lstrip("<").strip())
            body = node.child_by_field_name("body")
            if body is not None:
                for c in body.named_children:
                    if c.type == "call" and c.child_by_field_name("receiver") is None and ctx.text(c.child_by_field_name("method")) == "include":
                        args = c.child_by_field_name("arguments")
                        if args is not None:
                            bases.extend(ctx.text(a) for a in args.named_children if a.type in ("constant", "scope_resolution"))
            sym = ctx.add_symbol(name, kind, node, parent=parent, use_scope=False, bases=bases, body=body)
            with ctx.push(sym.qualified_name, kind):
                self._body(body, ctx)
            return True
        if t in ("method", "singleton_method"):
            name = ctx.text(node.child_by_field_name("name"))
            body = node.child_by_field_name("body")
            in_container = ctx.scope_kind in (SymbolKind.CLASS, SymbolKind.NAMESPACE)
            kind = SymbolKind.METHOD if in_container else SymbolKind.FUNCTION
            vis = getattr(ctx, "member_vis", None) if in_container and t == "method" else ("public" if in_container else None)
            sig_end = node.child_by_field_name("parameters")
            if sig_end is not None:
                head = ctx.src[node.start_byte : min(sig_end.end_byte, node.start_byte + 2000)].decode("utf-8", "replace")
            else:
                head = ctx.text(node).split("\n", 1)[0].split(";", 1)[0]
            signature = " ".join(head.split())[:200]
            sym = ctx.add_symbol(name, kind, node, visibility=vis, signature=signature)
            with ctx.push(sym.qualified_name, kind):
                self.visit_body(body, ctx)
            return True
        return False

    def _body(self, body: Node | None, ctx: Ctx) -> None:
        if body is None:
            return
        ctx.depth += 1
        saved = getattr(ctx, "member_vis", None)
        ctx.member_vis = "public"
        try:
            for child in body.named_children:
                if child.type == "identifier" and ctx.text(child) in _VIS_WORDS:
                    ctx.member_vis = ctx.text(child)
                    continue
                self.visit(child, ctx)
        finally:
            ctx.depth -= 1
            ctx.member_vis = saved

    def call_target(self, node: Node, ctx: Ctx) -> tuple[str, str | None] | None:
        method = node.child_by_field_name("method")
        if method is None:
            return None
        name = ctx.text(method)
        if name in ("include", "extend", "attr_accessor", "attr_reader", "attr_writer") + _VIS_WORDS:
            return None
        recv = node.child_by_field_name("receiver")
        return name, (ctx.text(recv) if recv is not None else None)
