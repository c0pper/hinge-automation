"""FastAPI app exposing local stats over live-run audit artifacts."""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, JSONResponse

from hinge_auto.profile_browser import (
    DEFAULT_LIMIT,
    ProfileBrowser,
    ProfileQueryError,
)
from hinge_auto.stats import (
    RunDeleteFailure,
    RunInProgressError,
    RunNotFoundError,
    StatsScanner,
    redact_run,
    resolve_profile_photo,
)
from hinge_auto.vitals import SenderContext, sender_context_from_config
from hinge_auto.web.auth import (
    INSECURE_SESSION_COOKIE_NAME,
    SESSION_COOKIE_NAME,
    SESSION_TTL_SECONDS,
    DashboardAuthConfig,
    LoginThrottle,
    client_ip,
    create_session_token,
    is_allowed_origin,
    is_secure_request,
    resolve_auth_config,
    session_cookie_settings,
    validate_session_token,
    verify_password,
)
from hinge_auto.web.models import (
    HealthResponse,
    LoginRequest,
    ProfileDetailResponse,
    ProfileListResponse,
    RunDetail,
    RunListResponse,
    SessionResponse,
    StatsResponse,
)

_OPEN_API_PATHS = frozenset(
    {"/api/health", "/api/login", "/api/logout", "/api/session"}
)
_STATE_CHANGING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})

_REPO_ROOT = Path(__file__).resolve().parents[2]
_FRONTEND_MISSING_DETAIL = (
    "Frontend build not found. Run `cd web && npm install && npm run build` "
    "to build the dashboard."
)


def _with_profile_photo_urls(
    run: dict, artifacts_dir: str | Path
) -> dict:
    enriched = dict(run)
    run_id = enriched.get("run_id", "")
    profiles: list[dict] = []
    for profile in enriched.get("profiles", []):
        entry = dict(profile)
        photo = entry.pop("photo", None)
        resolved = resolve_profile_photo(artifacts_dir, photo)
        sequence = entry.get("sequence")
        if resolved is not None and isinstance(sequence, int):
            encoded_run_id = quote(str(run_id), safe="")
            entry["photo_url"] = (
                f"/api/runs/{encoded_run_id}/profiles/{sequence}/photo"
            )
        else:
            entry["photo_url"] = None
        profiles.append(entry)
    enriched["profiles"] = profiles
    return enriched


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
    allow_delete: bool | None = None,
    auth_config: DashboardAuthConfig | None = None,
) -> FastAPI:
    if artifacts_dir is None:
        artifacts_dir = os.environ.get("HINGE_ARTIFACTS_DIR", "artifacts")
    if dist_dir is None:
        dist_dir = os.environ.get("HINGE_WEB_DIST_DIR", str(_REPO_ROOT / "web" / "dist"))
    if allow_delete is None:
        allow_delete = os.environ.get("HINGE_ALLOW_RUN_DELETE") == "1"
    delete_enabled = bool(allow_delete)
    if auth_config is None:
        auth_config = resolve_auth_config()
    throttle = LoginThrottle()

    scanner = StatsScanner(artifacts_dir)
    browser = ProfileBrowser(scanner)
    dist_path = Path(dist_dir)
    index_path = dist_path / "index.html"

    app = FastAPI(title="Hinge Run Stats", version="0.1.0")

    def session_token(request: Request) -> str | None:
        token = request.cookies.get(SESSION_COOKIE_NAME)
        if token is None and auth_config.allow_http:
            token = request.cookies.get(INSECURE_SESSION_COOKIE_NAME)
        return token

    @app.middleware("http")
    async def auth_gate(request: Request, call_next):
        path = request.url.path
        if path == "/api" or path.startswith("/api/"):
            if request.method.upper() in _STATE_CHANGING_METHODS:
                if not is_allowed_origin(
                    request.headers.get("origin"),
                    request.headers.get("host"),
                ):
                    return JSONResponse(
                        status_code=403,
                        content={"detail": "Cross-origin request rejected"},
                    )
            if path not in _OPEN_API_PATHS:
                token = session_token(request)
                if not validate_session_token(token, auth_config.secret):
                    return JSONResponse(
                        status_code=401,
                        content={"detail": "Authentication required"},
                    )
        return await call_next(request)

    @app.get("/api/health", response_model=HealthResponse)
    def health() -> HealthResponse:
        return HealthResponse(status="ok")

    @app.get("/api/session", response_model=SessionResponse)
    def session(request: Request) -> SessionResponse:
        authenticated = auth_config.configured and validate_session_token(
            session_token(request), auth_config.secret
        )
        return SessionResponse(
            authenticated=authenticated,
            configured=auth_config.configured,
            missing=list(auth_config.missing),
        )

    @app.post("/api/login", response_model=SessionResponse)
    def login(
        payload: LoginRequest, request: Request, response: Response
    ) -> SessionResponse:
        ip = client_ip(
            request.headers,
            request.client.host if request.client else None,
        )
        retry_after = throttle.retry_after(ip)
        if retry_after is not None:
            raise HTTPException(
                status_code=429,
                detail="Too many failed login attempts",
                headers={"Retry-After": str(retry_after)},
            )
        if not auth_config.configured or not verify_password(
            payload.password, auth_config.password
        ):
            throttle.record_failure(ip)
            raise HTTPException(status_code=401, detail="Incorrect password")
        throttle.reset(ip)
        token = create_session_token(auth_config.secret)
        cookie_name, cookie_secure = session_cookie_settings(
            secure=is_secure_request(
                request.headers, request.url.scheme
            ),
            allow_http=auth_config.allow_http,
        )
        response.set_cookie(
            key=cookie_name,
            value=token,
            max_age=SESSION_TTL_SECONDS,
            path="/",
            secure=cookie_secure,
            httponly=True,
            samesite="lax",
        )
        return SessionResponse(
            authenticated=True, configured=True, missing=[]
        )

    @app.post("/api/logout", status_code=204, response_class=Response)
    def logout() -> Response:
        response = Response(status_code=204)
        response.delete_cookie(
            SESSION_COOKIE_NAME,
            path="/",
            secure=True,
            httponly=True,
            samesite="lax",
        )
        response.delete_cookie(
            INSECURE_SESSION_COOKIE_NAME,
            path="/",
            secure=False,
            httponly=True,
            samesite="lax",
        )
        return response

    @app.get("/api/stats", response_model=StatsResponse)
    def stats(redact: bool = Query(default=False)) -> StatsResponse:
        payload = scanner.get_stats(
            sender=_load_sender_context(),
            redact=redact,
        )
        payload["delete_enabled"] = delete_enabled
        return StatsResponse.model_validate(payload)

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
        run = _with_profile_photo_urls(run, scanner.artifacts_dir)
        return RunDetail.model_validate(run)

    @app.delete(
        "/api/runs/{run_id}",
        status_code=204,
        response_class=Response,
    )
    def delete_run(run_id: str) -> Response:
        if not delete_enabled:
            raise HTTPException(
                status_code=403,
                detail=(
                    "Run deletion is disabled. Set HINGE_ALLOW_RUN_DELETE=1 "
                    "to enable it."
                ),
            )
        try:
            scanner.delete_run(run_id)
        except RunNotFoundError:
            raise HTTPException(status_code=404, detail="Run not found") from None
        except RunInProgressError:
            raise HTTPException(
                status_code=409,
                detail="Run is in progress and cannot be deleted",
            ) from None
        except RunDeleteFailure as exc:
            raise HTTPException(
                status_code=500,
                detail=f"Unable to delete run artifacts: {exc}",
            ) from None
        return Response(status_code=204)

    @app.get("/api/runs/{run_id}/profiles/{sequence}/photo")
    def profile_photo(run_id: str, sequence: int) -> FileResponse:
        run = scanner.get_run(run_id)
        if run is None:
            raise HTTPException(status_code=404, detail="Profile photo not found")
        profile = next(
            (
                item
                for item in run.get("profiles", [])
                if item.get("sequence") == sequence
            ),
            None,
        )
        if profile is None:
            raise HTTPException(status_code=404, detail="Profile photo not found")
        resolved = resolve_profile_photo(
            scanner.artifacts_dir, profile.get("photo")
        )
        if resolved is None:
            raise HTTPException(status_code=404, detail="Profile photo not found")
        return FileResponse(resolved, media_type="image/png")

    @app.get("/api/profiles", response_model=ProfileListResponse)
    def profiles(
        sort: str = Query(default="recent"),
        vital: str | None = Query(default=None),
        direction: str | None = Query(default=None, alias="dir"),
        q: str | None = Query(default=None),
        run_id: str | None = Query(default=None),
        status: str | None = Query(default=None),
        verdict: str | None = Query(default=None),
        compatibility_verdict: str | None = Query(default=None),
        compatibility_source: str | None = Query(default=None),
        gender: str | None = Query(default=None),
        min_age: int | None = Query(default=None),
        max_age: int | None = Query(default=None),
        extraction: str | None = Query(default=None),
        vital_filter: str | None = Query(default=None),
        vital_value: str | None = Query(default=None),
        limit: int = Query(default=DEFAULT_LIMIT),
        cursor: str | None = Query(default=None),
        redact: bool = Query(default=False),
    ) -> ProfileListResponse:
        try:
            data = browser.list_profiles(
                sort=sort,
                vital=vital,
                direction=direction,
                q=q,
                run_id=run_id,
                status=status,
                verdict=verdict,
                compatibility_verdict=compatibility_verdict,
                compatibility_source=compatibility_source,
                gender=gender,
                min_age=min_age,
                max_age=max_age,
                extraction=extraction,
                vital_filter=vital_filter,
                vital_value=vital_value,
                limit=limit,
                cursor=cursor,
                redact=redact,
            )
        except ProfileQueryError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None
        return ProfileListResponse.model_validate(data)

    @app.get(
        "/api/profiles/{run_id}/{sequence}",
        response_model=ProfileDetailResponse,
    )
    def profile_detail(
        run_id: str, sequence: int, redact: bool = Query(default=False)
    ) -> ProfileDetailResponse:
        data = browser.get_profile(run_id, sequence, redact=redact)
        if data is None:
            raise HTTPException(status_code=404, detail="Profile not found")
        return ProfileDetailResponse.model_validate(data)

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
