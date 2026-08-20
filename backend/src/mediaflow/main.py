"""FastAPI application factory.

Configuration is validated, logging is configured and migrations are applied
before the first request is served. A failure in any of those crashes the
boot rather than surfacing later, mid-generation.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from mediaflow import __version__
from mediaflow.agents.samples import seed_fake_provider
from mediaflow.ai.providers.fake import FakeProvider
from mediaflow.ai.registry import build_provider
from mediaflow.api.middleware import CorrelationMiddleware
from mediaflow.api.v1 import api_router
from mediaflow.core.config import Settings, get_settings
from mediaflow.core.errors import ErrorCode, MediaFlowError
from mediaflow.core.logging import configure_logging, get_correlation_id, get_logger
from mediaflow.db.migrate import run_migrations
from mediaflow.db.session import Database
from mediaflow.jobs.worker import JobWorker

logger = get_logger(__name__)


def _envelope(
    code: ErrorCode, message: str, *, retryable: bool, details: object | None = None
) -> dict[str, object]:
    return {
        "error": {
            "code": code.value,
            "message": message,
            "retryable": retryable,
            "correlation_id": get_correlation_id(),
            "details": details,
        }
    }


def register_exception_handlers(app: FastAPI) -> None:
    """One structured envelope for every failure. No traceback ever escapes."""

    @app.exception_handler(MediaFlowError)
    async def handle_mediaflow_error(_request: Request, exc: MediaFlowError) -> JSONResponse:
        logger.warning(
            "error.handled", code=exc.code.value, message=exc.message, retryable=exc.retryable
        )
        return JSONResponse(
            status_code=exc.status_code, content=exc.to_payload(get_correlation_id())
        )

    @app.exception_handler(RequestValidationError)
    async def handle_request_validation(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        # Pydantic attaches the raw input, which may be bytes. It is neither
        # JSON-serialisable nor something to echo back, so only the
        # actionable fields are reported.
        errors = [
            {
                "type": error.get("type"),
                "location": [str(part) for part in error.get("loc", ())],
                "message": error.get("msg"),
            }
            for error in exc.errors()
        ]
        return JSONResponse(
            status_code=400,
            content=_envelope(
                ErrorCode.VALIDATION_ERROR,
                "Request validation failed.",
                retryable=False,
                details={"errors": errors},
            ),
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(
        _request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        code = ErrorCode.NOT_FOUND if exc.status_code == 404 else ErrorCode.INTERNAL_ERROR
        return JSONResponse(
            status_code=exc.status_code,
            content=_envelope(code, str(exc.detail), retryable=False),
        )

    @app.exception_handler(Exception)
    async def handle_unexpected(_request: Request, exc: Exception) -> JSONResponse:
        # An unexpected exception is a bug. It is logged in full and reported
        # to the client without detail.
        logger.exception("error.unhandled", error_type=type(exc).__name__)
        return JSONResponse(
            status_code=500,
            content=_envelope(
                ErrorCode.INTERNAL_ERROR,
                "An internal error occurred. Check the backend logs using the correlation id.",
                retryable=False,
            ),
        )


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings: Settings = app.state.settings
    logger.info(
        "app.starting",
        version=__version__,
        app_env=settings.app_env,
        ai_provider=settings.ai_provider,
    )

    await run_migrations()

    database = Database.from_settings(settings)
    await database.check()
    app.state.database = database

    # Built once, injected everywhere. No agent constructs a provider.
    provider = build_provider(settings)
    if isinstance(provider, FakeProvider):
        # Offline mode is only useful if it actually produces output.
        seed_fake_provider(provider)
    app.state.ai_provider = provider

    # The worker runs in-process by default: package generation is async
    # without a broker. WORKER_MODE=separate leaves it to its own entrypoint.
    worker = JobWorker(database, settings, provider)
    app.state.job_worker = worker
    if settings.worker_mode == "inprocess":
        worker.start()

    logger.info(
        "app.ready",
        host=settings.api_host,
        port=settings.api_port,
        ai_provider=provider.name,
        worker_mode=settings.worker_mode,
    )

    try:
        yield
    finally:
        await worker.stop()
        await provider.close()
        await database.dispose()
        logger.info("app.stopped")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings)

    app = FastAPI(
        title="MediaFlow AI",
        version=__version__,
        description="Private content intelligence and production backend.",
        lifespan=lifespan,
        docs_url="/docs",
        openapi_url="/openapi.json",
    )
    app.state.settings = settings

    app.add_middleware(CorrelationMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-Id"],
    )

    register_exception_handlers(app)
    app.include_router(api_router)
    return app


app = create_app()

__all__ = ["app", "create_app"]
