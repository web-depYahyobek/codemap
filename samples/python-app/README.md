# python-app (sample)

A tiny, never-executed shop package used by CODEMAP tests.

- `shop/main.py` is the entry point (`if __name__ == "__main__"`).
- `shop/models/` holds a class hierarchy: `Model` -> `Product` -> `DigitalProduct`.
- `shop/services/cart.py` and `shop/services/pricing.py` import each other (an intentional cycle).
- `shop/legacy.py` is imported by nothing (an intentionally unused module).
- `shop/config.py` contains a FAKE AWS-style key so secret detection has something to find.
- `.gitignore` ignores `ignored_dir/`, which exists here and must not be scanned.
