# syntax=docker/dockerfile:1

FROM node:24-alpine AS frontend
WORKDIR /build/web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy \
    HINGE_ARTIFACTS_DIR=/artifacts \
    HINGE_WEB_DIST_DIR=/app/web/dist

WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --extra web

COPY hinge_auto ./hinge_auto
COPY --from=frontend /build/web/dist ./web/dist

RUN useradd --create-home --uid 10001 --shell /usr/sbin/nologin dashboard \
    && chown -R dashboard:dashboard /app
USER dashboard

EXPOSE 8000
CMD ["/app/.venv/bin/uvicorn", "hinge_auto.web.app:app", \
     "--host", "0.0.0.0", "--port", "8000"]
