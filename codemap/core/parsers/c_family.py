"""C and C++ adapters (tree-sitter-c, tree-sitter-cpp)."""

from __future__ import annotations

from tree_sitter import Node

from codemap.core.models.types import Language, SymbolKind
from codemap.core.parsers._base import Ctx, TreeSitterAdapter, strip_quotes
from codemap.core.parsers.javascript import strip_generics

_HEADER_EXTS = (".h", ".hpp", ".hh", ".hxx")
_DECLARATOR_WRAPPERS = frozenset(
    {"pointer_declarator", "reference_declarator", "parenthesized_declarator", "attributed_declarator", "init_declarator"}
)
_NAME_TYPES = frozenset(
    {"identifier", "field_identifier", "qualified_identifier", "destructor_name", "operator_name", "template_function", "type_identifier"}
)


def find_function_declarator(node: Node) -> Node | None:
    d = node.child_by_field_name("declarator")
    for _ in range(16):
        if d is None:
            return None
        if d.type == "function_declarator":
            return d
        if d.type in _DECLARATOR_WRAPPERS:
            nxt = d.child_by_field_name("declarator")
            if nxt is None:
                named = [c for c in d.named_children if c.type not in ("type_qualifier", "attribute_declaration")]
                nxt = named[-1] if named else None
            d = nxt
            continue
        return None
    return None


class CAdapter(TreeSitterAdapter):
    language = Language.C.value
    extensions = (".c", ".h")
    grammar_module = "tree_sitter_c"
    call_types = frozenset({"call_expression"})

    def handle(self, node: Node, ctx: Ctx) -> bool:
        t = node.type
        if t == "preproc_include":
            path = node.child_by_field_name("path")
            if path is not None:
                raw = ctx.text(path).strip()
                if path.type == "system_lib_string" or raw.startswith("<"):
                    ctx.add_import(raw.strip("<>").strip(), node, "include", is_system=True)
                else:
                    mod = strip_quotes(raw)
                    ctx.add_import(mod, node, "include", is_relative=mod.startswith("./") or mod.startswith("../"))
            return True
        if t == "function_definition":
            return self._function(node, ctx, node.child_by_field_name("body"))
        if t in ("declaration", "field_declaration"):
            fd = find_function_declarator(node)
            if fd is not None and (ctx.in_type() or (ctx.scope_kind in (None, SymbolKind.NAMESPACE) and ctx.rel_path.lower().endswith(_HEADER_EXTS))):
                self._function(node, ctx, None)
                return True
            return False
        if t in ("struct_specifier", "union_specifier", "class_specifier", "enum_specifier"):
            body = node.child_by_field_name("body")
            name_node = node.child_by_field_name("name")
            if body is None or name_node is None:
                return False
            kind = {
                "struct_specifier": SymbolKind.STRUCT,
                "union_specifier": SymbolKind.STRUCT,
                "class_specifier": SymbolKind.CLASS,
                "enum_specifier": SymbolKind.ENUM,
            }[t]
            self._type(node, ctx, strip_generics(ctx.text(name_node)), kind, body)
            return True
        if t == "type_definition":
            typ = node.child_by_field_name("type")
            decl = node.child_by_field_name("declarator")
            if (
                typ is not None
                and decl is not None
                and decl.type == "type_identifier"
                and typ.type in ("struct_specifier", "union_specifier", "enum_specifier", "class_specifier")
                and typ.child_by_field_name("name") is None
                and typ.child_by_field_name("body") is not None
            ):
                kind = SymbolKind.ENUM if typ.type == "enum_specifier" else SymbolKind.STRUCT
                self._type(node, ctx, ctx.text(decl), kind, typ.child_by_field_name("body"), sig_node=typ)
                return True
            return False
        if t == "namespace_definition":
            name_node = node.child_by_field_name("name")
            body = node.child_by_field_name("body")
            if name_node is None:
                self.visit_body(body, ctx)
                return True
            name = ctx.text(name_node).replace("::", ".")
            sym = ctx.add_symbol(name, SymbolKind.NAMESPACE, node, body=body)
            with ctx.push(sym.qualified_name, SymbolKind.NAMESPACE):
                self.visit_body(body, ctx)
            return True
        return False

    # ------------------------------------------------------------------ helpers
    def _type(self, node: Node, ctx: Ctx, name: str, kind: SymbolKind, body: Node, sig_node: Node | None = None) -> None:
        bases: list[str] = []
        spec = sig_node or node
        for c in spec.named_children:
            if c.type == "base_class_clause":
                for b in c.named_children:
                    if b.type not in ("access_specifier", "virtual", "comment"):
                        bases.append(strip_generics(ctx.text(b)))
        vis = getattr(ctx, "member_vis", None) if ctx.in_type() else None
        sym = ctx.add_symbol(name, kind, node, bases=bases, visibility=vis, body=body)
        if kind == SymbolKind.ENUM:
            return
        default_vis = "private" if node.type == "class_specifier" else "public"
        with ctx.push(sym.qualified_name, kind):
            ctx.depth += 1
            try:
                current = default_vis if self.language == "cpp" else None
                for child in body.named_children:
                    if child.type == "access_specifier":
                        word = ctx.text(child).strip().rstrip(":").strip()
                        if word in ("public", "private", "protected"):
                            current = word
                        continue
                    ctx.member_vis = current
                    self.visit(child, ctx)
            finally:
                ctx.depth -= 1
                ctx.member_vis = None

    def _function(self, node: Node, ctx: Ctx, body: Node | None) -> bool:
        fd = find_function_declarator(node)
        if fd is None:
            return False
        name_node = fd.child_by_field_name("declarator")
        if name_node is None or name_node.type not in _NAME_TYPES:
            return False
        raw = ctx.text(name_node)
        parts = [p for p in strip_generics(raw).replace(" ", "").split("::") if p] if "::" in raw else [raw.strip()]
        if not parts:
            return False
        name = parts[-1]
        prefix = ".".join(parts[:-1])
        if prefix:
            parent = f"{ctx.scope}.{prefix}" if ctx.scope else prefix
            kind = SymbolKind.METHOD
        else:
            parent = ctx.scope
            kind = SymbolKind.METHOD if ctx.in_type() else SymbolKind.FUNCTION
        if ctx.in_type():
            vis = getattr(ctx, "member_vis", None)
        else:
            vis = "private" if any(
                c.type == "storage_class_specifier" and ctx.text(c) == "static" for c in node.children
            ) else None
        sym = ctx.add_symbol(name, kind, node, parent=parent, use_scope=False, visibility=vis, body=body)
        if body is not None and name == "main" and kind == SymbolKind.FUNCTION and ctx.scope is None:
            ctx.result.has_main = True
        if body is not None:
            with ctx.push(sym.qualified_name, kind):
                self.visit_body(body, ctx)
        return True

    def call_target(self, node: Node, ctx: Ctx) -> tuple[str, str | None] | None:
        fn = node.child_by_field_name("function")
        if fn is None:
            return None
        if fn.type in ("identifier", "field_identifier"):
            return ctx.text(fn), None
        if fn.type == "field_expression":
            field = fn.child_by_field_name("field")
            arg = fn.child_by_field_name("argument")
            return (ctx.text(field), ctx.text(arg) if arg is not None else None) if field is not None else None
        if fn.type == "qualified_identifier":
            raw = strip_generics(ctx.text(fn))
            scope, _, name = raw.rpartition("::")
            return name, scope or None
        if fn.type == "template_function":
            n = fn.child_by_field_name("name")
            return (strip_generics(ctx.text(n)).rpartition("::")[2], None) if n is not None else None
        return None


class CppAdapter(CAdapter):
    language = Language.CPP.value
    extensions = (".cpp", ".cc", ".cxx", ".hpp", ".hh", ".hxx")
    grammar_module = "tree_sitter_cpp"
