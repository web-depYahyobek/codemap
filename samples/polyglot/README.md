# polyglot (sample)

One tiny program per language, used by CODEMAP adapter tests. Nothing here is compiled or run.
Files reference each other where the language allows it:

| folder | link |
|---|---|
| `c/` | `main.c` does `#include "util.h"`; `util.c` implements it |
| `cpp/` | `main.cpp` includes `shape.hpp`; `Circle : public Shape` |
| `csharp/` | `Program.cs` uses namespace `Polyglot.Models` from `Models.cs` |
| `go/` | `go.mod` declares `example.com/polyglot`; `main.go` imports `example.com/polyglot/greet` |
| `rust/` | `src/main.rs` declares `mod util;` and `use crate::util::Greeter;` |
| `php/` | `index.php` uses `require_once __DIR__ . '/src/User.php'` |
| `ruby/` | `app.rb` uses `require_relative "shop/cart"` |
| `kotlin/` | `Main.kt` imports `polyglot.util.Greeter` from `Util.kt` |
