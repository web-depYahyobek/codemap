"""PHP adapter (tree-sitter-php, ``language_php``)."""

from __future__ import annotations

from tree_sitter import Node

from codemap.core.models.types import Language, SymbolKind
from codemap.core.parsers._base import Ctx, TreeSitterAdapter, strip_quotes

_TYPES = {
    "class_declaration": SymbolKind.CLASS,
    "interface_declaration": SymbolKind.INTERFACE,
    "trait_declaration": SymbolKind.TRAIT,
    "enum_declaration": SymbolKind.ENUM,
}
_REQUIRES = {
    "require_expression": "require",
    "require_once_expression": "require",
    "include_expression": "include",
    "include_once_expression": "include",
}
_DIR_MARKERS = ("__DIR__", "dirname(__FILE__)", "dirname( __FILE__ )")


def _names(node: Node, ctx: Ctx) -> list[str]:
    return [ctx.text(c).strip() for c in node.named_children if c.type in ("name", "qualified_name")]


class PhpAdapter(TreeSitterAdapter):
    language = Language.PHP.value
    extensions = (".php",)
    grammar_module = "tree_sitter_php"
    grammar_func = "language_php"
    call_types = frozenset(
        {
            "function_call_expression",
            "member_call_expression",
            "nullsafe_member_call_expression",
            "scoped_call_expression",
            "object_creation_expression",
        }
    )

    def handle(self, node: Node, ctx: Ctx) -> bool:
        t = node.type
        if t == "namespace_definition":
            name = node.child_by_field_name("name")
            if name is not None and ctx.result.package is None:
                ctx.result.package = ctx.text(name).strip()
            self.visit_body(node.child_by_field_name("body"), ctx)
            return True
        if t == "namespace_use_declaration":
            self._use(node, ctx)
            return True
        if t in _REQUIRES:
            self._require(node, ctx, _REQUIRES[t])
            return True
        kind = _TYPES.get(t)
        if kind is not None:
            name = ctx.text(node.child_by_field_name("name"))
            body = node.child_by_field_name("body")
            bases: list[str] = []
            for c in node.named_children:
                if c.type in ("base_clause", "class_interface_clause"):
                    bases.extend(_names(c, ctx))
            if body is not None:  # trait use inside the class body
                for member in body.named_children:
                    if member.type == "use_declaration":
                        bases.extend(_names(member, ctx))
            sym = ctx.add_symbol(name, kind, node, bases=bases, body=body)
            with ctx.push(sym.qualified_name, kind):
                self.visit_body(body, ctx)
            return True
        if t == "method_declaration":
            name = ctx.text(node.child_by_field_name("name"))
            body = node.child_by_field_name("body")
            vis = None
            for c in node.named_children:
                if c.type == "visibility_modifier":
                    vis = ctx.text(c).strip().lower()
            sym = ctx.add_symbol(name, SymbolKind.METHOD, node, visibility=vis or "public", body=body)
            with ctx.push(sym.qualified_name, SymbolKind.METHOD):
                self.visit_body(body, ctx)
            return True
        if t == "function_definition":
            name = ctx.text(node.child_by_field_name("name"))
            body = node.child_by_field_name("body")
            sym = ctx.add_symbol(name, SymbolKind.FUNCTION, node, body=body)
            with ctx.push(sym.qualified_name, SymbolKind.FUNCTION):
                self.visit_body(body, ctx)
            return True
        return False

    def _use(self, node: Node, ctx: Ctx) -> None:
        prefix = ""
        group = node.child_by_field_name("body")
        for c in node.named_children:
            if c.type == "namespace_name" and group is not None:
                prefix = ctx.text(c).strip()
        clauses: list[Node] = [c for c in node.named_children if c.type == "namespace_use_clause"]
        if group is not None:
            clauses.extend(c for c in group.named_children if c.type in ("namespace_use_clause", "namespace_use_group_clause"))
        for clause in clauses:
            alias_node = clause.child_by_field_name("alias")
            target = None
            for c in clause.named_children:
                if alias_node is not None and c.id == alias_node.id:
                    continue
                if c.type in ("qualified_name", "name", "namespace_name"):
                    target = ctx.text(c).strip()
                    break
            if not target:
                continue
            module = f"{prefix}\\{target}" if prefix else target
            module = module.lstrip("\\")
            ctx.add_import(
                module,
                node,
                "use",
                names=[module.rsplit("\\", 1)[-1]],
                alias=ctx.text(alias_node) if alias_node is not None else None,
            )

    def _require(self, node: Node, ctx: Ctx, kind: str) -> None:
        arg = node.named_children[0] if node.named_children else None
        while arg is not None and arg.type == "parenthesized_expression" and arg.named_children:
            arg = arg.named_children[0]
        if arg is None:
            return
        if arg.type in ("string", "encapsed_string"):
            if any(c.type not in ("string_content", "string_value", "escape_sequence") for c in arg.named_children):
                return  # interpolated: not a literal path
            module = strip_quotes(ctx.text(arg))
            ctx.add_import(module, node, kind, is_relative=module.startswith("./") or module.startswith("../"))
            return
        if arg.type == "binary_expression":
            left = arg.child_by_field_name("left")
            right = arg.child_by_field_name("right")
            if left is None or right is None or right.type not in ("string", "encapsed_string"):
                return
            left_text = ctx.text(left).replace(" ", "")
            tail = strip_quotes(ctx.text(right))
            if any(m.replace(" ", "") == left_text for m in _DIR_MARKERS):
                module = "./" + tail.lstrip("/")
                ctx.add_import(module, node, kind, is_relative=True)

    def call_target(self, node: Node, ctx: Ctx) -> tuple[str, str | None] | None:
        t = node.type
        if t == "function_call_expression":
            fn = node.child_by_field_name("function")
            if fn is not None and fn.type in ("name", "qualified_name"):
                return ctx.text(fn).rsplit("\\", 1)[-1], None
            return None
        if t in ("member_call_expression", "nullsafe_member_call_expression"):
            name = node.child_by_field_name("name")
            obj = node.child_by_field_name("object")
            if name is None or name.type != "name":
                return None
            return ctx.text(name), (ctx.text(obj) if obj is not None else None)
        if t == "scoped_call_expression":
            name = node.child_by_field_name("name")
            scope = node.child_by_field_name("scope")
            if name is None or name.type != "name":
                return None
            return ctx.text(name), (ctx.text(scope) if scope is not None else None)
        if t == "object_creation_expression":
            for c in node.named_children:
                if c.type in ("name", "qualified_name"):
                    return ctx.text(c).rsplit("\\", 1)[-1], None
        return None
