"""JavaScript and TypeScript adapters (tree-sitter-javascript, tree-sitter-typescript)."""

from __future__ import annotations

from tree_sitter import Language as TSLanguage
from tree_sitter import Node

from codemap.core.models.types import Language, SymbolKind
from codemap.core.parsers._base import Ctx, TreeSitterAdapter, load_language, split_callee, strip_quotes

_FUNC_VALUES = frozenset({"arrow_function", "function_expression", "function", "generator_function"})
_CLASS_NODES = frozenset({"class_declaration", "abstract_class_declaration", "class"})
_FUNC_DECLS = frozenset({"function_declaration", "generator_function_declaration", "function_signature"})


def strip_generics(text: str) -> str:
    i = text.find("<")
    return (text[:i] if i > 0 else text).strip()


def is_relative_spec(module: str) -> bool:
    return module in (".", "..") or module.startswith("./") or module.startswith("../")


def _string_value(ctx: Ctx, node: Node | None) -> str | None:
    if node is None:
        return None
    if node.type == "string":
        return strip_quotes(ctx.text(node))
    if node.type == "template_string" and not any(c.type == "template_substitution" for c in node.named_children):
        return strip_quotes(ctx.text(node))
    return None


class JavaScriptAdapter(TreeSitterAdapter):
    language = Language.JAVASCRIPT.value
    extensions = (".js", ".mjs", ".cjs", ".jsx")
    grammar_module = "tree_sitter_javascript"
    call_types = frozenset({"call_expression", "new_expression"})

    # ------------------------------------------------------------------ handlers
    def handle(self, node: Node, ctx: Ctx) -> bool:
        t = node.type
        if t == "import_statement":
            self._import(node, ctx)
            return True
        if t == "export_statement":
            src = node.child_by_field_name("source")
            if src is not None:
                names: list[str] = []
                for c in node.named_children:
                    if c.type == "export_clause":
                        for spec in c.named_children:
                            if spec.type == "export_specifier":
                                names.append(ctx.text(spec.child_by_field_name("name")))
                    elif c.type == "namespace_export":
                        names.append("*")
                if not names:
                    names = ["*"]
                module = _string_value(ctx, src) or ""
                ctx.add_import(module, node, "from", names=names, is_relative=is_relative_spec(module))
                return True
            return False
        if t == "call_expression":
            fn = node.child_by_field_name("function")
            args = node.child_by_field_name("arguments")
            if fn is not None and args is not None and (fn.type == "import" or (fn.type == "identifier" and ctx.text(fn) == "require")):
                first = args.named_children[0] if args.named_children else None
                module = _string_value(ctx, first)
                if module:
                    kind = "dynamic" if fn.type == "import" else "require"
                    ctx.add_import(module, node, kind, is_relative=is_relative_spec(module))
                    return True
            return False
        if t in _CLASS_NODES:
            name_node = node.child_by_field_name("name")
            if name_node is None:
                return False
            name = ctx.text(name_node)
            body = node.child_by_field_name("body")
            sym = ctx.add_symbol(name, SymbolKind.CLASS, node, bases=self._heritage(node, ctx), body=body)
            with ctx.push(sym.qualified_name, SymbolKind.CLASS):
                self.visit_body(body, ctx)
            return True
        if t in _FUNC_DECLS:
            name_node = node.child_by_field_name("name")
            if name_node is None:
                return False
            body = node.child_by_field_name("body")
            sym = ctx.add_symbol(ctx.text(name_node), SymbolKind.FUNCTION, node, body=body)
            with ctx.push(sym.qualified_name, SymbolKind.FUNCTION):
                self.visit_body(body, ctx)
            return True
        if t in ("method_definition", "method_signature", "abstract_method_signature"):
            name_node = node.child_by_field_name("name")
            if name_node is None:
                return False
            name = ctx.text(name_node)
            body = node.child_by_field_name("body")
            sym = ctx.add_symbol(name, SymbolKind.METHOD, node, visibility=self._visibility(node, name, ctx), body=body)
            with ctx.push(sym.qualified_name, SymbolKind.METHOD):
                self.visit_body(body, ctx)
            return True
        if t in ("public_field_definition", "field_definition"):
            value = node.child_by_field_name("value")
            name_node = node.child_by_field_name("name") or node.child_by_field_name("property")
            if value is not None and value.type in _FUNC_VALUES and name_node is not None:
                name = ctx.text(name_node)
                fbody = value.child_by_field_name("body")
                sym = ctx.add_symbol(name, SymbolKind.METHOD, node, visibility=self._visibility(node, name, ctx), body=fbody)
                with ctx.push(sym.qualified_name, SymbolKind.METHOD):
                    self.visit_body(fbody, ctx)
                return True
            return False
        if t == "variable_declarator":
            name_node = node.child_by_field_name("name")
            value = node.child_by_field_name("value")
            if name_node is not None and name_node.type == "identifier" and value is not None and value.type in _FUNC_VALUES:
                fbody = value.child_by_field_name("body")
                decl = node.parent if node.parent is not None and node.parent.type in ("lexical_declaration", "variable_declaration") else node
                sig_node = decl if len(decl.named_children) == 1 else node
                sym = ctx.add_symbol(ctx.text(name_node), SymbolKind.FUNCTION, sig_node, body=fbody)
                with ctx.push(sym.qualified_name, SymbolKind.FUNCTION):
                    self.visit_body(fbody, ctx)
                return True
            return False
        return self.handle_ts(node, ctx)

    def handle_ts(self, node: Node, ctx: Ctx) -> bool:
        return False

    def _import(self, node: Node, ctx: Ctx) -> None:
        module = _string_value(ctx, node.child_by_field_name("source")) or ""
        names: list[str] = []
        alias = None
        for c in node.named_children:
            if c.type == "import_require_clause":  # TS: import x = require("y")
                module = module or _string_value(ctx, c.child_by_field_name("source")) or ""
                ids = [x for x in c.named_children if x.type == "identifier"]
                alias = ctx.text(ids[0]) if ids else None
                kind = "require"
                ctx.add_import(module, node, kind, alias=alias, is_relative=is_relative_spec(module))
                return
            if c.type != "import_clause":
                continue
            for part in c.named_children:
                if part.type == "identifier":
                    names.append(ctx.text(part))
                elif part.type == "named_imports":
                    for spec in part.named_children:
                        if spec.type == "import_specifier":
                            names.append(ctx.text(spec.child_by_field_name("name")))
                elif part.type == "namespace_import":
                    names.append("*")
                    ids = [x for x in part.named_children if x.type == "identifier"]
                    if ids:
                        alias = ctx.text(ids[0])
        ctx.add_import(module, node, "import", names=names, alias=alias, is_relative=is_relative_spec(module))

    def _heritage(self, node: Node, ctx: Ctx) -> list[str]:
        bases: list[str] = []
        for c in node.named_children:
            if c.type != "class_heritage":
                continue
            for part in c.named_children:
                if part.type == "extends_clause":
                    for v in part.children_by_field_name("value"):
                        bases.append(strip_generics(ctx.text(v)))
                    if not part.children_by_field_name("value"):
                        bases.extend(strip_generics(ctx.text(x)) for x in part.named_children if x.type != "type_arguments")
                elif part.type == "implements_clause":
                    bases.extend(strip_generics(ctx.text(x)) for x in part.named_children)
                elif part.type != "comment":
                    bases.append(strip_generics(ctx.text(part)))  # plain JS: class A extends B
        return bases

    @staticmethod
    def _visibility(node: Node, name: str, ctx: Ctx) -> str | None:
        for c in node.named_children:
            if c.type == "accessibility_modifier":
                return ctx.text(c).strip()
        if name.startswith("#"):
            return "private"
        return None

    def call_target(self, node: Node, ctx: Ctx) -> tuple[str, str | None] | None:
        if node.type == "new_expression":
            ctor = node.child_by_field_name("constructor")
            return split_callee(ctx, ctor, {"member_expression": ("object", "property")})
        fn = node.child_by_field_name("function")
        return split_callee(ctx, fn, {"member_expression": ("object", "property")})


class TypeScriptAdapter(JavaScriptAdapter):
    language = Language.TYPESCRIPT.value
    extensions = (".ts", ".mts", ".cts", ".tsx")
    grammar_module = "tree_sitter_typescript"
    grammar_func = "language_typescript"

    def _language_for(self, rel_path: str) -> TSLanguage:
        if rel_path.lower().endswith(".tsx"):
            return load_language(self.grammar_module, "language_tsx")
        return load_language(self.grammar_module, "language_typescript")

    def handle_ts(self, node: Node, ctx: Ctx) -> bool:
        t = node.type
        if t == "interface_declaration":
            name = ctx.text(node.child_by_field_name("name"))
            body = node.child_by_field_name("body")
            bases: list[str] = []
            for c in node.named_children:
                if c.type == "extends_type_clause":
                    bases.extend(strip_generics(ctx.text(x)) for x in c.named_children)
            sym = ctx.add_symbol(name, SymbolKind.INTERFACE, node, bases=bases, body=body)
            with ctx.push(sym.qualified_name, SymbolKind.INTERFACE):
                self.visit_body(body, ctx)
            return True
        if t == "type_alias_declaration":
            name = ctx.text(node.child_by_field_name("name"))
            ctx.add_symbol(name, SymbolKind.TYPE, node, body=node.child_by_field_name("value"))
            return True
        if t == "enum_declaration":
            name = ctx.text(node.child_by_field_name("name"))
            ctx.add_symbol(name, SymbolKind.ENUM, node, body=node.child_by_field_name("body"))
            return True
        if t in ("internal_module", "module"):
            name_node = node.child_by_field_name("name")
            if name_node is None:
                return False
            body = node.child_by_field_name("body")
            name = strip_quotes(ctx.text(name_node))
            sym = ctx.add_symbol(name, SymbolKind.NAMESPACE, node, body=body)
            with ctx.push(sym.qualified_name, SymbolKind.NAMESPACE):
                self.visit_body(body, ctx)
            return True
        return False
