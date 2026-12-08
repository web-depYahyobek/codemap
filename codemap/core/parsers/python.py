"""Python adapter (tree-sitter-python)."""

from __future__ import annotations

from tree_sitter import Node

from codemap.core.models.types import Language, SymbolKind
from codemap.core.parsers._base import Ctx, TreeSitterAdapter, split_callee


def _visibility(name: str) -> str:
    if name.startswith("_") and not (name.startswith("__") and name.endswith("__")):
        return "private"
    return "public"


class PythonAdapter(TreeSitterAdapter):
    language = Language.PYTHON.value
    extensions = (".py", ".pyi")
    grammar_module = "tree_sitter_python"
    call_types = frozenset({"call"})

    def handle(self, node: Node, ctx: Ctx) -> bool:
        t = node.type
        if t == "class_definition":
            name = ctx.text(node.child_by_field_name("name"))
            body = node.child_by_field_name("body")
            bases: list[str] = []
            sup = node.child_by_field_name("superclasses")
            if sup is not None:
                for arg in sup.named_children:
                    if arg.type in ("keyword_argument", "comment", "dictionary_splat", "list_splat"):
                        continue
                    bases.append(ctx.text(arg))
            sym = ctx.add_symbol(name, SymbolKind.CLASS, node, bases=bases, visibility=_visibility(name), body=body)
            with ctx.push(sym.qualified_name, SymbolKind.CLASS):
                self.visit_body(body, ctx)
            return True
        if t == "function_definition":
            name = ctx.text(node.child_by_field_name("name"))
            body = node.child_by_field_name("body")
            kind = SymbolKind.METHOD if ctx.scope_kind == SymbolKind.CLASS else SymbolKind.FUNCTION
            sym = ctx.add_symbol(name, kind, node, visibility=_visibility(name), body=body)
            # parameters may contain default-value calls; they belong to the enclosing scope
            self.visit_children(node.child_by_field_name("parameters"), ctx)
            with ctx.push(sym.qualified_name, kind):
                self.visit_body(body, ctx)
            return True
        if t == "import_statement":
            for child in node.children_by_field_name("name"):
                if child.type == "aliased_import":
                    mod = ctx.text(child.child_by_field_name("name"))
                    alias = ctx.text(child.child_by_field_name("alias")) or None
                else:
                    mod, alias = ctx.text(child), None
                ctx.add_import(mod, node, "import", alias=alias)
            return True
        if t == "import_from_statement":
            mod_node = node.child_by_field_name("module_name")
            level = 0
            module = ""
            if mod_node is not None:
                if mod_node.type == "relative_import":
                    for c in mod_node.named_children:
                        if c.type == "import_prefix":
                            level = ctx.text(c).count(".")
                    module = ctx.text(mod_node).replace(" ", "")
                else:
                    module = ctx.text(mod_node)
            names: list[str] = []
            alias = None
            for child in node.children_by_field_name("name"):
                if child.type == "aliased_import":
                    names.append(ctx.text(child.child_by_field_name("name")))
                else:
                    names.append(ctx.text(child))
            for child in node.named_children:
                if child.type == "wildcard_import":
                    names.append("*")
            ctx.add_import(module, node, "from", names=names, alias=alias, is_relative=level > 0, level=level)
            return True
        if t == "if_statement" and ctx.scope is None:
            cond = node.child_by_field_name("condition")
            if cond is not None:
                text = ctx.text(cond)
                if "__name__" in text and "__main__" in text:
                    ctx.result.has_main = True
        return False

    def call_target(self, node: Node, ctx: Ctx) -> tuple[str, str | None] | None:
        return split_callee(ctx, node.child_by_field_name("function"), {"attribute": ("object", "attribute")})
