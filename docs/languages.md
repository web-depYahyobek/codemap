# Supported languages (Phase 1)

All 12 languages are parsed with Tree-sitter grammars that ship as Python wheels, so no compiler
or network access is needed. "Supported" means syntax-level extraction. It does **not** mean full
semantic understanding: see the confidence column and the limits below.

| Language | Extensions | Symbols extracted | Imports read | Import resolution (confidence) |
|---|---|---|---|---|
| Python | `.py` `.pyi` | functions, classes, methods, bases | `import`, `from ... import`, relative levels | dotted module -> file, packages via `__init__.py` (parsed) |
| JavaScript | `.js` `.mjs` `.cjs` `.jsx` | functions, named arrow functions, classes, methods | `import`, `require()`, `import()`, `export ... from` | relative paths with extension and `index.*` lookup (parsed) |
| TypeScript | `.ts` `.mts` `.cts` `.tsx` | JS + interfaces, type aliases, enums | as JavaScript | as JavaScript (parsed); `tsconfig` path aliases are not resolved yet |
| Java | `.java` | classes, interfaces, enums, methods, extends/implements | `import` | fully qualified class -> file via `package` declarations |
| C | `.c` `.h` | functions, structs, enums | `#include` | `"x.h"` relative to the file (parsed); by unique basename (heuristic); `<x.h>` external |
| C++ | `.cpp` `.cc` `.cxx` `.hpp` `.hh` `.hxx` | C + classes, namespaces, methods, base classes | `#include` | as C |
| C# | `.cs` | namespaces, classes, interfaces, structs, enums, methods, bases | `using` | namespace -> files declaring it (heuristic) |
| Go | `.go` | functions, methods (receiver as parent), structs, interfaces | `import` | `go.mod` module prefix -> package directory |
| Rust | `.rs` | functions, structs, enums, traits, impl methods | `use`, `mod x;` | `mod x;` -> `x.rs` / `x/mod.rs` (parsed); `use crate::...` (heuristic) |
| PHP | `.php` | namespaces, classes, interfaces, traits, functions, methods | `use`, `require`/`include` (`_once`) | relative require (parsed); `use A\B` -> path (heuristic) |
| Ruby | `.rb` | modules, classes, methods, superclass | `require`, `require_relative` | `require_relative` (parsed); `require 'x'` -> `lib/x.rb` (heuristic) |
| Kotlin | `.kt` `.kts` | classes, interfaces, objects, functions | `import` | fully qualified name -> file via `package` declarations |

Every language also gets: line ranges for each symbol, file metrics (lines, fan-in, fan-out),
entry-point detection (`main` functions, `if __name__ == "__main__"`, conventional file names)
and best-effort call sites. `calls` edges are always labelled `heuristic`.

## Known limits

- Dynamic imports with computed names, reflection, dependency injection, macros and generated
  code are not followed.
- `.h` files are treated as C, even in C++ projects.
- TypeScript path aliases, Java/Kotlin wildcard imports and C# `using static` resolve partially.
- Call resolution is name based (same file or imported names only) and skips ambiguous names.
- Files with syntax errors are still parsed; the error count is shown as "parse errors".
