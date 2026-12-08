"""Import / extends / calls resolution per language, with hand-made parse results."""

from __future__ import annotations

from codemap.core.graph.indexer import index_project
from codemap.core.models.scan import ParseResult
from codemap.core.storage import SqliteStore

from .helpers import FakeScanner, call, imp, sym, write_tree


def build(tmp_path, db_path, files: dict[str, str], parses: dict[str, ParseResult]):
    root = tmp_path / "proj"
    write_tree(root, files)
    summary = index_project(db_path, root, scanner=FakeScanner(parses))
    store = SqliteStore(db_path)
    edges = store.list_edges(summary["project_id"], ["imports", "extends", "calls"])
    return store, summary, {(e["source"], e["target"], e["kind"]): e for e in edges}


def edge(edges, src, tgt, kind="imports"):
    return edges.get((src, tgt, kind))


def test_python_relative_absolute_package_and_external(tmp_path, db_path):
    files = {"pkg/__init__.py": "", "pkg/a.py": "x\n", "pkg/b.py": "x\n", "pkg/sub/__init__.py": "",
             "pkg/sub/c.py": "x\n", "main.py": "x\n"}
    parses = {
        "pkg/a.py": ParseResult("python", imports=[
            imp(".b", 1, "from", names=["f"], is_relative=True, level=1),
            imp(".", 2, "from", names=["sub"], is_relative=True, level=1),
            imp("os.path", 3, "import")]),
        "pkg/sub/c.py": ParseResult("python", imports=[
            imp("..b", 1, "from", names=["f"], is_relative=True, level=2)]),
        "main.py": ParseResult("python", imports=[imp("pkg.sub.c", 1, "from", names=["x"]),
                                                  imp("pkg", 2, "import")]),
    }
    _, _, e = build(tmp_path, db_path, files, parses)
    assert edge(e, "file:pkg/a.py", "file:pkg/b.py")["confidence"] == "parsed"
    assert edge(e, "file:pkg/a.py", "file:pkg/sub/__init__.py")["confidence"] == "parsed"
    assert edge(e, "file:pkg/a.py", "mod:python:os")["confidence"] == "parsed"
    assert edge(e, "file:pkg/sub/c.py", "file:pkg/b.py")["confidence"] == "parsed"
    assert edge(e, "file:main.py", "file:pkg/sub/c.py")["confidence"] == "parsed"
    assert edge(e, "file:main.py", "file:pkg/__init__.py")["confidence"] == "parsed"
    ev = edge(e, "file:pkg/a.py", "file:pkg/b.py")
    assert ev["evidence"] == {"file": "pkg/a.py", "start_line": 1, "end_line": 1}
    assert ev["detail"] == "from .b import f"


def test_python_ambiguous_suffix_is_heuristic(tmp_path, db_path):
    files = {"x/models.py": "", "y/models.py": "", "app/run.py": ""}
    parses = {"app/run.py": ParseResult("python", imports=[imp("models", 1)])}
    _, _, e = build(tmp_path, db_path, files, parses)
    targets = [k for k in e if k[0] == "file:app/run.py"]
    assert len(targets) == 1 and e[targets[0]]["confidence"] == "heuristic"


def test_js_ts_relative_extension_and_index(tmp_path, db_path):
    files = {"src/a.ts": "", "src/b.tsx": "", "src/lib/index.js": "", "src/util.ts": "", "src/main.js": ""}
    parses = {
        "src/a.ts": ParseResult("typescript", imports=[imp("./b", 1), imp("./lib", 2), imp("./util.js", 3),
                                                        imp("@scope/pkg/deep", 4), imp("react", 5)]),
        "src/main.js": ParseResult("javascript", imports=[imp("./missing", 1, "require")]),
    }
    _, _, e = build(tmp_path, db_path, files, parses)
    assert edge(e, "file:src/a.ts", "file:src/b.tsx")["confidence"] == "parsed"
    assert edge(e, "file:src/a.ts", "file:src/lib/index.js")["confidence"] == "parsed"
    assert edge(e, "file:src/a.ts", "file:src/util.ts")["confidence"] == "parsed"
    assert edge(e, "file:src/a.ts", "mod:typescript:@scope/pkg")["confidence"] == "parsed"
    assert edge(e, "file:src/a.ts", "mod:typescript:react")
    assert edge(e, "file:src/main.js", "mod:javascript:./missing")["confidence"] == "parsed"


def test_java_kotlin_package_index(tmp_path, db_path):
    files = {"src/com/x/model/User.java": "", "src/com/x/App.java": "", "src/com/x/util/Tools.kt": ""}
    parses = {
        "src/com/x/model/User.java": ParseResult("java", package="com.x.model", symbols=[sym("User", "class")]),
        "src/com/x/App.java": ParseResult("java", package="com.x", imports=[
            imp("com.x.model.User", 1), imp("java.util.List", 2), imp("com.x.util.helper", 3)]),
        "src/com/x/util/Tools.kt": ParseResult("kotlin", package="com.x.util", symbols=[sym("helper")]),
    }
    _, _, e = build(tmp_path, db_path, files, parses)
    assert edge(e, "file:src/com/x/App.java", "file:src/com/x/model/User.java")["confidence"] == "parsed"
    assert edge(e, "file:src/com/x/App.java", "mod:java:java.util")["confidence"] == "parsed"
    assert edge(e, "file:src/com/x/App.java", "file:src/com/x/util/Tools.kt")


def test_c_cpp_includes(tmp_path, db_path):
    files = {"src/main.c": "", "src/util.h": "", "include/deep/conf.h": "", "lib/x.cpp": ""}
    parses = {
        "src/main.c": ParseResult("c", imports=[imp("util.h", 1, "include"), imp("stdio.h", 2, "include",
                                                                                   is_system=True),
                                                imp("conf.h", 3, "include")]),
        "lib/x.cpp": ParseResult("cpp", imports=[imp("vector", 1, "include", is_system=True)]),
    }
    _, _, e = build(tmp_path, db_path, files, parses)
    assert edge(e, "file:src/main.c", "file:src/util.h")["confidence"] == "parsed"
    assert edge(e, "file:src/main.c", "mod:c:stdio.h")["confidence"] == "parsed"
    assert edge(e, "file:src/main.c", "file:include/deep/conf.h")["confidence"] == "heuristic"
    assert edge(e, "file:lib/x.cpp", "mod:cpp:vector")


def test_csharp_namespace_using_is_heuristic(tmp_path, db_path):
    files = {"A.cs": "", "B.cs": "", "Program.cs": ""}
    parses = {
        "A.cs": ParseResult("csharp", package="App.Models"),
        "B.cs": ParseResult("csharp", package="App.Models"),
        "Program.cs": ParseResult("csharp", package="App", imports=[imp("App.Models", 1, "using"),
                                                                     imp("System", 2, "using")]),
    }
    _, _, e = build(tmp_path, db_path, files, parses)
    assert edge(e, "file:Program.cs", "file:A.cs")["confidence"] == "heuristic"
    assert edge(e, "file:Program.cs", "file:B.cs")["confidence"] == "heuristic"
    assert edge(e, "file:Program.cs", "mod:csharp:System")["confidence"] == "parsed"


def test_go_module_prefix(tmp_path, db_path):
    files = {"go.mod": "module example.com/app\n\ngo 1.22\n", "main.go": "", "internal/db/db.go": "",
             "internal/db/pool.go": "", "internal/db/db_test.go": ""}
    parses = {"main.go": ParseResult("go", package="main", imports=[imp("example.com/app/internal/db", 1),
                                                                     imp("fmt", 2)])}
    _, _, e = build(tmp_path, db_path, files, parses)
    assert edge(e, "file:main.go", "file:internal/db/db.go")["confidence"] == "parsed"
    assert edge(e, "file:main.go", "file:internal/db/pool.go")["confidence"] == "parsed"
    assert not edge(e, "file:main.go", "file:internal/db/db_test.go")
    assert edge(e, "file:main.go", "mod:go:fmt")


def test_rust_mod_and_use(tmp_path, db_path):
    files = {"src/main.rs": "", "src/util.rs": "", "src/db/mod.rs": "", "src/db/pool.rs": ""}
    parses = {
        "src/main.rs": ParseResult("rust", imports=[imp("util", 1, "include", is_relative=True),
                                                    imp("db", 2, "include", is_relative=True),
                                                    imp("std::collections::HashMap", 3, "use")]),
        "src/db/mod.rs": ParseResult("rust", imports=[imp("pool", 1, "include", is_relative=True),
                                                      imp("crate::util::helper", 2, "use")]),
    }
    _, _, e = build(tmp_path, db_path, files, parses)
    assert edge(e, "file:src/main.rs", "file:src/util.rs")["confidence"] == "parsed"
    assert edge(e, "file:src/main.rs", "file:src/db/mod.rs")["confidence"] == "parsed"
    assert edge(e, "file:src/main.rs", "mod:rust:std")
    assert edge(e, "file:src/db/mod.rs", "file:src/db/pool.rs")["confidence"] == "parsed"
    assert edge(e, "file:src/db/mod.rs", "file:src/util.rs")["confidence"] == "heuristic"


def test_php_and_ruby(tmp_path, db_path):
    files = {"index.php": "", "lib/helpers.php": "", "src/Models/User.php": "",
             "app.rb": "", "shop/cart.rb": "", "lib/tool.rb": ""}
    parses = {
        "index.php": ParseResult("php", imports=[imp("./lib/helpers.php", 1, "require_once", is_relative=True),
                                                 imp("App\\Models\\User", 2, "use")]),
        "src/Models/User.php": ParseResult("php", package="App\\Models", symbols=[sym("User", "class")]),
        "app.rb": ParseResult("ruby", imports=[imp("shop/cart", 1, "require", is_relative=True),
                                               imp("tool", 2, "require"), imp("json", 3, "require")]),
    }
    _, _, e = build(tmp_path, db_path, files, parses)
    assert edge(e, "file:index.php", "file:lib/helpers.php")["confidence"] == "parsed"
    assert edge(e, "file:index.php", "file:src/Models/User.php")["confidence"] == "heuristic"
    assert edge(e, "file:app.rb", "file:shop/cart.rb")["confidence"] == "parsed"
    assert edge(e, "file:app.rb", "file:lib/tool.rb")["confidence"] == "heuristic"
    assert edge(e, "file:app.rb", "mod:ruby:json")["confidence"] == "parsed"


def test_extends_and_calls(tmp_path, db_path):
    files = {"base.py": "", "models.py": "", "other/thing.py": ""}
    parses = {
        "base.py": ParseResult("python", symbols=[sym("Base", "class", 1, 5), sym("helper", "function", 7, 8)]),
        "models.py": ParseResult(
            "python",
            imports=[imp("base", 1, "from", names=["Base", "helper"])],
            symbols=[sym("Local", "class", 3, 4), sym("User", "class", 6, 20, bases=["base.Base"]),
                     sym("Admin", "class", 22, 30, bases=["Local"]),
                     sym("Odd", "class", 32, 33, bases=["Thing"]),
                     sym("save", "method", 8, 12, parent="User"), sym("check", "method", 14, 16, parent="User")],
            calls=[call("check", 9, "User.save", receiver="self"), call("helper", 10, "User.save"),
                   call("nowhere", 11, "User.save")]),
        "other/thing.py": ParseResult("python", symbols=[sym("Thing", "class", 1, 2)]),
    }
    _, _, e = build(tmp_path, db_path, files, parses)
    assert edge(e, "sym:models.py#User@6", "sym:base.py#Base@1", "extends")["confidence"] == "parsed"
    assert edge(e, "sym:models.py#Admin@22", "sym:models.py#Local@3", "extends")["confidence"] == "parsed"
    assert edge(e, "sym:models.py#Odd@32", "sym:other/thing.py#Thing@1", "extends")["confidence"] == "heuristic"
    c1 = edge(e, "sym:models.py#User.save@8", "sym:models.py#User.check@14", "calls")
    c2 = edge(e, "sym:models.py#User.save@8", "sym:base.py#helper@7", "calls")
    assert c1["confidence"] == c2["confidence"] == "heuristic"
    assert c1["evidence"]["start_line"] == 9
    assert not [k for k in e if k[2] == "calls" and "nowhere" in k[1]]


def test_contains_edges_and_symbol_parents(tmp_path, db_path):
    files = {"a/b/c.py": "line\n" * 5}
    parses = {"a/b/c.py": ParseResult("python", symbols=[sym("K", "class", 1, 5), sym("m", "method", 2, 3, parent="K")])}
    store, s, _ = build(tmp_path, db_path, files, parses)
    contains = {(x["source"], x["target"]): x for x in store.list_edges(s["project_id"], ["contains"])}
    assert contains[("dir:.", "dir:a")]["evidence"] == {"file": "a", "start_line": None, "end_line": None}
    assert contains[("dir:a/b", "file:a/b/c.py")]["evidence"]["end_line"] == 5
    assert ("file:a/b/c.py", "sym:a/b/c.py#K@1") in contains
    assert ("sym:a/b/c.py#K@1", "sym:a/b/c.py#K.m@2") in contains
    assert all(x["confidence"] == "parsed" for x in contains.values())
    node = store.get_node(s["project_id"], "sym:a/b/c.py#K.m@2")["node"]
    assert node["parent"] == "sym:a/b/c.py#K@1"
