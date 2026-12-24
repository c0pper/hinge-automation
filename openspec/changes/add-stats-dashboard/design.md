# Design

## Context

See `proposal.md` for motivation and `specs/run-stats-dashboard/spec.md` for
behavior. The repository is currently a Python CLI with no dependency manifest
and no frontend; `hinge_auto/audit_log.py` writes the JSONL schema that the
dashboard reads. Skills and `scripts/` are excluded from the core package's
runtime concerns. Live runs may be appending a log while the dashboard reads
it, and artifacts contain personal data, so read-only operation and local-only
serving are hard constraints.

## Goals / Non-Goals

**Goals:**
- Keep stats parsing and aggregation pure Python stdlib, independent of
  FastAPI and the frontend, so it is easy to test and could later power a CLI.
- Add the web stack as optional dependencies managed with `uv`, without
  changing how the existing CLI is installed or run.
- Reflect new, in-progress, and completed runs automatically without backend
  restarts and without adding hooks to the live runner.
- Keep the dashboard simple: one FastAPI process serving both `/api` and the
  built Vite React bundle.

**Non-Goals:**
- No live control of runs, no starting/stopping the emulator, and no edits to
  audit log files or the runner.
- No parsing of unstructured `artifacts/timer/*.log`, debug traces, screenshots,
  or model-cache contents in the first version.
- No authentication/multi-user support or remote exposure; the service is
  local-only by default.
- No database; artifacts are the source of truth and are reparsed as needed.

## Decisions

### Pure-Python scanner plus optional FastAPI layer

Create a stdlib-only `hinge_auto/stats.py` that discovers files, parses
records, derives durations/status, and produces aggregate and per-run dicts or
dataclasses. Put FastAPI/Pydantic models, route handlers, and static serving in
a separate web module (e.g. `hinge_auto/web/app.py`). Pydantic response models
validate the API contract while the scanner stays reusable and framework-free.

Alternative: parse inside FastAPI handlers. Rejected because it couples core
data logic to optional web dependencies and makes CLI reuse/tests heavier.

### Dependency management with uv optional extra

Add a `pyproject.toml` with no base dependencies and an optional `web` extra
containing `fastapi`, `uvicorn[standard]`, and `httpx` (for FastAPI
`TestClient`). Install with `uv sync --extra web` and run with
`uv run --extra web uvicorn ...`; existing `python3 -m hinge_auto` usage remains
unchanged. Keep the Vite project in `web/` with its own `package.json`.

Alternative: requirement file with pip. Rejected per project preference for
`uv`; an optional extra also keeps the core CLI dependency-free.

### Stat-based cache invalidation on every request

On each `/api/stats`, `/api/runs`, or detail request, glob
`artifacts_dir/run-*.jsonl` and compare `(path, mtime_ns, size)` to cached
parsed file results; parse only new/changed files and drop deleted ones. Cache
is process-local and protected by a simple lock. This is cheap for tens to
hundreds of small logs and automatically picks up appends to an active log.
Return a `generated_at` timestamp in responses.

Alternative: in-memory parse once at startup. Rejected because it misses new
runs and requires a restart. Alternative: file watcher (`watchfiles`). Rejected
as an extra dependency and because polling on request is simpler and robust.

### Run identity, timing, and summary reconciliation

Derive `run_id` from the `run-<timestamp>` filename stem and parse its local
timestamp as start time. Stop time comes from the `screenshot_path` filename
timestamp (`stop-<reason>-<timestamp>.png`) when present; in-progress runs use
the current time. Completed runs are those with a `run` record; otherwise logs
with records (or a fresh file) are marked in progress. Per-profile aggregates
come from `profile` records; final `run` summary counts are stored alongside so
the UI can surface discrepancies instead of picking one silently. Ignore
duplicate or out-of-order sequence weirdness by sorting on sequence and not
assuming contiguity.

### FastAPI serving API and static SPA

Mount JSON routes under `/api`. Serve `web/dist` via FastAPI static files with
an SPA fallback for non-`/api` paths. If `web/dist` is missing, return a clear
404/503-style message for UI routes while `/api/*` and `/docs` still work. In
development, Vite runs on `:5173` and proxies `/api` to `:8000`, avoiding CORS
configuration. Default Uvicorn host is `127.0.0.1`; document that explicitly.

### Frontend refresh via polling

Use React + Vite (TypeScript optional; plain JavaScript keeps setup minimal).
Fetch stats on mount, on window focus, and every 5 seconds while the tab is
visible; pause polling when hidden. This updates live runs as records flush
and completed runs after the final record. Use lightweight CSS/SVG bars or
Recharts for charts; avoid a heavy UI framework. Enable `?redact=1` (toggle in
UI) on requests so names/openers can be hidden client-side request-level.

### Redaction server-side

Accept a `redact=true` query parameter on stats, run list, and run detail
endpoints. When set, replace profile names with placeholders/sequence labels
and omit or mask opener text in profile records; keep vitals, counts, prompt
topics, and breakdowns intact. Redaction is applied after aggregation so totals
stay correct. CSV/export is out of scope.

### Testing

Unit-test `hinge_auto/stats.py` with fixture JSONL files in `tmp_path` covering
valid, partial/in-progress, malformed-line, missing-directory, duplicate-run,
and redaction cases, plus cache invalidation after append/new file. Test the
FastAPI app with `TestClient` for endpoint statuses, 404 unknown run, redaction,
and health. Frontend build verification is `npm run build`; no browser E2E
suite in the first iteration.

## Risks / Trade-offs

- [Personal data exposure through logs/API] → bind to localhost by default,
  document local-only use, support redaction, never commit `artifacts/` or
  generated stats files.
- [Partially written JSONL line read mid-flush] → skip malformed lines per
  record and rely on size/mtime invalidation to reparse once complete.
- [Stale cached parse when a file changes without size/mtime change] →
  negligible in practice for live writes; size/mtime_ns is sufficient.
- [Run summary counts disagree with profile records] → preserve both in API and
  label/derive aggregates from profile records deliberately.
- [Missing Node build output] → serve clear frontend-unavailable message; keep
  API operational and document `npm install && npm run build`.
- [Adding pyproject could alter existing invocation] → keep base dependencies
  empty and verify existing tests still pass via `python3 -m pytest` and
  `uv run pytest` where available.

## Migration Plan

Additive only: introduce `pyproject.toml`, stats scanner, FastAPI app, frontend
project, tests, and README usage/privacy notes. No migration of existing logs
or config is needed; rollback is deleting the new web files/dependencies and
reverting README edits. Existing CLI behavior remains unchanged.
