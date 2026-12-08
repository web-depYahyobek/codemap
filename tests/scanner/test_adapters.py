"""Per-language adapter tests: symbols, kinds, line ranges, imports, parents/bases, has_main."""

from __future__ import annotations

import textwrap
from concurrent.futures import ThreadPoolExecutor

import pytest

from codemap.core.models.scan import ParseResult, SymbolInfo
from codemap.core.models.types import SymbolKind
from codemap.core.parsers.registry import adapter_for_path, get_adapter, supported_languages


def parse(path: str, code: str) -> ParseResult:
    adapter = adapter_for_path(path)
    assert adapter is not None, path
    return adapter.parse(textwrap.dedent(code).lstrip("\n").encode("utf-8"), path)


def sym(result: ParseResult, qualified_name: str) -> SymbolInfo:
    matches = [s for s in result.symbols if s.qualified_name == qualified_name]
    assert matches, f"{qualified_name} not in {[s.qualified_name for s in result.symbols]}"
    return matches[0]


def modules(result: ParseResult) -> list[str]:
    return [i.module for i in result.imports]


# --------------------------------------------------------------------------- python


PY = """
import os, sys as system
from . import models
from ..core.db import Session, engine as eng
from .x import *
import numpy.linalg


class Base:
    pass


class User(Base, models.Mixin, metaclass=Meta):
    def save(self):
        self._validate()
        os.path.join("a", "b")

    def _validate(self):
        def inner():
            return 1
        return inner()


async def fetch(url: str) -> bytes:
    return b""


if __name__ == "__main__":
    fetch("x")
"""


def test_python_symbols():
    r = parse("pkg/mod.py", PY)
    assert r.language == "python"
    assert r.error_nodes == 0
    user = sym(r, "User")
    assert user.kind == SymbolKind.CLASS
    assert user.bases == ["Base", "models.Mixin"]
    assert (user.start_line, user.end_line) == (12, 20)
    save = sym(r, "User.save")
    assert save.kind == SymbolKind.METHOD and save.parent == "User"
    assert (save.start_line, save.end_line) == (13, 15)
    assert save.signature == "def save(self)"
    assert sym(r, "User._validate").visibility == "private"
    inner = sym(r, "User._validate.inner")
    assert inner.kind == SymbolKind.FUNCTION and inner.parent == "User._validate"
    fetch = sym(r, "fetch")
    assert fetch.kind == SymbolKind.FUNCTION and fetch.parent is None
    assert fetch.signature == "async def fetch(url: str) -> bytes"
    assert r.has_main is True


def test_python_imports():
    r = parse("pkg/mod.py", PY)
    imps = r.imports
    assert modules(r) == ["os", "sys", ".", "..core.db", ".x", "numpy.linalg"]
    assert imps[1].alias == "system"
    assert imps[2].is_relative and imps[2].level == 1 and imps[2].names == ["models"] and imps[2].kind == "from"
    assert imps[3].level == 2 and imps[3].names == ["Session", "engine"]
    assert imps[4].names == ["*"]
    assert imps[0].kind == "import" and not imps[0].is_relative and imps[0].level == 0
    assert all(i.line == i.end_line for i in imps)


def test_python_calls():
    r = parse("pkg/mod.py", PY)
    calls = {(c.name, c.receiver, c.caller) for c in r.calls}
    assert ("_validate", "self", "User.save") in calls
    assert ("join", "os.path", "User.save") in calls
    assert ("fetch", None, None) in calls


def test_python_no_main_without_guard():
    r = parse("a.py", "def main():\n    pass\n")
    assert r.has_main is False


# --------------------------------------------------------------------------- javascript


JS = """
import React, { useState } from "react";
import * as path from "path";
import "./side-effect.css";
export { a, b } from "./ab";
export * from "../lib";
const fs = require("fs");

class Animal {
  speak() { return 1; }
  #secret() {}
}

class Dog extends Animal {
  bark() { helper.run(); this.speak(); }
}

export function main() {
  return import("./lazy");
}

const arrow = (x) => x * 2;
const obj = { notAFunctionName: 1 };
"""


def test_javascript():
    r = parse("src/app.js", JS)
    assert r.language == "javascript" and r.error_nodes == 0
    assert modules(r) == ["react", "path", "./side-effect.css", "./ab", "../lib", "fs", "./lazy"]
    kinds = [i.kind for i in r.imports]
    assert kinds == ["import", "import", "import", "from", "from", "require", "dynamic"]
    assert r.imports[0].names == ["React", "useState"]
    assert r.imports[1].alias == "path" and r.imports[1].names == ["*"]
    assert r.imports[2].is_relative and r.imports[4].is_relative and not r.imports[0].is_relative
    assert sym(r, "Dog").bases == ["Animal"]
    assert sym(r, "Dog.bark").kind == SymbolKind.METHOD
    assert sym(r, "Animal.#secret").visibility == "private"
    assert sym(r, "main").kind == SymbolKind.FUNCTION
    arrow = sym(r, "arrow")
    assert arrow.kind == SymbolKind.FUNCTION and arrow.start_line == 21
    assert not any(s.name == "obj" for s in r.symbols)
    assert ("run", "helper", "Dog.bark") in {(c.name, c.receiver, c.caller) for c in r.calls}
    assert r.has_main is False


def test_jsx_extension():
    r = parse("c.jsx", "export const C = () => <div onClick={() => go()}>hi</div>;\n")
    assert r.error_nodes == 0
    assert sym(r, "C").kind == SymbolKind.FUNCTION


# --------------------------------------------------------------------------- typescript


TS = """
import type { Foo } from "./types";
import fs = require("fs");

export interface Shape extends Base, Other<T> {
  area(): number;
}

export type ID = string | number;

enum Color { Red, Green }

export abstract class Circle extends BaseShape<number> implements Shape {
  private r: number = 1;
  constructor(r: number) { super(); }
  public area(): number { return Math.PI * this.r; }
  protected static make = (r: number) => new Circle(r);
}

namespace Geometry {
  export function unit(): number { return 1; }
}
"""


def test_typescript():
    r = parse("src/shape.ts", TS)
    assert r.language == "typescript" and r.error_nodes == 0
    assert modules(r) == ["./types", "fs"]
    assert r.imports[1].kind == "require" and r.imports[1].alias == "fs"
    shape = sym(r, "Shape")
    assert shape.kind == SymbolKind.INTERFACE and shape.bases == ["Base", "Other"]
    assert sym(r, "Shape.area").kind == SymbolKind.METHOD
    assert sym(r, "ID").kind == SymbolKind.TYPE
    assert sym(r, "Color").kind == SymbolKind.ENUM
    circle = sym(r, "Circle")
    assert circle.kind == SymbolKind.CLASS
    assert circle.bases == ["BaseShape", "Shape"]
    assert (circle.start_line, circle.end_line) == (12, 17)
    assert sym(r, "Circle.area").visibility == "public"
    assert sym(r, "Circle.make").kind == SymbolKind.METHOD
    assert sym(r, "Geometry").kind == SymbolKind.NAMESPACE
    assert sym(r, "Geometry.unit").parent == "Geometry"


def test_tsx_uses_tsx_grammar():
    code = """
    import React from "react";
    export function App(props: { n: number }) {
      return <div className="x">{props.n}</div>;
    }
    """
    r = parse("src/App.tsx", code)
    assert r.error_nodes == 0
    assert sym(r, "App").kind == SymbolKind.FUNCTION
    # the same JSX in a .ts file is not valid TypeScript
    assert parse("src/App.ts", code).error_nodes > 0


# --------------------------------------------------------------------------- java


JAVA = """
package com.example.app;

import java.util.List;
import static java.lang.Math.*;

public class App extends Base<String> implements Runnable, Comparable<App> {
    private int x;

    public App() { super(); }

    public static void main(String[] args) {
        new App().run();
        helper();
    }

    @Override
    public void run() {}

    interface Inner extends A, B {}

    enum Mode { ON, OFF }
}
"""


def test_java():
    r = parse("src/App.java", JAVA)
    assert r.language == "java" and r.error_nodes == 0
    assert r.package == "com.example.app"
    assert modules(r) == ["java.util.List", "java.lang.Math"]
    assert r.imports[0].names == ["List"] and r.imports[1].names == ["*"]
    app = sym(r, "App")
    assert app.kind == SymbolKind.CLASS and app.visibility == "public"
    assert app.bases == ["Base", "Runnable", "Comparable"]
    assert (app.start_line, app.end_line) == (6, 22)
    main = sym(r, "App.main")
    assert main.kind == SymbolKind.METHOD and main.parent == "App"
    assert main.signature == "public static void main(String[] args)"
    assert sym(r, "App.Inner").kind == SymbolKind.INTERFACE
    assert sym(r, "App.Inner").bases == ["A", "B"]
    assert sym(r, "App.Mode").kind == SymbolKind.ENUM
    assert r.has_main is True
    assert ("helper", None, "App.main") in {(c.name, c.receiver, c.caller) for c in r.calls}


def test_java_non_static_main_is_not_entry():
    r = parse("A.java", "class A { public void main(String[] a) {} }\n")
    assert r.has_main is False


# --------------------------------------------------------------------------- c


C = """
#include <stdio.h>
#include "util.h"

struct point { int x; int y; };
typedef struct { int w; } Size;
enum color { RED, GREEN };

static int helper(int a) { return a; }

int main(int argc, char **argv) {
    printf("%d", helper(1));
    return 0;
}
"""


def test_c():
    r = parse("src/main.c", C)
    assert r.language == "c" and r.error_nodes == 0
    assert modules(r) == ["stdio.h", "util.h"]
    assert r.imports[0].is_system and not r.imports[1].is_system
    assert all(i.kind == "include" for i in r.imports)
    assert r.imports[0].end_line == 1
    assert sym(r, "point").kind == SymbolKind.STRUCT
    assert sym(r, "Size").kind == SymbolKind.STRUCT
    assert sym(r, "color").kind == SymbolKind.ENUM
    helper = sym(r, "helper")
    assert helper.kind == SymbolKind.FUNCTION and helper.visibility == "private"
    main = sym(r, "main")
    assert (main.start_line, main.end_line) == (10, 13)
    assert r.has_main is True
    assert ("helper", None, "main") in {(c.name, c.receiver, c.caller) for c in r.calls}


def test_c_header_prototypes():
    r = parse("util.h", "int add(int a, int b);\nvoid reset(void);\n")
    assert [s.qualified_name for s in r.symbols] == ["add", "reset"]
    assert r.has_main is False
    # prototypes in .c files are not symbols
    assert parse("x.c", "int add(int a, int b);\n").symbols == []


# --------------------------------------------------------------------------- cpp


CPP = """
#include <vector>
#include "shape.hpp"

namespace geo {
class Shape {
public:
    virtual double area() const = 0;
};

class Circle : public Shape, private Mixin<int> {
public:
    Circle(double r) : r_(r) {}
    double area() const override { return helper(r_); }
private:
    void secret();
    double r_;
};
}

double geo::Circle::perimeter() const { return 2 * r_; }

int main() {
    geo::Circle c(1);
    c.area();
    std::sort(v.begin(), v.end());
}
"""


def test_cpp():
    r = parse("src/main.cpp", CPP)
    assert r.language == "cpp" and r.error_nodes == 0
    assert modules(r) == ["vector", "shape.hpp"]
    assert sym(r, "geo").kind == SymbolKind.NAMESPACE
    circle = sym(r, "geo.Circle")
    assert circle.kind == SymbolKind.CLASS and circle.parent == "geo"
    assert circle.bases == ["Shape", "Mixin"]
    assert sym(r, "geo.Circle.area").kind == SymbolKind.METHOD
    assert sym(r, "geo.Circle.area").visibility == "public"
    assert sym(r, "geo.Circle.secret").visibility == "private"
    assert sym(r, "geo.Shape.area").kind == SymbolKind.METHOD
    peri = sym(r, "geo.Circle.perimeter")
    assert peri.kind == SymbolKind.METHOD and peri.parent == "geo.Circle"
    assert sym(r, "main").kind == SymbolKind.FUNCTION
    assert r.has_main is True
    calls = {(c.name, c.receiver) for c in r.calls}
    assert ("sort", "std") in calls and ("area", "c") in calls


# --------------------------------------------------------------------------- csharp


CS = """
using System;
using static System.Math;
using Col = System.Collections.Generic;

namespace App.Core
{
    public interface IShape { double Area(); }

    public struct Pt { public int X; }

    public enum Color { Red }

    internal class Circle : Shape, IShape
    {
        public Circle(double r) { }
        public override double Area() => PI;
        private static void Main(string[] args) { Console.WriteLine("x"); }
    }
}
"""


def test_csharp():
    r = parse("src/Circle.cs", CS)
    assert r.language == "csharp" and r.error_nodes == 0
    assert r.package == "App.Core"
    assert modules(r) == ["System", "System.Math", "System.Collections.Generic"]
    assert all(i.kind == "using" for i in r.imports)
    assert r.imports[2].alias == "Col"
    assert sym(r, "App.Core").kind == SymbolKind.NAMESPACE
    assert sym(r, "App.Core.IShape").kind == SymbolKind.INTERFACE
    assert sym(r, "App.Core.Pt").kind == SymbolKind.STRUCT
    assert sym(r, "App.Core.Color").kind == SymbolKind.ENUM
    circle = sym(r, "App.Core.Circle")
    assert circle.bases == ["Shape", "IShape"] and circle.visibility == "internal"
    assert (circle.start_line, circle.end_line) == (13, 18)
    main = sym(r, "App.Core.Circle.Main")
    assert main.kind == SymbolKind.METHOD and main.visibility == "private"
    assert r.has_main is True


def test_csharp_file_scoped_namespace():
    r = parse("P.cs", "namespace Shop.Api;\npublic class P { public void Run() { } }\n")
    assert r.package == "Shop.Api"
    assert sym(r, "P.Run").kind == SymbolKind.METHOD
    assert r.has_main is False


# --------------------------------------------------------------------------- go


GO = """
package main

import "fmt"
import (
	u "example.com/app/util"
	_ "embed"
)

type Server struct {
	Base
	port int
}

type Handler interface {
	Serve() error
}

type ID = string

func (s *Server) Start() error {
	u.Run()
	return nil
}

func helper() {}

func main() {
	fmt.Println("x")
}
"""


def test_go():
    r = parse("cmd/main.go", GO)
    assert r.language == "go" and r.error_nodes == 0
    assert r.package == "main"
    assert modules(r) == ["fmt", "example.com/app/util", "embed"]
    assert r.imports[1].alias == "u" and r.imports[1].line == 5
    server = sym(r, "Server")
    assert server.kind == SymbolKind.STRUCT and server.bases == ["Base"]
    assert (server.start_line, server.end_line) == (9, 12)
    assert sym(r, "Handler").kind == SymbolKind.INTERFACE
    assert sym(r, "ID").kind == SymbolKind.TYPE
    start = sym(r, "Server.Start")
    assert start.kind == SymbolKind.METHOD and start.parent == "Server" and start.visibility == "public"
    assert sym(r, "helper").visibility == "private"
    assert r.has_main is True
    assert ("Run", "u", "Server.Start") in {(c.name, c.receiver, c.caller) for c in r.calls}


# --------------------------------------------------------------------------- rust


RUST = """
mod util;
pub mod db {
    pub fn connect() {}
}
use std::collections::{HashMap, HashSet};
use crate::util::helper as h;
use super::*;

pub struct Point { x: i32 }
enum E { A }
pub trait Shape: Debug { fn area(&self) -> f64; }
impl Shape for Point {
    fn area(&self) -> f64 { util::calc(self.x) }
}
type Alias = i32;
fn main() {
    let p = Point { x: 1 };
    p.area();
}
"""


def test_rust():
    r = parse("src/main.rs", RUST)
    assert r.language == "rust" and r.error_nodes == 0
    assert modules(r) == ["util", "std::collections", "crate::util::helper", "super"]
    mod_import = r.imports[0]
    assert mod_import.kind == "include" and mod_import.is_relative
    assert r.imports[1].kind == "use" and r.imports[1].names == ["HashMap", "HashSet"]
    assert r.imports[2].alias == "h"
    assert r.imports[3].names == ["*"] and r.imports[3].is_relative
    assert sym(r, "db").kind == SymbolKind.NAMESPACE
    assert sym(r, "db.connect").visibility == "public"
    point = sym(r, "Point")
    assert point.kind == SymbolKind.STRUCT and point.bases == ["Shape"]
    assert sym(r, "E").kind == SymbolKind.ENUM
    assert sym(r, "Shape").kind == SymbolKind.TRAIT and sym(r, "Shape").bases == ["Debug"]
    area = sym(r, "Point.area")
    assert area.kind == SymbolKind.METHOD and area.parent == "Point" and area.start_line == 13
    assert sym(r, "Alias").kind == SymbolKind.TYPE
    assert r.has_main is True
    assert ("calc", "util", "Point.area") in {(c.name, c.receiver, c.caller) for c in r.calls}


# --------------------------------------------------------------------------- php


PHP = """
<?php
namespace App\\Models;

use App\\Contracts\\Repo;
use Foo\\{Bar, Baz as Q};
require_once __DIR__ . '/util.php';
include 'lib.php';

interface Shape { public function area(): float; }
trait Loggable { public function log($m) { echo $m; } }

final class User extends Base implements Shape {
    use Loggable;
    private int $id;
    public static function make(int $id): self { return helper($id); }
    protected function save() { $this->repo->store(); }
}

function top($x) { return strlen($x); }
"""


def test_php():
    r = parse("src/User.php", PHP)
    assert r.language == "php" and r.error_nodes == 0
    assert r.package == "App\\Models"
    assert modules(r) == ["App\\Contracts\\Repo", "Foo\\Bar", "Foo\\Baz", "./util.php", "lib.php"]
    assert [i.kind for i in r.imports] == ["use", "use", "use", "require", "include"]
    assert r.imports[2].alias == "Q"
    assert r.imports[3].is_relative
    assert sym(r, "Shape").kind == SymbolKind.INTERFACE
    assert sym(r, "Loggable").kind == SymbolKind.TRAIT
    user = sym(r, "User")
    assert user.kind == SymbolKind.CLASS and user.bases == ["Base", "Shape", "Loggable"]
    assert (user.start_line, user.end_line) == (12, 17)
    assert sym(r, "User.save").visibility == "protected"
    assert sym(r, "User.make").kind == SymbolKind.METHOD
    assert sym(r, "top").kind == SymbolKind.FUNCTION
    assert ("store", "$this->repo", "User.save") in {(c.name, c.receiver, c.caller) for c in r.calls}


# --------------------------------------------------------------------------- ruby


RUBY = """
require 'json'
require_relative "lib/util"

module Shop
  class Cart < Base::Model
    include Comparable

    def add(item)
      items.push(item)
    end

    def self.build
      new
    end

    private

    def secret; end
  end
end

def top
  puts "x"
end
"""


def test_ruby():
    r = parse("app/cart.rb", RUBY)
    assert r.language == "ruby" and r.error_nodes == 0
    assert modules(r) == ["json", "lib/util"]
    assert all(i.kind == "require" for i in r.imports)
    assert not r.imports[0].is_relative and r.imports[1].is_relative
    assert sym(r, "Shop").kind == SymbolKind.NAMESPACE
    cart = sym(r, "Shop.Cart")
    assert cart.kind == SymbolKind.CLASS and cart.parent == "Shop"
    assert cart.bases == ["Base::Model", "Comparable"]
    assert (cart.start_line, cart.end_line) == (5, 19)
    add = sym(r, "Shop.Cart.add")
    assert add.kind == SymbolKind.METHOD and add.visibility == "public"
    assert add.signature == "def add(item)"
    assert sym(r, "Shop.Cart.build").kind == SymbolKind.METHOD
    assert sym(r, "Shop.Cart.secret").visibility == "private"
    assert sym(r, "top").kind == SymbolKind.FUNCTION
    assert ("push", "items", "Shop.Cart.add") in {(c.name, c.receiver, c.caller) for c in r.calls}


# --------------------------------------------------------------------------- kotlin


KOTLIN = """
package com.example.app

import com.example.util.Helper
import kotlin.math.*
import foo.Bar as Baz

open class Base(val x: Int) : Iface, Other() {
    fun greet(name: String): String { return helper.run(name) }
    private fun hidden() {}
}

interface Iface {
    fun f()
}

object Single { fun g() = 1 }

enum class Color { RED }

fun main(args: Array<String>) {
    println("hi")
}
"""


def test_kotlin():
    r = parse("src/Main.kt", KOTLIN)
    assert r.language == "kotlin" and r.error_nodes == 0
    assert r.package == "com.example.app"
    assert modules(r) == ["com.example.util.Helper", "kotlin.math", "foo.Bar"]
    assert r.imports[1].names == ["*"] and r.imports[2].alias == "Baz"
    base = sym(r, "Base")
    assert base.kind == SymbolKind.CLASS and base.bases == ["Iface", "Other"]
    assert (base.start_line, base.end_line) == (7, 10)
    assert sym(r, "Base.greet").kind == SymbolKind.METHOD
    assert sym(r, "Base.hidden").visibility == "private"
    assert sym(r, "Iface").kind == SymbolKind.INTERFACE
    assert sym(r, "Single").kind == SymbolKind.NAMESPACE
    assert sym(r, "Single.g").kind == SymbolKind.METHOD
    assert sym(r, "Color").kind == SymbolKind.ENUM
    assert sym(r, "main").kind == SymbolKind.FUNCTION
    assert r.has_main is True
    assert ("run", "helper", "Base.greet") in {(c.name, c.receiver, c.caller) for c in r.calls}


# --------------------------------------------------------------------------- robustness

EXT = {
    "python": "x.py", "javascript": "x.js", "typescript": "x.ts", "java": "X.java", "c": "x.c",
    "cpp": "x.cpp", "csharp": "X.cs", "go": "x.go", "rust": "x.rs", "php": "x.php", "ruby": "x.rb",
    "kotlin": "x.kt",
}
GARBAGE = [
    b"",
    b"\xff\xfe\x00\x01 not utf8 \x80\x81",
    b"class { def ( ] } ) ;;; <?php }}}} fn fn fn",
    b"(" * 3000 + b")" * 10,
    b"{" * 5000,
]


@pytest.mark.parametrize("language", sorted(EXT))
def test_adapters_never_raise(language):
    adapter = get_adapter(language)
    for blob in GARBAGE:
        result = adapter.parse(blob, EXT[language])
        assert result.language == language
        assert result.error_nodes >= 0
    assert adapter.parse(GARBAGE[2], EXT[language]).error_nodes > 0


def test_every_language_has_an_adapter():
    assert supported_languages() == sorted(EXT)
    for language, path in EXT.items():
        adapter = get_adapter(language)
        assert adapter is not None and adapter.language == language
        assert adapter_for_path(path) is adapter  # cached
        assert path[path.rfind("."):] in adapter.extensions


def test_symbol_lines_are_valid():
    for path, code in [("a.py", PY), ("a.ts", TS), ("A.java", JAVA), ("a.cpp", CPP), ("a.rb", RUBY), ("a.kt", KOTLIN)]:
        r = parse(path, code)
        n_lines = textwrap.dedent(code).lstrip("\n").count("\n")
        for s in r.symbols:
            assert 1 <= s.start_line <= s.end_line <= n_lines, (path, s)
            assert s.signature is None or len(s.signature) <= 200
            assert "\n" not in (s.signature or "")


def test_parse_is_thread_safe():
    expected = {p: parse(p, c) for p, c in [("a.py", PY), ("a.ts", TS), ("A.java", JAVA), ("a.go", GO)]}

    def job(path):
        code = {"a.py": PY, "a.ts": TS, "A.java": JAVA, "a.go": GO}[path]
        return path, parse(path, code)

    with ThreadPoolExecutor(max_workers=8) as pool:
        for path, result in pool.map(job, list(expected) * 25):
            assert result == expected[path]
