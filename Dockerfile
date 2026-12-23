# syntax=docker/dockerfile:1
# sika_x7 production image — small footprint for 512 MB containers
# (Railway Free / Render Free). See docs/DEPLOY.md for deployment steps.
#
# Base matches pyproject.toml `requires-python = ">=3.12"`.
# Dev deps (playwright, pytest, pytest-playwright, ruff, bandit, pip-audit)
# live in the `dev` dependency group and are excluded via `--no-dev`.

FROM python:3.12-slim AS builder

COPY --from=ghcr.io/astral-sh/uv:0.13.9 /uv /uvx /bin/

ENV UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv

WORKDIR /app

# Dependency layer (cached until pyproject.toml / uv.lock change).
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project

# Application source, including the committed prebuilt frontend assets:
#   src/sika_x7_agent/api/static/sika_x7_ui.html
#   src/sika_x7_agent/api/static/built/{app.js,app.css,fonts/*}
COPY src ./src
RUN test -f src/sika_x7_agent/api/static/sika_x7_ui.html \
 && test -f src/sika_x7_agent/api/static/built/app.js \
 && test -f src/sika_x7_agent/api/static/built/app.css \
 && uv sync --frozen --no-dev --no-editable

# --- runtime ---------------------------------------------------------------
FROM python:3.12-slim AS runtime

# All state defaults to /data so a single mounted volume persists SQLite DBs,
# the PQC keyring and the generated API key across restarts. Every path stays
# overridable from the platform environment (Railway/Render env vars win).
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    PORT=8060 \
    SIKA_TLS_TERMINATED=1 \
    SIKA_DATA_DIR=/data \
    SIKA_DB=/data/sika_x7.db \
    SIKA_PQC_KEY_PATH=/data/pqc/keyring.pqc.json \
    CATALYST_DB_PATH=/data/catalyst_cache.sqlite \
    WAKE_JOURNAL_DB_PATH=/data/wake_journal.sqlite \
    SIKA_VIDEO_DB=/data/video_pulse.db \
    SIKA_TA_BOOKING_DB=/data/ta_bookings.db \
    SIKA_KEY_FILE=/data/api_key

RUN useradd --system --uid 10001 --create-home --shell /usr/sbin/nologin app \
 && mkdir -p /data \
 && chown app:app /data

COPY --from=builder /opt/venv /opt/venv

USER app
WORKDIR /home/app
EXPOSE 8060

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/healthz' % os.environ.get('PORT', '8060'), timeout=4)"]

# `sika-x7 serve` refuses non-loopback binds without --allow-public, and refuses
# plaintext non-loopback unless TLS is terminated upstream (SIKA_TLS_TERMINATED=1
# is set above for Railway/Render edge TLS). Flags verified against
# `sika-x7 serve --help`: --host, --port, --allow-public, --insecure-public.
CMD ["sh", "-c", "exec sika-x7 serve --host 0.0.0.0 --port ${PORT:-8060} --allow-public"]
