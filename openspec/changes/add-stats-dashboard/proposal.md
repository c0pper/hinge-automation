# Proposal

## Why

Live runs already write structured JSONL audit logs under `artifacts/`, but
there is no way to see aggregate outcomes across runs without inspecting raw
files by hand. A small local dashboard would make run health, likes sent,
stop reasons, qualification results, prompt choices, and extraction quality
visible at a glance while a run is in progress and after it completes.

## What Changes

- Add a pure-Python artifact stats scanner that reads `run-*.jsonl` logs,
  tolerates partial/malformed records, derives per-run duration and live state
  (profile records without a final run record), and produces aggregate and
  per-run summaries.
- Add an optional FastAPI web application, managed with `uv`, that exposes
  `GET /api/health`, `GET /api/stats`, `GET /api/runs`, and
  `GET /api/runs/{run_id}`, and serves the built React SPA from `web/dist`.
- Add a Vite + React frontend with summary cards, run history, stop-reason and
  outcome breakdowns, prompt/qualification/extraction stats, and a per-run
  detail view.
- Refresh stats automatically: the FastAPI backend revalidates the artifacts
  directory on each request using file mtime/size (no restart required), and
  the React app polls while visible so new, in-progress, and completed runs
  update without manual reload.
- Keep the dashboard local-only by default: bind to `127.0.0.1`, never commit
  generated stats or `artifacts/`, and support redacting profile names and
  opener text in API responses for detail views.
- Keep core CLI runtime dependency-free: FastAPI/Uvicorn/httpx live in an
  optional `web` dependency group in `pyproject.toml`, managed with `uv`.
- Add Python tests for the stats scanner and API; no changes to the live-run
  runner or its JSONL schema are required.

## Capabilities

### New Capabilities

- `run-stats-dashboard`: Local stats aggregation and dashboard over live-run
  JSONL audit logs, covering artifact scanning and live-run detection,
  aggregate/per-run metrics, FastAPI endpoints, automatic refresh, local-only
  operation and redaction, and serving the React frontend.

### Modified Capabilities

None.

## Impact

- New code: a stats module under `hinge_auto/` and a web app under
  `hinge_auto/web/` or equivalent, plus a `web/` Vite React project.
- New optional dependencies (`fastapi`, `uvicorn[standard]`, `httpx` for
  tests) declared in `pyproject.toml` and installed with
  `uv sync --extra web`; existing CLI usage remains stdlib-only.
- New tests and documentation for local usage and privacy constraints.
- No runner behavior, config keys, audit log format, or device interactions
  change. Artifact logs may be read concurrently while a run is still writing.
