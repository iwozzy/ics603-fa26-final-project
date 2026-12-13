import asyncio
import time
from urllib.parse import parse_qs

from fastapi import Request, Response
from fastapi.exception_handlers import (
    http_exception_handler,
    request_validation_exception_handler,
)
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from lumiere.adapters.inbound.http.frontend import is_reserved_path
from lumiere.domain.errors import (
    FollowingFailed,
    MovieDetailsFailed,
    SearchFailed,
    TimelineFailed,
    WatchlistFailed,
)
from lumiere.domain.movie_photo import MAX_PHOTO_BYTES
from lumiere.domain.search import is_note_query, normalize_movie_query

TIMELINE_FAILURE_CATEGORIES = {
    "invalid_request",
    "invalid_cursor",
    "invalid_movie_id",
    "storage",
    "provider",
}


MOVIE_SEARCH_PATH = "/api/v1/movies/search"
MOVIE_SUGGESTIONS_PATH = "/api/v1/movies/suggestions"
# Every check on this prefix must rule out the search and suggestion paths first.
MOVIE_DETAILS_PREFIX = "/api/v1/movies/"


def failure_response() -> Response:
    return Response(status_code=500, headers={"Cache-Control": "no-store"})


async def validation_failure(request: Request, exc: RequestValidationError) -> Response:
    if request.url.path in {"/api/v1/following", "/api/v1/watchlist"}:
        request.state.failure_category = "invalid_identity"
        return failure_response()
    if request.url.path == "/api/v1/timeline":
        request.state.failure_category = "invalid_request"
        return failure_response()
    if request.url.path in {
        "/api/v1/people/search",
        MOVIE_SEARCH_PATH,
        MOVIE_SUGGESTIONS_PATH,
    }:
        return failure_response()
    if request.url.path.startswith(MOVIE_DETAILS_PREFIX):
        request.state.failure_category = "invalid_request"
        return failure_response()
    return await request_validation_exception_handler(request, exc)


async def http_failure(request: Request, exc: HTTPException) -> Response:
    # FastAPI raises HTTPException(400) when a JSON body cannot be decoded.
    if exc.status_code == 400 and (
        (
            request.url.path == "/api/v1/following"
            and request.method in {"POST", "DELETE"}
        )
        or (
            request.url.path == "/api/v1/watchlist"
            and request.method in {"POST", "DELETE", "PATCH"}
        )
    ):
        request.state.failure_category = "invalid_identity"
        return failure_response()
    return await http_exception_handler(request, exc)


def _failure_category(error: Exception) -> str:
    if isinstance(error, TimelineFailed):
        return (
            error.category
            if error.category in TIMELINE_FAILURE_CATEGORIES
            else "internal"
        )
    if isinstance(
        error, (SearchFailed, FollowingFailed, WatchlistFailed, MovieDetailsFailed)
    ):
        return error.category
    return "deadline" if isinstance(error, TimeoutError) else "internal"


# The image part plus room for multipart boundaries and part headers.
MAX_PHOTO_REQUEST_BYTES = MAX_PHOTO_BYTES + 64 * 1024


def too_large_response() -> Response:
    return Response(status_code=413, headers={"Cache-Control": "no-store"})


class _PayloadTooLarge(Exception):
    pass


def _declared_length(scope: Scope) -> int | None:
    for name, value in scope["headers"]:
        if name.lower() == b"content-length":
            try:
                return int(value)
            except ValueError:
                return None
    return None


class _UploadWatch:
    """Counts photo body bytes and notes when the final chunk arrives."""

    def __init__(self, receive: Receive, state: dict[str, object]) -> None:
        self._receive = receive
        self._state = state
        self._began = time.monotonic()
        self._received = 0
        self.too_large = False
        self.uploaded = asyncio.Event()

    async def receive(self) -> Message:
        message = await self._receive()
        if message["type"] != "http.request":
            return message
        self._received += len(message.get("body", b""))
        if self._received > MAX_PHOTO_REQUEST_BYTES:
            self.too_large = True
            raise _PayloadTooLarge
        if not message.get("more_body", False) and not self.uploaded.is_set():
            self._state["upload_ms"] = round((time.monotonic() - self._began) * 1000)
            self.uploaded.set()
        return message


class FailureBoundary:
    def __init__(
        self,
        app: ASGIApp,
        deadline: float = 7,
        note_search_deadline: float = 35,
        photo_upload_deadline: float = 60,
        photo_search_deadline: float = 45,
        suggestion_deadline: float = 35,
    ) -> None:
        self.app = app
        self.deadline = deadline
        # Pasted-note searches wait up to 30 s for the model, plus guest and admission work.
        self.note_search_deadline = note_search_deadline
        # Photo searches: the upload has its own limit, then the search clock
        # (30 s photo model, 10 s title phase, 5 s margin) starts at the final chunk.
        self.photo_upload_deadline = photo_upload_deadline
        self.photo_search_deadline = photo_search_deadline
        # Suggestions: 20 s for the model plus the 10 s title phase, with margin.
        self.suggestion_deadline = suggestion_deadline
        self._operations: set[asyncio.Task[None]] = set()

    def _deadline_for(self, scope: Scope) -> float | None:
        # Web app files stream to the client at its own pace; an API deadline
        # would cut a large bundle short on a slow connection.
        if not is_reserved_path(scope["path"]):
            return None
        if scope["path"] == MOVIE_SUGGESTIONS_PATH:
            return (
                self.suggestion_deadline if scope["method"] == "POST" else self.deadline
            )
        if scope["path"] != MOVIE_SEARCH_PATH:
            return self.deadline
        # Parse as Starlette does and judge the value FastAPI binds (the last one).
        values = parse_qs(
            scope["query_string"].decode("latin-1"), keep_blank_values=True
        ).get("query")
        if not values:
            return self.deadline
        try:
            query = normalize_movie_query(values[-1])
        except SearchFailed:
            return self.deadline
        return self.note_search_deadline if is_note_query(query) else self.deadline

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        if scope["method"] == "POST" and scope["path"] == MOVIE_SEARCH_PATH:
            declared = _declared_length(scope)
            if declared is not None and declared > MAX_PHOTO_REQUEST_BYTES:
                scope.setdefault("state", {})["failure_category"] = "payload_too_large"
                await too_large_response()(scope, receive, send)
                return
            await self._http(
                scope,
                receive,
                send,
                _UploadWatch(receive, scope.setdefault("state", {})),
            )
            return
        await self._http(scope, receive, send)

    async def _wait_for_photo(
        self, operation: asyncio.Task[None], watch: _UploadWatch
    ) -> None:
        upload = asyncio.create_task(watch.uploaded.wait())
        try:
            done, _ = await asyncio.wait(
                {operation, upload},
                timeout=self.photo_upload_deadline,
                return_when=asyncio.FIRST_COMPLETED,
            )
        finally:
            upload.cancel()
        if operation in done:
            return
        if not watch.uploaded.is_set():
            raise TimeoutError
        # The search clock starts at the final body chunk.
        done, _ = await asyncio.wait({operation}, timeout=self.photo_search_deadline)
        if not done:
            raise TimeoutError

    async def _http(
        self,
        scope: Scope,
        receive: Receive,
        send: Send,
        watch: _UploadWatch | None = None,
    ) -> None:
        started = False
        expired = False

        async def tracked_send(message: Message) -> None:
            nonlocal started
            # Once the body passes the cap, the app's own answer (FastAPI turns
            # form-parse errors into a 400) is replaced with an empty 413.
            if expired or (watch is not None and watch.too_large):
                return
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        async def invoke() -> None:
            await self.app(
                scope, receive if watch is None else watch.receive, tracked_send
            )

        operation = asyncio.create_task(invoke())
        self._operations.add(operation)
        operation.add_done_callback(self._discard)
        try:
            await self._wait(operation, scope, watch)
            await operation
        except asyncio.CancelledError:
            expired = True
            operation.cancel()
            raise
        except Exception as error:  # noqa: BLE001 — sanitize at the outer HTTP boundary
            expired = True
            if operation.cancel():
                await asyncio.sleep(
                    0
                )  # Deliver cancellation without waiting for cleanup.
            await self._fail(scope, receive, send, started, watch, error)
            return
        if watch is not None and watch.too_large:
            await self._fail(scope, receive, send, started, watch, None)

    async def _wait(
        self, operation: asyncio.Task[None], scope: Scope, watch: _UploadWatch | None
    ) -> None:
        if watch is not None:
            await self._wait_for_photo(operation, watch)
            return
        # asyncio.timeout waits for cancellation cleanup. A separate wait
        # keeps dependency cleanup from extending the HTTP deadline.
        done, _ = await asyncio.wait({operation}, timeout=self._deadline_for(scope))
        if not done:
            raise TimeoutError

    @staticmethod
    async def _fail(
        scope: Scope,
        receive: Receive,
        send: Send,
        started: bool,
        watch: _UploadWatch | None,
        error: Exception | None,
    ) -> None:
        too_large = watch is not None and watch.too_large
        scope.setdefault("state", {})["failure_category"] = (
            "payload_too_large"
            if too_large or error is None
            else _failure_category(error)
        )
        if not started:
            response = too_large_response() if too_large else failure_response()
            await response(scope, receive, send)

    def _discard(self, operation: asyncio.Task[None]) -> None:
        self._operations.discard(operation)
        if not operation.cancelled():
            operation.exception()  # Consume late errors; never log raw dependency exceptions.
