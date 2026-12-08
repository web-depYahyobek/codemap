# web-app (sample)

A tiny TypeScript + JavaScript front end used by CODEMAP tests. Never built or run.

- `package.json` has `"main": "src/index.ts"` and depends on `react` (an external import).
- `src/index.ts` imports `./components`, which resolves to `src/components/index.ts`.
- `src/store/cart.ts` has `CartStore extends Store` and implements an interface.
- `src/utils/` holds plain JavaScript using both `import` and `require()`.
