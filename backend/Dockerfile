# MediaFlow AI backend.
#
# Layout matters here. The application derives two paths from __file__:
#
#   core/config.py    REPO_ROOT    = parents[4]  ->  /app
#   db/migrate.py     BACKEND_ROOT = parents[3]  ->  /app/backend
#
# So the source lives at /app/backend, which makes the default DATABASE_URL
# ("sqlite+aiosqlite:///./data/mediaflow.db") resolve to /app/data/mediaflow.db
# — exactly where compose mounts ./data.
#
# The install is editable on purpose: a regular install relocates the package
# into site-packages, which breaks both path computations above and leaves
# Alembic unable to find alembic.ini.

FROM python:3.14-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_ROOT_USER_ACTION=ignore

WORKDIR /app/backend

# Dependencies resolve from pyproject.toml against a stub package, so this
# layer is cached and a source-only change does not reinstall anything.
COPY pyproject.toml ./
RUN mkdir -p src/mediaflow \
    && touch src/mediaflow/__init__.py \
    && pip install -e .

# Real source. The editable install already points at this directory.
COPY src ./src
COPY alembic ./alembic
COPY alembic.ini ./

# Non-root. UID 1000 commonly matches the host user, which keeps the
# bind-mounted ./data writable on Linux; Docker Desktop is permissive already.
RUN useradd --create-home --uid 1000 app \
    && mkdir -p /app/data \
    && chown -R app:app /app
USER app

EXPOSE 8000

# python:slim ships no curl, so the check uses the interpreter already here.
HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=3 \
    CMD python -c "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health', timeout=4).status == 200 else 1)"

# Bind 0.0.0.0 rather than the configured 127.0.0.1: nginx connects from
# another container, so loopback would be unreachable.
#
# One worker by design. SQLite takes a single writer, and WORKER_MODE=inprocess
# runs the job worker inside this process — a second worker would contend for
# both.
#
# Migrations run in the application lifespan, so there is no separate step.
CMD ["uvicorn", "mediaflow.main:app", \
     "--host", "0.0.0.0", \
     "--port", "8000", \
     "--workers", "1", \
     "--proxy-headers", \
     "--forwarded-allow-ips", "*"]
