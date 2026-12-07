from pathlib import Path, PurePosixPath
from typing import override

from fastapi import FastAPI
from starlette.exceptions import HTTPException
from starlette.responses import Response
from starlette.routing import Match, Mount
from starlette.staticfiles import StaticFiles
from starlette.types import Scope

INDEX = "index.html"
# Exported bundles and images: a miss here is a real 404, never the app shell.
ASSET_ROOTS = frozenset({"_expo", "assets"})
# The API and health namespaces keep the router's own 404/405 responses.
RESERVED_PREFIXES = ("/api", "/health")


def is_reserved_path(path: str) -> bool:
    return any(
        path == prefix or path.startswith(prefix + "/") for prefix in RESERVED_PREFIXES
    )


def _is_navigation(path: str) -> bool:
    parts = PurePosixPath(path).parts
    if parts and parts[0] in ASSET_ROOTS:
        return False
    return PurePosixPath(path).suffix == ""


class FrontendFiles(StaticFiles):
    """Serves the exported single-page app, falling back to its shell."""

    @override
    async def get_response(self, path: str, scope: Scope) -> Response:
        try:
            response = await super().get_response(path, scope)
        except HTTPException as exc:
            if exc.status_code != 404 or not _is_navigation(path):
                raise
            path = INDEX
            response = await super().get_response(path, scope)
        if path == INDEX:
            response.headers["Cache-Control"] = "no-cache"
        return response


class FrontendMount(Mount):
    """Mounts the app at the root without capturing the API namespaces."""

    @override
    def matches(self, scope: Scope) -> tuple[Match, Scope]:
        if is_reserved_path(scope["path"]):
            return Match.NONE, {}
        return super().matches(scope)


def mount_frontend(app: FastAPI, directory: Path) -> None:
    app.router.routes.append(
        FrontendMount(
            "/",
            app=FrontendFiles(directory=directory, html=False),
            name="frontend",
        )
    )
