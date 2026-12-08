"""Performance sanity check: ~1000 small files must scan well under a minute."""

from __future__ import annotations

import time

from codemap.core.models.scan import FileStatus
from codemap.core.scanner import scan

PY_TEMPLATE = '''import os
from .mod_{prev} import Thing{prev}


class Thing{i}(Thing{prev}):
    def run(self, value):
        return os.path.join(str(value), "{i}")


def helper_{i}(x):
    return Thing{i}().run(x)
'''

TS_TEMPLATE = '''import {{ Base{prev} }} from "./mod_{prev}";

export interface Shape{i} {{ area(): number; }}

export class Base{i} extends Base{prev} implements Shape{i} {{
  area(): number {{ return {i}; }}
}}

export const make{i} = () => new Base{i}();
'''


def test_scan_1000_files_quickly(tmp_path):
    n = 500
    for i in range(n):
        pkg = tmp_path / f"pkg{i // 50}"
        pkg.mkdir(exist_ok=True)
        (pkg / f"mod_{i}.py").write_text(PY_TEMPLATE.format(i=i, prev=max(i - 1, 0)), encoding="utf-8")
        (pkg / f"mod_{i}.ts").write_text(TS_TEMPLATE.format(i=i, prev=max(i - 1, 0)), encoding="utf-8")

    start = time.perf_counter()
    results = list(scan(tmp_path))
    elapsed = time.perf_counter() - start

    assert len(results) == 2 * n
    assert all(r.status == FileStatus.PARSED for r in results)
    assert sum(len(r.parse.symbols) for r in results) >= n * 6
    assert elapsed < 60, f"scan took {elapsed:.1f}s"
