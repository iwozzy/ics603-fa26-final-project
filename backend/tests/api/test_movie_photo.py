import asyncio

import pytest
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from lumiere.adapters.inbound.http.errors import (
    MAX_PHOTO_REQUEST_BYTES,
    FailureBoundary,
)
from lumiere.domain.movie_photo import MAX_PHOTO_BYTES
from tests.api.conftest import Api
from tests.fakes.movie_search import sample_movie

PATH = "/api/v1/movies/search"
JPEG = b"\xff\xd8\xff\xe0" + bytes(range(256)) * 4
PNG = b"\x89PNG\r\n\x1a\n" + bytes(range(256)) * 4


def upload(data: bytes, name: str = "x.jpg", content_type: str = "image/jpeg"):
    return {"image": (name, data, content_type)}


async def test_photo_returns_validated_rows(api: Api) -> None:
    api.extractor.titles = (" Whiplash ", "Parasite", "Unknown")
    api.movies.movies = ()
    api.movies.pages = {
        "Whiplash": (sample_movie(1, title="Whiplash"),),
        "Parasite": (sample_movie(2, title="Parasite"),),
    }
    await api.client.post("/api/v1/guest-session")
    response = await api.client.post(PATH, files=upload(JPEG))
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert "query" not in body
    assert body["extracted_titles"] == ["Whiplash", "Parasite", "Unknown"]
    assert [m["title"] for m in body["movies"]] == ["Whiplash", "Parasite"]
    [photo] = api.extractor.photos
    assert photo.media_type == "image/jpeg"
    assert photo.data == JPEG
    assert api.extractor.notes == []
    assert api.admission.budgets == ["llm_provider"] + ["people_provider"] * 3


async def test_photo_media_type_comes_from_bytes(api: Api) -> None:
    await api.client.post("/api/v1/guest-session")
    response = await api.client.post(PATH, files=upload(PNG, "x.jpg", "image/jpeg"))
    assert response.status_code == 200
    [photo] = api.extractor.photos
    assert photo.media_type == "image/png"


@pytest.mark.parametrize("data", [b"", b"not an image"])
async def test_unsupported_or_empty_image_is_blank_failure(
    api: Api, data: bytes
) -> None:
    await api.client.post("/api/v1/guest-session")
    response = await api.client.post(PATH, files=upload(data))
    assert response.status_code == 500
    assert response.headers["cache-control"] == "no-store"
    assert response.content == b""
    assert api.extractor.photos == []
    assert api.admission.budgets == []


async def test_missing_image_part_is_failure(api: Api) -> None:
    await api.client.post("/api/v1/guest-session")
    response = await api.client.post(PATH, data={"other": "value"})
    assert response.status_code == 500
    assert response.content == b""
    assert api.extractor.photos == []


async def test_cross_site_photo_post_is_rejected(api: Api) -> None:
    await api.client.post("/api/v1/guest-session")
    for headers in ({"origin": "https://evil.test"}, {"sec-fetch-site": "cross-site"}):
        response = await api.client.post(PATH, files=upload(JPEG), headers=headers)
        assert response.status_code == 500
        assert response.content == b""
    assert api.extractor.photos == []
    assert api.admission.budgets == []


async def test_image_at_cap_is_accepted_and_over_cap_is_413(api: Api) -> None:
    at_cap = JPEG[:4] + b"\0" * (MAX_PHOTO_BYTES - 4)
    await api.client.post("/api/v1/guest-session")
    accepted = await api.client.post(PATH, files=upload(at_cap))
    assert accepted.status_code == 200
    assert len(api.extractor.photos[0].data) == MAX_PHOTO_BYTES
    rejected = await api.client.post(PATH, files=upload(at_cap + b"\0"))
    assert rejected.status_code == 413
    assert rejected.headers["cache-control"] == "no-store"
    assert rejected.content == b""
    assert len(api.extractor.photos) == 1


async def test_get_typed_and_note_responses_still_carry_query(api: Api) -> None:
    note = "> movies ive seen - the truman show - whiplash — sooo stressful"
    api.extractor.titles = ("Whiplash",)
    await api.client.post("/api/v1/guest-session")
    typed = await api.client.get(PATH, params={"query": "Whiplash"})
    noted = await api.client.get(PATH, params={"query": note})
    assert typed.json()["query"] == "Whiplash"
    assert noted.json()["query"] == note


# FailureBoundary on the photo route, driven as a bare ASGI app.


class Exchange:
    def __init__(self) -> None:
        self.messages: list[Message] = []
        self.state: dict[str, object] = {}

    @property
    def statuses(self) -> list[int]:
        return [
            m["status"] for m in self.messages if m["type"] == "http.response.start"
        ]

    @property
    def headers(self) -> dict[bytes, bytes]:
        [start] = [m for m in self.messages if m["type"] == "http.response.start"]
        return dict(start["headers"])

    @property
    def body(self) -> bytes:
        return b"".join(
            m.get("body", b"")
            for m in self.messages
            if m["type"] == "http.response.body"
        )


class ReaderApp:
    """Reads the whole body, then answers 200 after ``after`` seconds.

    Like FastAPI's form parsing, any receive error becomes a 400 response.
    """

    def __init__(self, after: float = 0) -> None:
        self.after = after
        self.calls = 0

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        self.calls += 1
        try:
            while True:
                message = await receive()
                if not message.get("more_body", False):
                    break
        except Exception:  # noqa: BLE001 — mimic FastAPI's HTTPException(400)
            await send({"type": "http.response.start", "status": 400, "headers": []})
            await send({"type": "http.response.body", "body": b"bad form"})
            return
        await asyncio.sleep(self.after)
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})


async def drive(
    app: ASGIApp,
    chunks: list[tuple[float, bytes]],
    *,
    headers: list[tuple[bytes, bytes]] | None = None,
    method: str = "POST",
) -> Exchange:
    """Deliver ``(delay, body)`` chunks; the last one ends the body."""
    exchange = Exchange()
    remaining = list(chunks)

    async def receive() -> Message:
        if not remaining:
            await asyncio.Event().wait()  # The client has nothing more to send.
        delay, body = remaining.pop(0)
        await asyncio.sleep(delay)
        return {"type": "http.request", "body": body, "more_body": bool(remaining)}

    async def send(message: Message) -> None:
        exchange.messages.append(message)

    scope = {
        "type": "http",
        "method": method,
        "path": PATH,
        "query_string": b"",
        "headers": headers or [],
        "state": exchange.state,
    }
    await app(scope, receive, send)
    return exchange


def boundary(app: ASGIApp, **deadlines: float) -> FailureBoundary:
    return FailureBoundary(
        app,
        **{
            "deadline": 0.05,
            "note_search_deadline": 0.05,
            "photo_upload_deadline": 0.5,
            "photo_search_deadline": 0.2,
            **deadlines,
        },
    )


def assert_empty(exchange: Exchange, status: int) -> None:
    assert exchange.statuses == [status]
    assert exchange.headers[b"cache-control"] == b"no-store"
    assert exchange.body == b""


async def test_photo_declared_oversize_is_413_without_invoking_app() -> None:
    app = ReaderApp()
    length = str(MAX_PHOTO_REQUEST_BYTES + 1).encode()
    exchange = await drive(
        boundary(app), [(0, b"x")], headers=[(b"content-length", length)]
    )
    assert_empty(exchange, 413)
    assert app.calls == 0
    assert exchange.state["failure_category"] == "payload_too_large"


async def test_photo_declared_length_at_cap_reaches_app() -> None:
    app = ReaderApp()
    length = str(MAX_PHOTO_REQUEST_BYTES).encode()
    exchange = await drive(
        boundary(app), [(0, b"x")], headers=[(b"content-length", length)]
    )
    assert exchange.statuses == [200]
    assert app.calls == 1


async def test_photo_streamed_oversize_is_413_even_if_app_answers_400() -> None:
    app = ReaderApp()
    chunk = b"\0" * (1024 * 1024)
    total = MAX_PHOTO_REQUEST_BYTES + 1
    chunks: list[tuple[float, bytes]] = [(0, chunk)] * (total // len(chunk))
    chunks.append((0, b"\0" * (total % len(chunk))))
    exchange = await drive(boundary(app), chunks)
    assert_empty(exchange, 413)
    assert exchange.state["failure_category"] == "payload_too_large"


async def test_photo_streamed_body_at_cap_is_accepted() -> None:
    app = ReaderApp()
    exchange = await drive(boundary(app), [(0, b"\0" * MAX_PHOTO_REQUEST_BYTES)])
    assert exchange.statuses == [200]


async def test_photo_upload_deadline() -> None:
    app = ReaderApp()
    exchange = await drive(
        boundary(app, photo_upload_deadline=0.05), [(0, b"a"), (1, b"b")]
    )
    assert_empty(exchange, 500)
    assert exchange.state["failure_category"] == "deadline"


async def test_photo_search_clock_starts_after_upload() -> None:
    app = ReaderApp(after=0.15)
    exchange = await drive(boundary(app), [(0, b"a"), (0.3, b"b")])
    assert exchange.statuses == [200]


async def test_photo_search_deadline_after_upload() -> None:
    app = ReaderApp(after=0.3)
    exchange = await drive(boundary(app), [(0, b"a"), (0.3, b"b")])
    assert_empty(exchange, 500)
    assert exchange.state["failure_category"] == "deadline"


async def test_photo_upload_ms_recorded() -> None:
    app = ReaderApp()
    exchange = await drive(boundary(app), [(0, b"a"), (0.1, b"b")])
    assert exchange.statuses == [200]
    upload_ms = exchange.state["upload_ms"]
    assert isinstance(upload_ms, int)
    assert 100 <= upload_ms < 400


async def test_get_on_photo_path_keeps_get_deadline() -> None:
    app = ReaderApp(after=0.1)
    exchange = await drive(boundary(app), [(0, b"")], method="GET")
    assert_empty(exchange, 500)
    assert "upload_ms" not in exchange.state


async def test_chunked_oversize_through_the_app_is_empty_413(api: Api) -> None:
    # Review focus: FastAPI turns form-parse errors into a 400; the client must
    # still see an empty 413 when a body without Content-Length passes the cap.
    boundary_line = b"--synthetic-boundary\r\n"
    head = (
        boundary_line
        + b'Content-Disposition: form-data; name="image"; filename="x.jpg"\r\n'
        + b"Content-Type: image/jpeg\r\n\r\n"
        + JPEG[:4]
    )
    chunk = b"\0" * (1024 * 1024)

    async def body():
        yield head
        for _ in range(MAX_PHOTO_REQUEST_BYTES // len(chunk) + 1):
            yield chunk

    await api.client.post("/api/v1/guest-session")
    response = await api.client.post(
        PATH,
        content=body(),
        headers={"content-type": "multipart/form-data; boundary=synthetic-boundary"},
    )
    assert response.status_code == 413
    assert response.headers["cache-control"] == "no-store"
    assert response.content == b""
    assert api.extractor.photos == []
    assert api.admission.budgets == []
