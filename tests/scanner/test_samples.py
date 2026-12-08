"""Scan every sample project and check the facts the samples were built to exhibit."""

from __future__ import annotations

from pathlib import Path

import pytest

from codemap.core.models.scan import FileScan, FileStatus
from codemap.core.models.types import SymbolKind
from codemap.core.scanner import discover, scan

SAMPLES = Path(__file__).resolve().parents[2] / "samples"


def scan_map(name: str) -> dict[str, FileScan]:
    return {s.file.rel_path: s for s in scan(SAMPLES / name)}


def syms(fs: FileScan) -> dict[str, object]:
    assert fs.parse is not None
    return {s.qualified_name: s for s in fs.parse.symbols}


@pytest.mark.parametrize("name", ["python-app", "web-app", "java-app", "polyglot"])
def test_sample_scans_cleanly(name):
    scans = list(scan(SAMPLES / name))
    assert scans, name
    assert [s.file.rel_path for s in scans] == sorted(s.file.rel_path for s in scans)
    assert any(s.file.rel_path == "README.md" for s in scans)
    for s in scans:
        assert s.status in (FileStatus.PARSED, FileStatus.UNSUPPORTED), (s.file.rel_path, s.status, s.error)
        if s.parse is not None:
            assert s.parse.error_nodes == 0, s.file.rel_path
            assert s.line_count > 0 or s.file.size_bytes == 0


def test_python_app():
    scans = scan_map("python-app")
    assert not any(p.startswith("ignored_dir/") for p in scans)  # .gitignore respected
    assert "ignored_dir" not in discover(SAMPLES / "python-app").directories
    main = scans["shop/main.py"]
    assert main.parse.has_main
    product = syms(scans["shop/models/product.py"])
    assert product["Product"].bases == ["Model"]
    assert product["DigitalProduct"].bases == ["Product"]
    assert product["Product.to_dict"].kind == SymbolKind.METHOD
    cart_imports = scans["shop/services/cart.py"].parse.imports
    assert [(i.module, i.level, i.names) for i in cart_imports] == [("..models.product", 2, ["Product"]), (".", 1, ["pricing"])]
    pricing_imports = [i.module for i in scans["shop/services/pricing.py"].parse.imports]
    assert ".cart" in pricing_imports and "shop.config" in pricing_imports
    assert [f.kind for f in scans["shop/config.py"].secrets] == ["aws_access_key"]
    every_import = [i.module for s in scans.values() if s.parse for i in s.parse.imports]
    assert not any("legacy" in m for m in every_import)  # unused module


def test_web_app():
    scans = scan_map("web-app")
    assert scans["package.json"].status == FileStatus.UNSUPPORTED
    index = scans["src/index.ts"].parse
    assert [i.module for i in index.imports] == ["./components", "./store/cart", "./utils/format.js"]
    assert scans["src/components/App.tsx"].file.language == "typescript"
    assert "react" in [i.module for i in scans["src/components/App.tsx"].parse.imports]
    cart = syms(scans["src/store/cart.ts"])
    assert cart["CartStore"].bases == ["Store", "Persistable"]
    assert cart["Item"].kind == SymbolKind.INTERFACE and cart["Currency"].kind == SymbolKind.ENUM
    legacy = scans["src/utils/legacy.js"].parse
    assert [(i.module, i.kind) for i in legacy.imports] == [("path", "require"), ("./format", "require")]
    assert scans["src/utils/format.js"].file.language == "javascript"


def test_java_app():
    scans = scan_map("java-app")
    base = "src/main/java/com/example/shop/"
    app = scans[base + "App.java"].parse
    assert app.package == "com.example.shop" and app.has_main
    assert "com.example.shop.model.Book" in [i.module for i in app.imports]
    assert syms(scans[base + "model/Book.java"])["Book"].bases == ["Product"]
    assert syms(scans[base + "model/Product.java"])["Product"].bases == ["Comparable"]
    repo = syms(scans[base + "service/InMemoryRepository.java"])
    assert repo["InMemoryRepository"].bases == ["Repository"]
    assert syms(scans[base + "service/Repository.java"])["Repository"].kind == SymbolKind.INTERFACE


def test_polyglot():
    scans = scan_map("polyglot")
    langs = {s.file.language for s in scans.values() if s.file.language}
    assert langs == {"c", "cpp", "csharp", "go", "rust", "php", "ruby", "kotlin"}
    mains = {p for p, s in scans.items() if s.parse and s.parse.has_main}
    assert mains == {"c/main.c", "cpp/main.cpp", "csharp/Program.cs", "go/main.go", "rust/src/main.rs", "kotlin/Main.kt"}
    assert "util.h" in [i.module for i in scans["c/main.c"].parse.imports]
    assert syms(scans["cpp/shape.hpp"])["geo.Circle"].bases == ["Shape"]
    assert scans["csharp/Models.cs"].parse.package == "Polyglot.Models"
    assert "example.com/polyglot/greet" in [i.module for i in scans["go/main.go"].parse.imports]
    assert syms(scans["go/greet/greet.go"])["Greeter.Hello"].kind == SymbolKind.METHOD
    rust_imports = [(i.module, i.kind) for i in scans["rust/src/main.rs"].parse.imports]
    assert ("util", "include") in rust_imports and ("crate::util", "use") in rust_imports
    assert syms(scans["rust/src/util.rs"])["Greeter"].bases == ["Speak"]
    php = scans["php/index.php"].parse.imports
    assert [(i.module, i.kind) for i in php] == [("./src/User.php", "require"), ("Polyglot\\Models\\User", "use")]
    ruby = scans["ruby/app.rb"].parse.imports
    assert [(i.module, i.is_relative) for i in ruby] == [("json", False), ("shop/cart", True)]
    assert syms(scans["ruby/shop/cart.rb"])["Shop.Cart"].bases == ["Base"]
    assert syms(scans["kotlin/Util.kt"])["Greeter"].bases == ["Speaker"]
    assert scans["go/go.mod"].status == FileStatus.UNSUPPORTED
