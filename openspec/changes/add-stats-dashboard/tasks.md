# Tasks

## 1. Python project and optional web dependencies

- [x] 1.1 Add `pyproject.toml` with `uv` metadata, no base dependencies, and an optional `web` extra containing `fastapi`, `uvicorn[standard]`, and `httpx`; verify `uv sync --extra web` succeeds and document usage in the README web-dashboard section.
- [x] 1.2 Verify existing tests still run in the project environment (for example `uv run pytest` or `python3 -m pytest`) and that normal CLI invocation needs no web packages.

## 2. Artifact stats scanner

- [x] 2.1 Implement a stdlib-only stats module that discovers `run-*.jsonl` files in an artifacts directory, parses profile/run records, skips malformed or partial lines, and returns empty stats for missing directories; verify with unit tests covering valid, malformed, partial, unrelated-file, and missing-directory cases.
- [x] 2.2 Add run metadata derivation: run ID from filename, start/stop timestamps, duration (live elapsed for in-progress runs), completed vs in-progress state, and per-run profiles sorted by sequence; verify with tests for completed, in-progress, and mismatched summary/record fixtures.
- [x] 2.3 Add aggregate metrics: run counts, likes sent, profiles processed, status and stop-reason breakdowns, qualification verdict counts, selected prompt kinds, extraction completeness, average scrolls, and preserved run-summary counts; verify aggregate test expectations against fixture logs.
- [x] 2.4 Add mtime/size-keyed per-file parsing cache that reparses changed/appended files and drops deleted files on each scan; verify cache unit tests cover no-change reuse, append invalidation, new file, and deletion.
- [x] 2.5 Add redaction support that masks profile names and omits or masks opener text while preserving counts; verify redaction unit tests for stats and per-run detail.

## 3. FastAPI service

- [x] 3.1 Add the FastAPI app exposing `GET /api/health`, `GET /api/stats`, `GET /api/runs`, and `GET /api/runs/{run_id}` with Pydantic response models backed by the stats scanner; verify API tests for success responses, empty artifacts, and unknown-run 404.
- [x] 3.2 Add `redact` query-parameter handling to stats/run endpoints and verify API tests confirm names/openers are redacted while aggregate counts remain unchanged.
- [x] 3.3 Serve the built React frontend from `web/dist` with SPA fallback for non-API routes while keeping `/api/*` and `/docs` working; verify API tests cover present build output and a clear error when `web/dist` is missing.
- [x] 3.4 Add/document the local run command (`uvicorn` bound to `127.0.0.1` by default) and Vite dev proxy workflow in the README; verify the documented API command starts and returns health/stats JSON.

## 4. React dashboard

- [x] 4.1 Scaffold the `web/` Vite + React app with a `/api` dev proxy and build scripts; verify `npm install` and `npm run build` produce `web/dist`.
- [x] 4.2 Implement the dashboard overview with summary cards, run history showing state/stop reason/duration, and breakdowns for verdicts, profile outcomes, prompt kinds, qualification, and extraction; verify against fixture/current artifacts in the browser or with a successful build and API payload check.
- [x] 4.3 Add loading, empty, error, and frontend-unavailable states; verify the empty artifacts case renders an empty state without runtime errors.
- [x] 4.4 Add automatic polling while the tab is visible, refresh on focus, and pause when hidden; verify a newly added or appended run appears without reloading the page.
- [x] 4.5 Add per-run detail navigation showing profile records and a redaction toggle that requests and displays masked names/openers; verify selecting a run loads its detail and the toggle changes displayed data.

## 5. Integration and documentation

- [x] 5.1 Document dashboard startup (`uv sync --extra web`, frontend build, `uv run uvicorn ...`), artifact refresh behavior, and local-only privacy constraints in the README; verify every documented command and path matches the implementation.
- [x] 5.2 Run the full Python test suite plus `openspec validate add-stats-dashboard` and the frontend production build; verify all pass.
