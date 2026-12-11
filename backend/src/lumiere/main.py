import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Response
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException

from lumiere.adapters.inbound.http.deps import HttpServices
from lumiere.adapters.inbound.http.errors import (
    FailureBoundary,
    http_failure,
    validation_failure,
)
from lumiere.adapters.inbound.http.frontend import mount_frontend
from lumiere.adapters.inbound.http.routers.v1.following import following_router
from lumiere.adapters.inbound.http.routers.v1.guest_session import session_router
from lumiere.adapters.inbound.http.routers.v1.movies import movies_router
from lumiere.adapters.inbound.http.routers.v1.people import people_router
from lumiere.adapters.inbound.http.routers.v1.profile import profile_router
from lumiere.adapters.inbound.http.routers.v1.timeline import timeline_router
from lumiere.adapters.inbound.http.routers.v1.watchlist import watchlist_router


def create_app(
    services: HttpServices,
    *,
    static_dir: Path | None = None,
    expose_docs: bool = True,
) -> FastAPI:
    app = FastAPI(
        title="Lumiere",
        version="0.1.0",
        docs_url="/docs" if expose_docs else None,
        redoc_url="/redoc" if expose_docs else None,
        openapi_url="/openapi.json" if expose_docs else None,
        telemetry={
            "tracing": False,
            "metrics": False,
            "logs": False,
            "operation_spans": False,
            "auto_configure": False,
        },
    )
    app.include_router(people_router(services))
    app.include_router(movies_router(services))
    app.include_router(following_router(services))
    app.include_router(watchlist_router(services))
    app.include_router(profile_router(services))
    app.include_router(timeline_router(services))
    app.include_router(session_router(services))
    app.add_exception_handler(RequestValidationError, validation_failure)  # type: ignore[arg-type]

    app.add_exception_handler(HTTPException, http_failure)  # type: ignore[arg-type]

    app.add_middleware(FailureBoundary)

    @app.get("/health/live", include_in_schema=False)
    async def live() -> Response:
        return Response(headers={"Cache-Control": "no-store"})

    @app.get("/health/ready", include_in_schema=False)
    async def ready() -> Response:
        if services.ready:
            await services.ready()
        return Response(headers={"Cache-Control": "no-store"})

    document = app.openapi()
    for path, methods in (
        ("/api/v1/movies/search", ("get", "post")),
        ("/api/v1/people/search", ("get",)),
        ("/api/v1/following", ("get", "post", "delete")),
        ("/api/v1/watchlist", ("post", "delete", "patch")),
        ("/api/v1/profile", ("get",)),
        ("/api/v1/timeline", ("get",)),
        ("/api/v1/movies/{movie_id}", ("get",)),
    ):
        for method in methods:
            document["paths"][path][method]["responses"].pop("422", None)
    app.openapi_schema = document
    if static_dir is not None:
        mount_frontend(app, static_dir)
    return app


def configure_application_logging() -> None:
    logger = logging.getLogger("lumiere")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(levelname)s:%(name)s:%(message)s"))
        logger.addHandler(handler)


def create_runtime_app() -> FastAPI:
    from pydantic import ValidationError

    from lumiere.bootstrap import build_container
    from lumiere.config import Settings

    configure_application_logging()
    try:
        settings = Settings()  # type: ignore[call-arg]
        container = build_container(settings)
    except (ValidationError, ValueError):
        raise RuntimeError("runtime configuration is invalid") from None
    from lumiere.observability import instrument_http

    app = create_app(
        container.services, static_dir=settings.static_dir, expose_docs=False
    )
    instrument_http(app)

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        try:
            await container.startup()
            yield
        finally:
            await container.close()

    app.router.lifespan_context = lifespan
    return app
