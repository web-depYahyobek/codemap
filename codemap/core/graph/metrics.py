"""File-level metrics: strongly connected components (cycles), entry points, unused files.

All algorithms are iterative (no recursion limit issues on large projects).
"""

from __future__ import annotations

import posixpath
import re
from typing import Iterable, Mapping


def tarjan_scc(nodes: Iterable[str], adj: Mapping[str, Iterable[str]]) -> list[list[str]]:
    """Iterative Tarjan. Returns every strongly connected component (including singletons)."""
    index_of: dict[str, int] = {}
    low: dict[str, int] = {}
    on_stack: set[str] = set()
    stack: list[str] = []
    out: list[list[str]] = []
    counter = 0
    for start in sorted(set(nodes)):
        if start in index_of:
            continue
        work: list[tuple[str, Iterable[str]]] = []
        index_of[start] = low[start] = counter
        counter += 1
        stack.append(start)
        on_stack.add(start)
        work.append((start, iter(sorted(adj.get(start, ())))))
        while work:
            v, it = work[-1]
            advanced = False
            for w in it:
                if w not in index_of:
                    index_of[w] = low[w] = counter
                    counter += 1
                    stack.append(w)
                    on_stack.add(w)
                    work.append((w, iter(sorted(adj.get(w, ())))))
                    advanced = True
                    break
                if w in on_stack:
                    low[v] = min(low[v], index_of[w])
            if advanced:
                continue
            work.pop()
            if work:
                parent = work[-1][0]
                low[parent] = min(low[parent], low[v])
            if low[v] == index_of[v]:
                comp = []
                while True:
                    w = stack.pop()
                    on_stack.discard(w)
                    comp.append(w)
                    if w == v:
                        break
                out.append(comp)
    return out


def find_cycles(nodes: Iterable[str], adj: Mapping[str, Iterable[str]]) -> list[list[str]]:
    """Cycles = SCCs of size > 1 plus self-imports. Each is ordered by a DFS walk starting at its
    smallest id, so consecutive members are usually linked by an edge (a true cycle when the SCC
    is a simple loop). Sorted deterministically."""
    cycles: list[list[str]] = []
    for comp in tarjan_scc(nodes, adj):
        members = set(comp)
        if len(comp) == 1:
            v = comp[0]
            if v in set(adj.get(v, ())):
                cycles.append([v])
            continue
        start = min(members)
        order: list[str] = []
        seen = {start}
        stack = [start]
        while stack:
            v = stack.pop()
            order.append(v)
            nxt = sorted((w for w in adj.get(v, ()) if w in members and w not in seen), reverse=True)
            for w in nxt:
                seen.add(w)
            stack.extend(nxt)
        cycles.append(order)
    cycles.sort(key=lambda c: (c[0], len(c)))
    return cycles


# ---------------------------------------------------------------------------- entry points

_ENTRY_STEMS = {"main", "index", "app", "server", "cli"}
_ENTRY_NAMES = {"__main__.py", "manage.py", "program.cs"}


def entry_reason(path: str, has_main: bool, package_json_entries: set[str]) -> str | None:
    if has_main:
        return "has_main"
    if path in package_json_entries:
        return "package.json"
    base = posixpath.basename(path)
    if base.lower() in _ENTRY_NAMES:
        return "filename"
    stem = base.split(".", 1)[0].lower()
    if stem in _ENTRY_STEMS:
        return "filename"
    return None


_TEST_RE = re.compile(r"(^test_.*|.*_test\..*|.*\.test\..*|.*\.spec\..*|.*Tests?\.(java|kt|cs)$|conftest\.py)$")


def is_test_path(path: str) -> bool:
    parts = path.split("/")
    if any(p in ("tests", "test", "__tests__", "spec") for p in parts[:-1]):
        return True
    return bool(_TEST_RE.match(parts[-1]))


def is_package_marker(path: str) -> bool:
    base = posixpath.basename(path)
    return base in ("__init__.py", "__init__.pyi", "mod.rs", "lib.rs") or base.split(".", 1)[0] == "index"
