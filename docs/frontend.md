# INFERX frontend (v1.0.0 Plan C)

React + TypeScript (strict) single-page app in `frontend/`. Status: foundation, Overview dashboard and Model registry implemented; playground, visualizer and benchmark screens arrive in Plan D.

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

## End-to-end test (Node, no browser)

`npm run e2e` (CI job `e2e`) starts the real FastAPI app as a uvicorn process with the **fake model** (`backend/tests/e2e_fake_server.py`, a temporary SQLite file, a dynamic port) and drives the real `HttpInferxApi` against it: load, tokenize, SSE streaming, run detail, benchmarks, exports, delete, 409/429 errors, abort freeing the model, and `model_busy` on unload. It needs `uv` and the backend dependencies (`uv sync` in `backend/`). The timings are synthetic: this test proves the client, the SSE bytes, the mapping and the error paths, not model speed. It does not test browser rendering (that is covered by the component tests and the manual real-model run in `docs/v1.0.0-verification.md`). Browser automation (Playwright) is deliberately not used in v1.0.0.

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

## Folder layout

```text
frontend/src/
  domain/          pure types, formatting and statistics.ts (percentiles; same rules and golden vectors as the backend) (Metric, Provenance, ModelStatus, RunSummary, ApiError, APPROVED_MODEL)
  application/     InferxApi port, ApiProvider/useApi, query hooks (useModelStatus polls every 2 s while visible, useRuns, useRun), benchmark-queries (useBenchmarkJob: start, poll, cancel, re-adopt a running job), useGeneration (streaming lifecycle), LastRunProvider (in memory)
  adapters/http/   HttpInferxApi: snake_case DTOs -> domain types, error envelope parsing, sse.ts (chunk-safe SSE parser)
  adapters/demo/   DemoInferxApi + synthetic fixtures (provenance "demo")
  infrastructure/  loadConfig (the two allowed VITE_ variables)
  presentation/    layout (shell, banners), components (MetricValue, badges, dialog, controls), charts, pages
  app/             composition root (only place adapters are chosen), routes, App
  test/            MSW server, fake API, render helpers
```

## Demo-mode contract

1. Selected only by `VITE_DEMO_MODE=true`. 2. `DemoInferxApi` never touches the network. 3. A persistent "Demo mode — sample data, not measurements" banner appears on every route; every metric shows a `demo` badge; fixtures say in their header that every value is invented. 4. In live mode there is no fallback: a failing backend shows "Backend unreachable" and, on a cold load, a "Could not load runs" error with no table. 5. Load/unload are refused in demo mode.

## Metrics on screen

`MetricValue` is the only component that renders a metric; it always shows a provenance badge (`measured`, `derived`, `demo`). A `null` TPOT/decode TPS (one-token run) renders "n/a (needs ≥ 2 output tokens)", never 0. Metric definitions and the request-start boundary sit under the chart; the chart is `aria-hidden` and the runs table plus a summary sentence are its text alternative.

## Adding a page or an adapter

Page: add a component under `presentation/pages`, a route in `app/routes.tsx` and a nav link in `AppShell` (no dead links). Adapter: implement `InferxApi`, add it to `app/composition.ts` behind an explicit config flag, never as a fallback, and add a port-level test. Presentation must not import adapters (lint enforces it).

## Accessibility notes

Pages are lazy-loaded (React.lazy) behind an `aria-busy` fallback and focus moves to `main` after navigation. Streaming output is `aria-live="off"` while tokens arrive and a separate `role="status"` message announces the end once. Charts are `aria-hidden` with table alternatives. Single-column grids use `grid-cols-1` and scroll containers are `relative` so wide tables never widen the page at 375 px. Skip link and landmarks; `aria-current="page"` on the active nav link; labelled controls; a focus-trapped confirm dialog (Escape cancels, focus returns to the opener); `vitest-axe` checks on every page (loaded, error and demo states). Not verified with a screen reader.

## Resources (v2.0.0 Plan B)

`ResourceSummary` (on `BenchmarkRecord.resources`, `null` = not captured) and `SystemResources` live in the domain (`domain/benchmark.ts`, `domain/resources.ts` with the `formatMb`/`cpuText` formatters). The `InferxApi` port gains `getSystemResources()`; the HTTP mapper tolerates absent, `null` or malformed `resources` as `null`, and the demo adapter serves labelled synthetic values (one demo record is left without resources to show the legacy state). `BenchmarkDetail` renders `ResourceSummaryView`; the Overview page renders `SystemResourcesCard`, whose query (`useSystemResources`) fetches once and on **Refresh** only (no polling, no refetch on focus). Values show a `measured` or `demo` badge; CPU is always worded "% of one core"; GPU is always "not captured".

## Experiments (v2.0.0 Plan D)

`domain/experiment.ts` (types, `validateExperimentRequest`, `SWEEP_TARGET_TOKENS`), ten `InferxApi` methods (`createExperiment` … `exportExperimentReport`), `adapters/http` mappers (`toExperiment*`; a KV estimate is kept only when the API marks it `derived`), `adapters/demo` fixtures (two invented experiments, every value `demo`; mutating calls reject `demo_mode`), `application/experiment-queries.ts` (`useExperiments`, `useExperimentResults`, `useCreateExperiment`, `useDeleteExperiment`, `useExperimentRun`) and the `/experiments` page (`ExperimentForm`, `ExperimentList`, `ExperimentRunPanel`). `useExperimentRun` mirrors `useBenchmarkJob`: single-flight start, 1 s polling only while active and visible, re-adopts a running run through `listActiveExperimentRuns()`, a 404 means "no longer available". The prompt text is passed to the port once and never stored in state, query keys or errors; the form and the run panel clear it the moment it is sent.

## Engine capabilities (v2.1.0)

`domain/engine.ts` holds the capability names, `unsupportedControls` and `capabilityReason` (pure rules, same "used" definition as the backend). `ModelStatus.engine` is `null` when the server does not report one; the mapper turns a missing or malformed `engine` into `null` and a missing or non-boolean flag into `false`. `Field` takes a `disabledReason`: the input is disabled, shows blank and its hint becomes the reason, and the forms send `null` (or `1` for the repetition penalty) for a disabled control, so a value typed before the engine was known is never sent. A server `422 unsupported_capability` renders through the normal error alert with its request ID. Components read engine data only from the model status query; they hold no engine names.

## Observability (v2.2.1)

`domain/observability.ts` holds the types and the pure helpers (`counterTotal`, `histogramFor`, `quantileText`, `errorRate`, `statusBreakdown`, `errorCodeBreakdown`); `quantileText` never shows a number for a null quantile. `adapters/http` maps the snake_case bodies, tolerating missing optional lists and keeping only documented fields. `application/observability-queries.ts` polls every 5 s only when auto-refresh is on and the tab is visible, with `retry: false`. The page is `/observability` (`ObservabilityPage` and `ObservabilityPanels`); it renders every string as text, the failures table shows the request ID in a `code` element, and demo mode shows labelled fixtures with auto-refresh disabled.

## Evaluation (v2.2.0)

`domain/evaluation.ts` holds the types, `validateEvaluationRequest` (exactly one dataset source; a pasted dataset needs name, source and licence), `scoreText` ("—" for a null mean) and the delta/percentile formatters. `adapters/http` maps the snake_case bodies (tolerating missing optional fields) and `application/evaluation-queries.ts` has `useEvaluationJob`, which mirrors `useBenchmarkJob` (single-flight start, 1 s polling, re-adopting a running job, cancel). The request, which may hold dataset text, goes straight to the port: it is never stored in state, refs, query keys or mutation variables, and the form clears the textarea once the server has accepted the job (it stays after a rejection so it can be fixed and resent) (tests assert the text is absent from both query caches, storage and the document). The page is `/evaluation`; sampling controls and Run are gated by engine capabilities like the Benchmark Lab; demo mode shows labelled fixtures and disables Run.


## Theme and motion

`src/index.css` holds the whole theme: CSS variables (`--bg`, `--fg`, `--muted`, `--surface`, `--border`, `--accent`, the status colours) and global rules for the header, navigation, cards (`section`, `div`, `article`, `fieldset`, `form` with the `rounded border` classes), buttons (a gradient for `type="submit"`), form controls and tables, so components keep using the variables and need no per-component styling. The theme is dark only. Every text colour pair is kept at WCAG AA (4.5:1) and control borders and the focus ring at 3:1; `src/presentation/theme.test.tsx` fails if a token change breaks that, or if the `prefers-reduced-motion` rule that stops all animation and transitions is removed. The model state badge exposes `data-state` so the stylesheet can glow or shimmer by state. Motion is decorative only: nothing depends on it to convey information.
