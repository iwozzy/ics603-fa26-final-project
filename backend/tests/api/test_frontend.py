import asyncio
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from starlette.types import Message, Scope

from lumiere.adapters.inbound.http.errors import FailureBoundary
from lumiere.adapters.inbound.http.frontend import FrontendFiles
from lumiere.main import create_app
from tests.api.conftest import Api

SHELL = "Lumiere shell"


@pytest.fixture
def site(tmp_path: Path) -> Path:
    root = tmp_path / "site"
    (root / "_expo/static/js/web").mkdir(parents=True)
    (root / "assets").mkdir()
    (root / "index.html").write_text(f"<!doctype html><title>{SHELL}</title>")
    (root / "_expo/static/js/web/entry-abc123.js").write_text("console.log(1)")
    (root / "assets/logo.png").write_bytes(b"\x89PNG-synthetic")
    (root / "favicon.ico").write_bytes(b"ico")
    (tmp_path / "secret.txt").write_text("outside")
    return root


def client(app: FastAPI) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
        base_url="https://app.test",
    )


async def fetch(
    app: FastAPI,
    path: str,
    method: str = "GET",
    headers: dict[str, str] | None = None,
) -> httpx.Response:
    async with client(app) as http:
        return await http.request(method, path, headers=headers)


def frontend_app(api: Api, site: Path) -> FastAPI:
    return create_app(api.services, static_dir=site, expose_docs=False)


async def test_root_and_files_are_served(api: Api, site: Path) -> None:
    app = frontend_app(api, site)
    root = await fetch(app, "/")
    assert root.status_code == 200
    assert SHELL in root.text
    script = await fetch(app, "/_expo/static/js/web/entry-abc123.js")
    assert script.status_code == 200
    assert script.text == "console.log(1)"
    for path in ("/assets/logo.png", "/favicon.ico"):
        assert (await fetch(app, path)).status_code == 200


async def test_navigation_falls_back_to_index(api: Api, site: Path) -> None:
    app = frontend_app(api, site)
    for path in ("/following", "/timeline?cursor=x", "/watchlist/nested"):
        response = await fetch(app, path)
        assert response.status_code == 200, path
        assert SHELL in response.text, path
    head = await fetch(app, "/following", method="HEAD")
    assert head.status_code == 200


async def test_missing_assets_are_404(api: Api, site: Path) -> None:
    app = frontend_app(api, site)
    for path in (
        "/_expo/static/js/web/missing.js",
        "/assets/missing.png",
        "/missing.css",
    ):
        response = await fetch(app, path)
        assert response.status_code == 404, path
        assert SHELL not in response.text, path


async def test_api_namespaces_never_reach_frontend(api: Api, site: Path) -> None:
    with_site = frontend_app(api, site)
    without = create_app(api.services)
    for method, path in (
        ("GET", "/api/v1/nope"),
        ("PUT", "/api/v1/watchlist"),
        ("GET", "/api"),
        ("GET", "/health/nope"),
    ):
        a = await fetch(with_site, path, method=method)
        b = await fetch(without, path, method=method)
        assert (a.status_code, a.text) == (b.status_code, b.text), (method, path)
        assert SHELL not in a.text, (method, path)
    assert (await fetch(with_site, "/health/live")).status_code == 200


async def test_traversal_is_not_served(api: Api, site: Path) -> None:
    response = await fetch(frontend_app(api, site), "/%2e%2e/secret.txt")
    assert response.status_code == 404
    assert "outside" not in response.text


async def test_index_html_is_never_cached(api: Api, site: Path) -> None:
    app = frontend_app(api, site)
    for path in ("/", "/index.html", "/following"):
        response = await fetch(app, path)
        assert response.headers["cache-control"] == "no-cache", path
    first = await fetch(app, "/")
    again = await fetch(app, "/", headers={"If-None-Match": first.headers["etag"]})
    assert again.status_code == 304
    assert again.headers["cache-control"] == "no-cache"
    script = await fetch(app, "/_expo/static/js/web/entry-abc123.js")
    assert "no-cache" not in script.headers.get("cache-control", "")


async def test_docs_hidden(api: Api, site: Path) -> None:
    app = frontend_app(api, site)
    for path in ("/docs", "/redoc"):
        response = await fetch(app, path)
        assert response.status_code == 200, path
        assert SHELL in response.text, path
        assert "swagger" not in response.text.lower(), path
    assert (await fetch(app, "/openapi.json")).status_code == 404

    bare = create_app(api.services, expose_docs=False)
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert (await fetch(bare, path)).status_code == 404, path

    default = await fetch(create_app(api.services), "/docs")
    assert default.status_code == 200
    assert "swagger" in default.text.lower()


async def test_without_static_dir_root_is_404(api: Api) -> None:
    app = create_app(api.services)
    assert (await fetch(app, "/")).status_code == 404
    assert (await fetch(app, "/following")).status_code == 404


async def test_slow_download_is_not_cut_by_the_api_deadline(site: Path) -> None:
    size = 64 * 1024 * 8
    (site / "_expo/static/js/web/big.js").write_bytes(b"x" * size)
    boundary = FailureBoundary(FrontendFiles(directory=site), deadline=0.02)
    path = "/_expo/static/js/web/big.js"
    scope: Scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "https",
        "path": path,
        "raw_path": path.encode(),
        "root_path": "",
        "query_string": b"",
        "headers": [(b"host", b"app.test")],
        "client": ("192.0.2.1", 1),
        "server": ("app.test", 443),
        "state": {},
    }
    received = 0
    finished = False

    async def receive() -> Message:
        await asyncio.sleep(3600)
        return {"type": "http.disconnect"}

    async def send(message: Message) -> None:
        nonlocal received, finished
        if message["type"] == "http.response.body":
            received += len(message.get("body", b""))
            finished = not message.get("more_body", False)
            await asyncio.sleep(0.01)  # A slow client applying backpressure.

    await boundary(scope, receive, send)
    assert (received, finished) == (size, True)
