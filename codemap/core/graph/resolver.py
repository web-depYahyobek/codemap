"""Import resolution per language. Pure functions over an in-memory index of stored facts.

Each resolver returns a list of ``(target_node_id, confidence)``. The list is never empty:
unresolvable imports point at a ``mod:<language>:<name>`` node with confidence ``parsed``
(the import itself is a fact; the target is outside the project).

Confidence rules (docs/graph-schema.md): ``parsed`` = deterministic unique match,
``heuristic`` = guessed / ambiguous / name- or folder-based mapping.
"""

from __future__ import annotations

import posixpath
import re
from collections import defaultdict
from dataclasses import dataclass, field

from codemap.core.models.ids import file_id, module_id
from codemap.core.models.types import Confidence

PARSED = Confidence.PARSED.value
HEURISTIC = Confidence.HEURISTIC.value

Target = tuple[str, str]  # (node_id, confidence)

JS_EXTS = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".mts", ".cts", ".d.ts", ".json", ".vue", ".svelte")
JS_LANGS = {"javascript", "typescript"}
PY_EXTS = (".py", ".pyi")
CLASSLIKE = {"class", "interface", "struct", "enum", "trait", "type", "namespace"}


@dataclass
class FileFact:
    path: str
    language: str | None
    status: str
    package: str | None = None
    top_symbols: list[str] = field(default_factory=list)  # names of top-level symbols


def norm(path: str) -> str | None:
    """Normalize a posix relative path. Returns None if it escapes the project root."""
    p = posixpath.normpath(path.replace("\\", "/"))
    if p.startswith("/"):
        p = p.lstrip("/")
    if p == "..":
        return None
    if p.startswith("../"):
        return None
    return "." if p in ("", ".") else p


def _dirname(path: str) -> str:
    d = posixpath.dirname(path)
    return d or "."


def _join(base: str, rel: str) -> str | None:
    if base in (".", ""):
        return norm(rel)
    return norm(f"{base}/{rel}")


def _common_prefix_len(a: str, b: str) -> int:
    pa, pb = a.split("/"), b.split("/")
    n = 0
    for x, y in zip(pa, pb):
        if x != y:
            break
        n += 1
    return n


class ProjectIndex:
    """Lookup structures used by the resolvers. Built once per graph rebuild."""

    def __init__(self, files: list[FileFact], go_modules: dict[str, str] | None = None,
                 package_json_entries: dict[str, str] | None = None) -> None:
        self.files = {f.path: f for f in files}
        self.paths = set(self.files)
        self.by_basename: dict[str, list[str]] = defaultdict(list)
        self.dir_files: dict[str, list[str]] = defaultdict(list)
        self.dirs: set[str] = {"."}
        self.py_modules: dict[str, list[str]] = defaultdict(list)  # dotted suffix -> paths
        self.jvm_fq: dict[str, set[str]] = defaultdict(set)
        self.jvm_pkg: dict[str, list[str]] = defaultdict(list)
        self.php_fq: dict[str, set[str]] = defaultdict(set)
        self.cs_ns: dict[str, list[str]] = defaultdict(list)
        self.go_modules = dict(go_modules or {})  # dir of go.mod -> module path
        self.rust_roots: set[str] = set()  # dirs holding lib.rs / main.rs
        for f in sorted(files, key=lambda x: x.path):
            p = f.path
            base = posixpath.basename(p)
            d = _dirname(p)
            self.by_basename[base].append(p)
            self.dir_files[d].append(p)
            parts = d.split("/") if d != "." else []
            for i in range(len(parts) + 1):
                self.dirs.add("/".join(parts[:i]) or ".")
            lang = f.language
            if lang == "python" or p.endswith(PY_EXTS):
                stem = p.rsplit(".", 1)[0]
                segs = stem.split("/")
                if segs[-1] == "__init__":
                    segs = segs[:-1]
                for i in range(len(segs)):
                    dotted = ".".join(segs[i:])
                    if dotted:
                        self.py_modules[dotted].append(p)
            elif lang in ("java", "kotlin"):
                pkg = f.package or ""
                self.jvm_pkg[pkg].append(p)
                names = set(f.top_symbols)
                names.add(posixpath.basename(p).rsplit(".", 1)[0])
                for n in names:
                    self.jvm_fq[f"{pkg}.{n}" if pkg else n].add(p)
            elif lang == "php":
                pkg = (f.package or "").strip("\\")
                for n in f.top_symbols:
                    self.php_fq[f"{pkg}\\{n}" if pkg else n].add(p)
            elif lang == "csharp":
                if f.package:
                    self.cs_ns[f.package].append(p)
            elif lang == "rust" and base in ("lib.rs", "main.rs"):
                self.rust_roots.add(d)

    # ------------------------------------------------------------------ generic helpers

    def exists(self, path: str | None) -> bool:
        return path is not None and path in self.paths

    def suffix_match(self, rel: str) -> list[str]:
        rel = rel.strip("/")
        base = posixpath.basename(rel)
        return [p for p in self.by_basename.get(base, []) if p == rel or p.endswith("/" + rel)]

    @staticmethod
    def closest(importer: str, candidates: list[str]) -> str:
        return sorted(candidates, key=lambda c: (-_common_prefix_len(importer, c), c))[0]

    def pick(self, importer: str, candidates: list[str]) -> list[Target]:
        cands = [c for c in dict.fromkeys(candidates)]
        if not cands:
            return []
        if len(cands) == 1:
            return [(file_id(cands[0]), HEURISTIC)]
        return [(file_id(self.closest(importer, cands)), HEURISTIC)]


# ====================================================================== per-language resolvers


def _module(lang: str, name: str) -> list[Target]:
    name = name.strip() or "?"
    return [(module_id(lang, name), PARSED)]


# ----------------------------------------------------------------------------------- python


def _py_find(idx: ProjectIndex, base: str, parts: list[str]) -> str | None:
    rel = "/".join(parts)
    stem = _join(base, rel) if rel else (base if base != "" else ".")
    if stem is None:
        return None
    for ext in PY_EXTS:
        cand = f"{stem}{ext}" if stem != "." else None
        if cand and idx.exists(cand):
            return cand
    for ext in PY_EXTS:
        cand = f"{stem}/__init__{ext}" if stem != "." else f"__init__{ext}"
        if idx.exists(cand):
            return cand
    return None


def resolve_python(idx: ProjectIndex, importer: str, module: str, names: list[str], level: int,
                   is_relative: bool) -> list[Target]:
    raw = module or ""
    dots = len(raw) - len(raw.lstrip("."))
    level = max(level or 0, dots)
    name = raw.lstrip(".")
    parts = [p for p in name.split(".") if p] if name else []
    names = [n for n in names if n and n != "*"]
    if level > 0:
        base = _dirname(importer)
        for _ in range(level - 1):
            if base == ".":
                return _module("python", raw or ".")
            base = _dirname(base)
        targets: list[Target] = []
        for n in names:
            sub = _py_find(idx, base, parts + [n])
            if sub:
                targets.append((file_id(sub), PARSED))
        mod = _py_find(idx, base, parts) if parts else _py_find(idx, base, [])
        if mod and (len(targets) < len(names) or not names):
            targets.insert(0, (file_id(mod), PARSED))
        if targets:
            return _dedupe(targets)
        return _module("python", raw or ".")
    if not parts:
        return _module("python", raw or "?")
    # absolute import: script dir (sys.path[0]), project root, common source roots
    bases = [_dirname(importer), ".", "src", "lib", "app"]
    for base in dict.fromkeys(bases):
        if base != "." and base not in idx.dirs:
            continue
        mod = _py_find(idx, base, parts)
        if mod:
            targets = [(file_id(mod), PARSED)]
            for n in names:
                sub = _py_find(idx, base, parts + [n])
                if sub:
                    targets.append((file_id(sub), PARSED))
            return _dedupe(targets)
    dotted = ".".join(parts)
    cands = idx.py_modules.get(dotted, [])
    if cands:
        best = cands[0] if len(cands) == 1 else idx.closest(importer, cands)
        return [(file_id(best), HEURISTIC)]
    return _module("python", parts[0])


# ------------------------------------------------------------------------------- js / ts


def _js_try(idx: ProjectIndex, base: str | None) -> str | None:
    if base is None:
        return None
    if base != "." and idx.exists(base):
        return base
    stem, ext = posixpath.splitext(base)
    if ext in (".js", ".jsx", ".mjs", ".cjs"):
        for alt in (".ts", ".tsx", ".mts", ".cts"):
            if idx.exists(stem + alt):
                return stem + alt
    if base != ".":
        for e in JS_EXTS:
            if idx.exists(base + e):
                return base + e
    prefix = "" if base == "." else base + "/"
    for e in JS_EXTS:
        if idx.exists(f"{prefix}index{e}"):
            return f"{prefix}index{e}"
    return None


def js_package_name(spec: str) -> str:
    parts = spec.split("/")
    if spec.startswith("@") and len(parts) >= 2:
        return "/".join(parts[:2])
    return parts[0] or spec


def resolve_js(idx: ProjectIndex, lang: str, importer: str, module: str) -> list[Target]:
    spec = module.strip().split("?", 1)[0]
    if spec.startswith(("./", "../")) or spec in (".", ".."):
        found = _js_try(idx, _join(_dirname(importer), spec))
        if found:
            return [(file_id(found), PARSED)]
        return _module(lang, spec)
    if spec.startswith("/"):
        found = _js_try(idx, norm(spec))
        if found:
            return [(file_id(found), HEURISTIC)]
        return _module(lang, spec)
    if spec.startswith(("@/", "~/")):
        for root in ("src", "."):
            found = _js_try(idx, _join(root, spec[2:]))
            if found:
                return [(file_id(found), HEURISTIC)]
        return _module(lang, spec)
    return _module(lang, js_package_name(spec))


# ------------------------------------------------------------------------------ java / kotlin


def _jvm_external_name(module: str) -> str:
    segs = [s for s in module.split(".") if s and s != "*"]
    out = []
    for s in segs:
        if s[:1].isupper():
            break
        out.append(s)
    if not out:
        return module
    if len(out) == len(segs) and len(out) > 1 and not module.endswith("*"):
        out = out[:-1]  # last segment is a lower-case member (function import)
    return ".".join(out)


def resolve_jvm(idx: ProjectIndex, lang: str, importer: str, module: str) -> list[Target]:
    mod = module.strip()
    if mod.startswith("static "):
        mod = mod[len("static "):].strip()
    if mod.endswith(".*"):
        pkg = mod[:-2]
        files = [p for p in idx.jvm_pkg.get(pkg, []) if p != importer]
        if files:
            return [(file_id(p), HEURISTIC) for p in files]
        # wildcard over a class's members: "a.b.C.*"
        cands = sorted(idx.jvm_fq.get(pkg, set()))
        if cands:
            return [(file_id(cands[0]), PARSED if len(cands) == 1 else HEURISTIC)]
        return _module(lang, _jvm_external_name(mod))
    segs = mod.split(".")
    for k in range(len(segs), 0, -1):
        fq = ".".join(segs[:k])
        cands = sorted(idx.jvm_fq.get(fq, set()))
        if cands and k >= 2:
            if len(cands) == 1:
                return [(file_id(cands[0]), PARSED)]
            return [(file_id(idx.closest(importer, cands)), HEURISTIC)]
        if len(segs) - k >= 2:
            break
    return _module(lang, _jvm_external_name(mod))


# ------------------------------------------------------------------------------------ c / c++


def resolve_c(idx: ProjectIndex, lang: str, importer: str, module: str, is_system: bool) -> list[Target]:
    inc = module.strip().strip('"<>').replace("\\", "/")
    if is_system:
        return _module(lang, inc)
    rel = _join(_dirname(importer), inc)
    if idx.exists(rel):
        return [(file_id(rel), PARSED)]  # type: ignore[arg-type]
    cands = idx.suffix_match(inc)
    if not cands:
        cands = idx.by_basename.get(posixpath.basename(inc), [])
    picked = idx.pick(importer, cands)
    return picked or _module(lang, inc)


# ------------------------------------------------------------------------------------- c#


def resolve_csharp(idx: ProjectIndex, importer: str, module: str) -> list[Target]:
    mod = module.strip().rstrip(";")
    if mod.startswith("static "):
        mod = mod[len("static "):].strip()
    if "=" in mod:
        mod = mod.split("=", 1)[1].strip()
    files = [p for p in idx.cs_ns.get(mod, []) if p != importer]
    if files:
        return [(file_id(p), HEURISTIC) for p in files]
    if "." in mod:  # using static Namespace.Class
        ns, cls = mod.rsplit(".", 1)
        cands = [p for p in idx.cs_ns.get(ns, []) if p != importer
                 and cls in idx.files[p].top_symbols]
        if cands:
            return [(file_id(p), HEURISTIC) for p in cands]
    if mod in idx.cs_ns:  # only the importer itself declares it
        return []
    return _module("csharp", mod)


# ------------------------------------------------------------------------------------- go


def _go_dir_files(idx: ProjectIndex, d: str, importer: str) -> list[str]:
    return [p for p in idx.dir_files.get(d, [])
            if p.endswith(".go") and not p.endswith("_test.go") and p != importer]


def resolve_go(idx: ProjectIndex, importer: str, module: str) -> list[Target]:
    path = module.strip().strip('"')
    for mod_dir, mod_path in sorted(idx.go_modules.items(), key=lambda kv: -len(kv[1])):
        if path == mod_path or path.startswith(mod_path + "/"):
            rest = path[len(mod_path):].lstrip("/")
            d = _join(mod_dir, rest) if rest else mod_dir
            if d is None:
                continue
            files = _go_dir_files(idx, d, importer)
            if files:
                return [(file_id(p), PARSED) for p in files]
    segs = path.split("/")
    if "." in segs[0] or len(segs) > 1:  # not stdlib: try folder suffix match
        for k in range(1, len(segs)):
            suffix = "/".join(segs[k:])
            dirs = [d for d in idx.dirs if d == suffix or d.endswith("/" + suffix)]
            if len(dirs) == 1:
                files = _go_dir_files(idx, dirs[0], importer)
                if files:
                    return [(file_id(p), HEURISTIC) for p in files]
            if dirs:
                break
    return _module("go", path)


# ------------------------------------------------------------------------------------ rust


def _rust_self_dir(importer: str) -> str:
    base = posixpath.basename(importer)
    d = _dirname(importer)
    if base in ("mod.rs", "lib.rs", "main.rs"):
        return d
    return importer[: -len(".rs")] if importer.endswith(".rs") else d


def _rust_crate_root(idx: ProjectIndex, importer: str) -> str | None:
    d = _dirname(importer)
    while True:
        if d in idx.rust_roots:
            return d
        if d == ".":
            return None
        d = _dirname(d)


def _rust_mod_file(idx: ProjectIndex, base: str, segs: list[str]) -> str | None:
    if not segs:
        return None
    stem = _join(base, "/".join(segs))
    if stem is None:
        return None
    for cand in (stem + ".rs", stem + "/mod.rs"):
        if idx.exists(cand):
            return cand
    return None


def resolve_rust(idx: ProjectIndex, importer: str, module: str, kind: str) -> list[Target]:
    mod = module.strip().rstrip(";")
    if kind in ("mod", "module", "include"):
        found = _rust_mod_file(idx, _rust_self_dir(importer), [mod])
        if found:
            return [(file_id(found), PARSED)]
        return _module("rust", mod)
    mod = re.sub(r"::\{.*$", "", mod)
    mod = re.sub(r"\s+as\s+\w+$", "", mod)
    segs = [s for s in mod.split("::") if s and s != "*"]
    if not segs:
        return _module("rust", module)
    first = segs[0]
    if first == "crate":
        base = _rust_crate_root(idx, importer)
        rest = segs[1:]
    elif first in ("self", "super"):
        base = _rust_self_dir(importer)
        rest = segs[1:]
        if first == "super":
            base = _dirname(base)
        while rest and rest[0] == "super":
            base = _dirname(base)
            rest = rest[1:]
    else:
        return _module("rust", first)
    if base is None:
        return _module("rust", mod)
    for k in range(len(rest), 0, -1):
        found = _rust_mod_file(idx, base, rest[:k])
        if found and found != importer:
            return [(file_id(found), HEURISTIC)]
    if first == "crate":
        for root_file in ("lib.rs", "main.rs"):
            cand = _join(base, root_file)
            if idx.exists(cand) and cand != importer:
                return [(file_id(cand), HEURISTIC)]  # type: ignore[arg-type]
    if first in ("self", "super"):
        for cand in (_join(base, "mod.rs"), (base + ".rs") if base != "." else None):
            if cand and idx.exists(cand) and cand != importer:
                return [(file_id(cand), HEURISTIC)]
    return _module("rust", mod)


# ------------------------------------------------------------------------------------- php


def _php_clean(spec: str) -> str:
    s = re.sub(r"__DIR__|dirname\(__FILE__\)", "", spec)
    m = re.search(r"['\"]([^'\"]+)['\"]", s)
    if m:
        s = m.group(1)
    s = re.sub(r"^\s*\.\s*(?=/)", "", s.strip())
    return s.strip()


def resolve_php(idx: ProjectIndex, importer: str, module: str, kind: str, is_relative: bool) -> list[Target]:
    mod = module.strip()
    if kind.startswith(("require", "include")) or mod.endswith(".php") or "/" in mod:
        spec = _php_clean(mod)
        if not spec:
            return _module("php", mod)
        rel = _join(_dirname(importer), spec.lstrip("/"))
        if idx.exists(rel):
            return [(file_id(rel), PARSED)]  # type: ignore[arg-type]
        rooted = norm(spec)
        if idx.exists(rooted):
            return [(file_id(rooted), HEURISTIC)]  # type: ignore[arg-type]
        picked = idx.pick(importer, idx.suffix_match(spec.lstrip("./")))
        return picked or _module("php", spec)
    ns = mod.lstrip("\\")
    ns = re.sub(r"\s+as\s+\w+$", "", ns, flags=re.I)
    if ns.lower().startswith(("function ", "const ")):
        ns = ns.split(None, 1)[1]
    cands = sorted(idx.php_fq.get(ns, set()))
    if cands:
        return idx.pick(importer, cands)
    segs = [s for s in ns.split("\\") if s]
    for k in range(0, max(len(segs) - 1, 1)):
        rel = "/".join(segs[k:]) + ".php"
        cands = idx.suffix_match(rel)
        if cands:
            return idx.pick(importer, cands)
    return _module("php", "\\".join(segs[:-1]) if len(segs) > 1 else ns)


# ------------------------------------------------------------------------------------- ruby


def resolve_ruby(idx: ProjectIndex, importer: str, module: str, is_relative: bool) -> list[Target]:
    spec = module.strip().strip("'\"")
    rb = spec if spec.endswith(".rb") else spec + ".rb"
    if is_relative or spec.startswith(("./", "../")):
        rel = _join(_dirname(importer), rb)
        if idx.exists(rel):
            return [(file_id(rel), PARSED)]  # type: ignore[arg-type]
        return _module("ruby", spec)
    for root in ("lib", "."):
        cand = _join(root, rb)
        if idx.exists(cand):
            return [(file_id(cand), HEURISTIC)]  # type: ignore[arg-type]
    cands = idx.suffix_match(rb) if "/" in spec else []
    picked = idx.pick(importer, cands)
    return picked or _module("ruby", spec.split("/")[0])


# ===================================================================================== dispatch


def _dedupe(targets: list[Target]) -> list[Target]:
    seen: dict[str, str] = {}
    for t, c in targets:
        if t not in seen:
            seen[t] = c
    return list(seen.items())


def resolve_import(idx: ProjectIndex, lang: str | None, importer: str, module: str, *, kind: str = "import",
                   names: list[str] | None = None, level: int = 0, is_relative: bool = False,
                   is_system: bool = False) -> list[Target]:
    """Resolve one import fact. Returns ``[(node_id, confidence), ...]`` (possibly empty only
    when an import refers to the importer itself, e.g. a C# file using its own namespace)."""
    names = names or []
    lang = lang or "unknown"
    if lang == "python":
        out = resolve_python(idx, importer, module, names, level, is_relative)
    elif lang in JS_LANGS:
        out = resolve_js(idx, lang, importer, module)
    elif lang in ("java", "kotlin"):
        out = resolve_jvm(idx, lang, importer, module)
    elif lang in ("c", "cpp"):
        out = resolve_c(idx, lang, importer, module, is_system)
    elif lang == "csharp":
        out = resolve_csharp(idx, importer, module)
    elif lang == "go":
        out = resolve_go(idx, importer, module)
    elif lang == "rust":
        out = resolve_rust(idx, importer, module, kind)
    elif lang == "php":
        out = resolve_php(idx, importer, module, kind, is_relative)
    elif lang == "ruby":
        out = resolve_ruby(idx, importer, module, is_relative)
    else:
        out = _module(lang, module)
    return _dedupe(out)


def base_simple_name(raw: str) -> str:
    """'models.Model' -> 'Model', 'Base<T>' -> 'Base', 'ns::Base' -> 'Base', 'public Foo' -> 'Foo'."""
    s = re.sub(r"<.*$", "", raw.strip())
    s = re.sub(r"\(.*$", "", s)
    s = s.split()[-1] if s.split() else s
    for sep in ("::", "\\", "."):
        if sep in s:
            s = s.rsplit(sep, 1)[1]
    return s.strip()
