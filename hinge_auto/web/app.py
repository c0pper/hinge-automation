"""FastAPI app exposing local stats over live-run audit artifacts."""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse

from hinge_auto.stats import StatsScanner, redact_run
from hinge_auto.vitals import SenderContext, sender_context_from_config
from hinge_auto.web.models import (
    HealthResponse,
    RunDetail,
    RunListResponse,
    StatsResponse,
)

_REPO_ROOT = Path(__file__).resolve().parents[2]
_FRONTEND_MISSING_DETAIL = (
    "Frontend build not found. Run `cd web && npm install && npm run build` "
    "to build the dashboard."
)


def _load_sender_context() -> SenderContext | None:
    path = Path(os.environ.get("HINGE_CONFIG", "config.json"))
    try:
        with path.open("r", encoding="utf-8") as handle:
            config = json.load(handle)
    except (OSError, ValueError):
        return None
    return sender_context_from_config(config)


def create_app(
    *,
    artifacts_dir: str | Path | None = None,
    dist_dir: str | Path | None = None,
) -> FastAPI:
    if artifacts_dir is None:
        artifacts_dir = os.environ.get("HINGE_ARTIFACTS_DIR", "artifacts")
    if dist_dir is None:
        dist_dir = os.environ.get("HINGE_WEB_DIST_DIR", str(_REPO_ROOT / "web" / "dist"))

    scanner = StatsScanner(artifacts_dir)
    dist_path = Path(dist_dir)
    index_path = dist_path / "index.html"

    app = FastAPI(title="Hinge Run Stats", version="0.1.0")

    @app.get("/api/health", response_model=HealthResponse)
    def health() -> HealthResponse:
        return HealthResponse(status="ok")

    @app.get("/api/stats", response_model=StatsResponse)
    def stats(redact: bool = Query(default=False)) -> StatsResponse:
        return StatsResponse.model_validate(
            scanner.get_stats(
                sender=_load_sender_context(),
                redact=redact,
            )
        )

    @app.get("/api/runs", response_model=RunListResponse)
    def runs(redact: bool = Query(default=False)) -> RunListResponse:
        del redact  # Run summaries contain no profile names or openers.
        return RunListResponse(
            generated_at=datetime.now().isoformat(timespec="seconds"),
            runs=scanner.list_runs(),
        )

    @app.get("/api/runs/{run_id}", response_model=RunDetail)
    def run_detail(
        run_id: str, redact: bool = Query(default=False)
    ) -> RunDetail:
        run = scanner.get_run(run_id)
        if run is None:
            raise HTTPException(status_code=404, detail="Run not found")
        if redact:
            run = redact_run(run)
        return RunDetail.model_validate(run)

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_spa(full_path: str) -> FileResponse:
        if full_path == "api" or full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not Found")
        if not index_path.is_file():
            raise HTTPException(status_code=503, detail=_FRONTEND_MISSING_DETAIL)
        if full_path:
            root = dist_path.resolve()
            candidate = (dist_path / full_path).resolve()
            if candidate.is_relative_to(root) and candidate.is_file():
                return FileResponse(candidate)
        return FileResponse(index_path)

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        app,
        host=os.environ.get("HINGE_WEB_HOST", "127.0.0.1"),
        port=int(os.environ.get("HINGE_WEB_PORT", "8000")),
    )
