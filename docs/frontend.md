# INFERX frontend (v1.0.0 Plan C)

React + TypeScript (strict) single-page app in `frontend/`. Status: scaffold, API client and tooling (this section is extended as Plan C tasks land).

## Run

```bash
cd frontend && npm ci && npm run dev          # live mode; Vite proxies /v1 and /health to http://127.0.0.1:8000
VITE_DEMO_MODE=true npm run dev               # demo mode: labelled synthetic data, no backend needed
npm run typecheck && npm run lint && npm test && npm run build
```

Node 22 (`frontend/.nvmrc`). The backend has **no CORS configuration**: the browser must reach `/v1` on the same origin. Dev and `preview` use the Vite proxy; production static hosting needs a same-origin reverse proxy (documented, not built).

Environment: only `VITE_DEMO_MODE` and `VITE_API_BASE_URL` (default empty = same origin) are read. Nothing secret ever belongs in a `VITE_*` variable, because they are embedded in the bundle.

## Layers (CLAUDE.md section 10.4), enforced by ESLint `no-restricted-imports`

```mermaid
flowchart TB
  P[presentation: pages, components, charts]
  A[application: InferxApi port, query hooks]
  D[domain: types, formatting]
  AD[adapters: HTTP client, demo client]
  APP[app: composition root, routes]
  P --> A
  A --> D
  AD --> A
  AD --> D
  APP --> P
  APP --> AD
```

- `domain` imports nothing outside `domain`; `application` imports `domain` and `@tanstack/react-query`; `adapters` import `domain` and application ports; `presentation` never imports `adapters`; only `src/app/composition.ts` and `src/main.tsx` choose adapters.
- `dangerouslySetInnerHTML` is banned by lint: every API string is rendered as text.

## Dependencies and licenses

Production dependencies (versions from `package-lock.json`, licenses read from each package's `package.json`):

| Package | Version | License |
|---|---|---|
| react / react-dom | 19.3.1 | MIT |
| react-router-dom | 7.18.7 | MIT |
| @tanstack/react-query | 5.108.4 | MIT |
| recharts | 3.11.2 | MIT |

The full production tree has 49 packages: 36 MIT, 11 ISC, 1 BSD-3-Clause and one compound `MIT AND ISC AND BSD-3-Clause` (`victory-vendor`, bundled d3 modules). Command used: a Python one-off over the non-`dev` entries of `package-lock.json`. No GPL/AGPL/unknown licenses were found; the maintainer should still review.

Tooling notes (decisions): TypeScript is pinned to `~6.0.3` because `typescript-eslint@8.74` supports `<6.1.0`. The lockfile was generated with npm 11.21.3 (`npx npm@11.21.3 install`) because the npm 11.2 on the dev machine crashes resolving vitest 4/5; `npm ci` consumes the lockfile as-is. `vitest-axe` provides the accessibility matcher.
