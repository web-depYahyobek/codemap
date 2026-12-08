"""Go adapter (tree-sitter-go)."""

from __future__ import annotations

from tree_sitter import Node

from codemap.core.models.types import Language, SymbolKind
from codemap.core.parsers._base import Ctx, TreeSitterAdapter, split_callee, strip_quotes


def _vis(name: str) -> str:
    return "public" if name[:1].isupper() else "private"


def _base_type(text: str) -> str:
    text = text.strip().lstrip("*").strip()
    i = text.find("[")
    return text[:i] if i > 0 else text


class GoAdapter(TreeSitterAdapter):
    language = Language.GO.value
    extensions = (".go",)
    grammar_module = "tree_sitter_go"
    call_types = frozenset({"call_expression"})

    def handle(self, node: Node, ctx: Ctx) -> bool:
        t = node.type
        if t == "package_clause":
            for c in node.named_children:
                if c.type == "package_identifier":
                    ctx.result.package = ctx.text(c)
            return True
        if t == "import_declaration":
            specs: list[Node] = []
            for c in node.named_children:
                if c.type == "import_spec":
                    specs.append(c)
                elif c.type == "import_spec_list":
                    specs.extend(x for x in c.named_children if x.type == "import_spec")
            for spec in specs:
                path = spec.child_by_field_name("path")
                if path is None:
                    continue
                name = spec.child_by_field_name("name")
                module = strip_quotes(ctx.text(path))
                ctx.add_import(
                    module,
                    spec,
                    "import",
                    alias=ctx.text(name) if name is not None else None,
                    is_relative=module.startswith("./") or module.startswith("../"),
                )
            return True
        if t == "function_declaration":
            name = ctx.text(node.child_by_field_name("name"))
            body = node.child_by_field_name("body")
            sym = ctx.add_symbol(name, SymbolKind.FUNCTION, node, visibility=_vis(name), body=body)
            if name == "main" and ctx.scope is None:
                ctx.result.has_main = True
            with ctx.push(sym.qualified_name, SymbolKind.FUNCTION):
                self.visit_body(body, ctx)
            return True
        if t == "method_declaration":
            name = ctx.text(node.child_by_field_name("name"))
            body = node.child_by_field_name("body")
            recv_type = None
            receiver = node.child_by_field_name("receiver")
            if receiver is not None:
                for p in receiver.named_children:
                    if p.type == "parameter_declaration":
                        typ = p.child_by_field_name("type")
                        if typ is not None:
                            recv_type = _base_type(ctx.text(typ))
                        break
            sym = ctx.add_symbol(
                name, SymbolKind.METHOD, node, parent=recv_type, use_scope=recv_type is None, visibility=_vis(name), body=body
            )
            with ctx.push(sym.qualified_name, SymbolKind.METHOD):
                self.visit_body(body, ctx)
            return True
        if t in ("type_spec", "type_alias"):
            name_node = node.child_by_field_name("name")
            typ = node.child_by_field_name("type")
            if name_node is None:
                return True
            name = ctx.text(name_node)
            sig_node = node.parent if node.parent is not None and node.parent.type == "type_declaration" and len(node.parent.named_children) == 1 else node
            bases: list[str] = []
            if t == "type_alias" or typ is None:
                kind = SymbolKind.TYPE
            elif typ.type == "struct_type":
                kind = SymbolKind.STRUCT
                for fl in typ.named_children:
                    if fl.type != "field_declaration_list":
                        continue
                    for fd in fl.named_children:
                        if fd.type == "field_declaration" and fd.child_by_field_name("name") is None:
                            ft = fd.child_by_field_name("type")
                            if ft is not None:
                                bases.append(_base_type(ctx.text(ft)))
            elif typ.type == "interface_type":
                kind = SymbolKind.INTERFACE
                for el in typ.named_children:
                    if el.type in ("type_elem", "constraint_elem", "interface_type_name", "type_identifier", "qualified_type"):
                        txt = ctx.text(el).strip()
                        if txt and "|" not in txt and "~" not in txt:
                            bases.append(_base_type(txt))
            else:
                kind = SymbolKind.TYPE
            ctx.add_symbol(name, kind, sig_node, bases=bases, visibility=_vis(name), body=typ if kind != SymbolKind.TYPE else None)
            return True
        return False

    def call_target(self, node: Node, ctx: Ctx) -> tuple[str, str | None] | None:
        return split_callee(ctx, node.child_by_field_name("function"), {"selector_expression": ("operand", "field")})
