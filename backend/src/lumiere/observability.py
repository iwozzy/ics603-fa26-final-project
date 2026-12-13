"""Explicit boundary spans. No request URLs, content, SQL parameters, or exceptions."""

import os
from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager
from dataclasses import replace
from tempfile import TemporaryDirectory
from typing import Any, override
from uuid import uuid4

import httpx
import logfire
from fastapi import FastAPI
from pydantic_ai import Agent
from pydantic_ai.embeddings import Embedder
from pydantic_ai.models.instrumented import InstrumentationSettings
from sqlalchemy import Connection, Engine, event
from sqlalchemy.engine import ExceptionContext, ExecutionContext
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from lumiere.adapters.inbound.http.deps import HttpServices
from lumiere.adapters.inbound.http.errors import (
    MOVIE_DETAILS_PREFIX,
    MOVIE_SEARCH_PATH,
    TIMELINE_FAILURE_CATEGORIES,
)
from lumiere.application.ports.filmography import FilmographyCatalog, HydrationEvent
from lumiere.application.ports.following import (
    FollowPersonPort,
    ListFollowingPort,
    UnfollowPersonPort,
)
from lumiere.application.ports.movie_credits import (
    MovieCreditsBatchObservation,
    MovieCreditsPassObservation,
)
from lumiere.application.ports.overview_embeddings import EmbeddingPassObservation
from lumiere.application.ports.people import PeopleWriteEvent
from lumiere.application.ports.persistence import WriteEvent, WriteObservation
from lumiere.application.ports.profile import GetProfilePort
from lumiere.application.ports.search import (
    MovieExtractSearch,
    MoviesSearch,
    PeopleSearch,
)
from lumiere.application.ports.timeline import ListTimelinePort
from lumiere.application.ports.watchlist import (
    RemoveMoviePort,
    SaveMoviePort,
    SetMovieSeenPort,
)
from lumiere.application.query_embeddings import QueryEmbeddingObservation
from lumiere.application.use_cases.hydrate_filmography import HydrateFilmography
from lumiere.domain.access import GuestContext
from lumiere.domain.errors import (
    FollowingFailed,
    HydrationFailed,
    SearchFailed,
    TimelineFailed,
    WatchlistFailed,
)
from lumiere.domain.filmography import PersonFilmography
from lumiere.domain.following import FollowingSnapshot, PersonIdentity
from lumiere.domain.movie_note import SearchMovieExtractResult
from lumiere.domain.movie_photo import MoviePhoto
from lumiere.domain.movie_search import SearchMoviesResult
from lumiere.domain.people import SearchPeopleResult
from lumiere.domain.profile import ProfileSnapshot
from lumiere.domain.timeline import TimelinePage, TimelineRequest
from lumiere.domain.watchlist import WatchlistSnapshot, WatchlistTarget

_enabled = False
_ALLOWED = {
    "selected_count",
    "extracted_count",
    "invalid_count",
    "failure_category",
    "quota_outcome",
    "status_code",
    "correlation_id",
    "db.query.text",
    "event_kind",
    "outstanding",
    "in_flight",
    "attempt",
    "duration_ms",
    "upload_ms",
    "image_bytes",
    "image_format",
    "credits_source",
    "credits_fallback",
    "query_present",
    "cache_hit",
    "outcome",
    "pending",
    "embedded",
    "batches",
    "hydrated",
    "permanent_failures",
    "temporary_failures",
    "struck_out",
    "people",
    "credits",
    "write_failures",
    "write_failure",
    "movies",
    "select_ms",
    "fetch_ms",
    "write_ms",
}
_CATEGORIES = {
    "invalid_query",
    "quota",
    "bootstrap_quota",
    "session",
    "storage",
    "provider",
    "provider_response",
    "provider_oversize",
    "deadline",
    "cancelled",
    "missing_person",
    "follow_limit",
    "invalid_identity",
    "origin",
    "missing_movie",
    "watchlist_limit",
    "payload_too_large",
    "not_found",
} | TIMELINE_FAILURE_CATEGORIES

_HYDRATION_PROVIDER_CATEGORIES = {
    "provider_status",
    "provider_transport",
    "provider_throttled",
    "provider_response",
    "provider_oversize",
    "provider_identity_mismatch",
    "provider_credit_conflict",
}
_CREDITS_SOURCES = {"none", "stored", "provider", "fallback"}
# Why movie details served stored credits instead of TMDB's.
_CREDITS_FALLBACKS = (
    {"cooldown", "deadline", "closed", "internal"}
    | _CATEGORIES
    | _HYDRATION_PROVIDER_CATEGORIES
    | {"provider_not_found"}
)
_HYDRATION_EVENT_KINDS = {
    "accepted",
    "coalesced",
    "dropped",
    "started",
    "succeeded",
    "failed",
}


def _configure_export() -> bool:
    if not os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT"):
        return False
    # SDK config/data paths are fresh and empty; never discover local credentials.
    with TemporaryDirectory(prefix="lumiere-telemetry-") as directory:
        logfire.configure(
            send_to_logfire=False,
            console=False,
            service_name="Lumiere",
            config_dir=directory,
            data_dir=directory,
            inspect_arguments=False,
            add_baggage_to_attributes=False,
            metrics=False,
            distributed_tracing=False,
            # Logfire configures the standard OTLP processor from OTEL_*.
            # An additional processor would export every span twice.
        )
    return True


def configure_observability(enabled: bool) -> None:
    global _enabled
    _enabled = False
    Agent.instrument_all(False)
    Embedder.instrument_all(False)
    if enabled:
        try:
            _enabled = _configure_export()
            if _enabled:
                logfire.instrument_pydantic_ai(
                    include_content=False,
                    include_binary_content=False,
                    include_model_request_parameters=False,
                )
                # Logfire instruments agents only. Embedding spans carry the
                # model, input count and usage, never query or overview text.
                Embedder.instrument_all(
                    InstrumentationSettings(
                        include_content=False, include_binary_content=False
                    )
                )
        except Exception:  # noqa: BLE001 — diagnostics cannot block the application
            Agent.instrument_all(False)
            Embedder.instrument_all(False)


@contextmanager
def safe_span(name: str) -> Iterator[dict[str, str | int]]:
    span = None
    attributes: dict[str, str | int] = {}
    if _enabled:
        try:
            span = logfire.span(name)
            span.__enter__()
        except Exception:  # noqa: BLE001
            span = None
    try:
        yield attributes
    finally:
        if span is not None:
            try:
                for key, value in attributes.items():
                    if key in _ALLOWED:
                        span.set_attribute(key, value)
            except Exception:  # noqa: BLE001, S110 — still close the span below
                pass
            try:
                # Never pass an exception to the SDK's context manager.
                span.__exit__(None, None, None)
            except Exception:  # noqa: BLE001, S110 — never log exporter errors
                pass


def record_catalog_counts(selected: int, invalid: int) -> None:
    with safe_span("catalog.page") as attributes:
        attributes.update(selected_count=selected, invalid_count=invalid)


class ObservedSearch:
    def __init__(self, inner: PeopleSearch) -> None:
        self.inner = inner

    async def execute(
        self, raw_query: str, context: GuestContext
    ) -> SearchPeopleResult:
        with safe_span("people.search") as attributes:
            try:
                result = await self.inner.execute(raw_query, context)
                attributes.update(
                    selected_count=len(result.people), quota_outcome="admitted"
                )
                return result
            except SearchFailed as error:
                category = (
                    error.category if error.category in _CATEGORIES else "internal"
                )
                attributes.update(
                    failure_category=category,
                    quota_outcome="rejected" if category == "quota" else "failed",
                )
                raise


class ObservedMoviesSearch:
    def __init__(self, inner: MoviesSearch) -> None:
        self.inner = inner

    async def execute(
        self, raw_query: str, context: GuestContext
    ) -> SearchMoviesResult:
        with safe_span("movies.search") as attributes:
            try:
                result = await self.inner.execute(raw_query, context)
                attributes.update(
                    selected_count=len(result.movies), quota_outcome="admitted"
                )
                return result
            except SearchFailed as error:
                category = (
                    error.category if error.category in _CATEGORIES else "internal"
                )
                attributes.update(
                    failure_category=category,
                    quota_outcome="rejected" if category == "quota" else "failed",
                )
                raise


class ObservedMovieExtractSearch:
    """Boundary span for note and photo search; never records inputs or titles."""

    def __init__(self, inner: MovieExtractSearch) -> None:
        self.inner = inner

    async def execute(
        self, source: str | MoviePhoto, context: GuestContext
    ) -> SearchMovieExtractResult:
        name = (
            "movies.search_photo"
            if isinstance(source, MoviePhoto)
            else "movies.search_note"
        )
        with safe_span(name) as attributes:
            try:
                result = await self.inner.execute(source, context)
                attributes.update(
                    selected_count=len(result.movies),
                    extracted_count=len(result.extracted_titles),
                    quota_outcome="admitted",
                )
                return result
            except SearchFailed as error:
                category = (
                    error.category if error.category in _CATEGORIES else "internal"
                )
                attributes.update(
                    failure_category=category,
                    quota_outcome="rejected" if category == "quota" else "failed",
                )
                raise


def observe_services(services: HttpServices) -> HttpServices:
    return replace(
        services,
        search_people=ObservedSearch(services.search_people),
        search_movies=ObservedMoviesSearch(services.search_movies),
        search_movie_extract=ObservedMovieExtractSearch(services.search_movie_extract),
        list_following=ObservedListFollowing(services.list_following),
        follow_person=ObservedFollowPerson(services.follow_person),
        unfollow_person=ObservedUnfollowPerson(services.unfollow_person),
        list_timeline=ObservedListTimeline(services.list_timeline),
        save_movie=ObservedSaveMovie(services.save_movie),
        remove_movie=ObservedRemoveMovie(services.remove_movie),
        set_movie_seen=ObservedSetMovieSeen(services.set_movie_seen),
        get_profile=ObservedGetProfile(services.get_profile),
    )


# Photo upload facts the boundary and route leave on the request state.
_IMAGE_FORMATS = {"jpeg", "png", "webp", "heic", "unsupported"}


def _upload_attributes(state: dict[str, Any]) -> dict[str, str | int]:
    attributes: dict[str, str | int] = {
        key: state[key]
        for key in ("upload_ms", "image_bytes")
        if isinstance(state.get(key), int)
    }
    if state.get("image_format") in _IMAGE_FORMATS:
        attributes["image_format"] = state["image_format"]
    return attributes


def _state_attributes(state: dict[str, Any]) -> dict[str, str | int]:
    """Facts a route left on the request state, each from an allowlist."""
    attributes = _upload_attributes(state)
    category = state.get("failure_category")
    if category:
        attributes["failure_category"] = (
            category if category in _CATEGORIES else "internal"
        )
    if state.get("credits_source") in _CREDITS_SOURCES:
        attributes["credits_source"] = state["credits_source"]
    fallback = state.get("credits_fallback")
    if fallback:
        attributes["credits_fallback"] = (
            fallback if fallback in _CREDITS_FALLBACKS else "internal"
        )
    return attributes


class HttpTelemetry:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        name = {
            "/api/v1/movies/search": "http.movies.search",
            "/api/v1/people/search": "http.search",
            "/api/v1/guest-session": "http.bootstrap",
            "/api/v1/timeline": "http.timeline.list",
            "/api/v1/profile": "http.profile.get",
        }.get(scope["path"], "http.other")
        if scope["path"] == "/api/v1/movies/search" and scope["method"] == "POST":
            name = "http.movies.search_photo"
        if (
            scope["method"] == "GET"
            and scope["path"].startswith(MOVIE_DETAILS_PREFIX)
            and scope["path"] != MOVIE_SEARCH_PATH
        ):
            name = "http.movies.details"
        if scope["path"] == "/api/v1/following":
            name = {
                "GET": "http.following.list",
                "POST": "http.following.follow",
                "DELETE": "http.following.unfollow",
            }.get(scope["method"], "http.other")
        if scope["path"] == "/api/v1/watchlist":
            name = {
                "POST": "http.watchlist.save",
                "DELETE": "http.watchlist.remove",
                "PATCH": "http.watchlist.set_seen",
            }.get(scope["method"], "http.other")
        with safe_span(name) as attributes:
            attributes["correlation_id"] = str(uuid4())

            async def sanitized_send(message: Message) -> None:
                if message["type"] == "http.response.start":
                    attributes["status_code"] = message["status"]
                await send(message)

            await self.app(scope, receive, sanitized_send)
            attributes.update(_state_attributes(scope.get("state", {})))


def instrument_http(app: FastAPI) -> None:
    app.add_middleware(HttpTelemetry)


class ObservedTransport(httpx.AsyncBaseTransport):
    def __init__(self, inner: httpx.AsyncBaseTransport) -> None:
        self.inner = inner

    @override
    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        with safe_span("catalog.http") as attributes:
            try:
                response = await self.inner.handle_async_request(request)
                attributes["status_code"] = response.status_code
                return response
            except httpx.HTTPError:
                attributes["failure_category"] = "provider"
                raise

    @override
    async def aclose(self) -> None:
        await self.inner.aclose()


def instrument_database(engine: Engine) -> None:
    spans: dict[int, Any] = {}

    def before(
        connection: Connection,
        cursor: object,
        statement: str,
        parameters: object,
        context: ExecutionContext,
        executemany: bool,
    ) -> None:
        manager = safe_span("database.query")
        attributes = manager.__enter__()
        attributes["db.query.text"] = statement
        spans[id(context)] = manager

    def after(
        connection: Connection,
        cursor: object,
        statement: str,
        parameters: object,
        context: ExecutionContext,
        executemany: bool,
    ) -> None:
        manager = spans.pop(id(context), None)
        if manager is not None:
            manager.__exit__(None, None, None)

    def failed(context: ExceptionContext) -> None:
        manager = spans.pop(id(context.execution_context), None)
        if manager is not None:
            manager.__exit__(None, None, None)

    event.listen(engine, "before_cursor_execute", before)
    event.listen(engine, "after_cursor_execute", after)
    event.listen(engine, "handle_error", failed)


@contextmanager
def _observe_write(name: str, observation: WriteObservation) -> Iterator[None]:
    with safe_span(name) as attributes:
        try:
            yield
        finally:
            attributes.update(
                event_kind=observation.event_kind,
                outstanding=observation.outstanding,
                in_flight=observation.in_flight,
                attempt=observation.attempt,
                duration_ms=observation.duration_ms,
            )


def observe_people_write(
    observation: WriteObservation,
) -> AbstractContextManager[None]:
    return _observe_write("people.persistence", observation)


def observe_movies_write(
    observation: WriteObservation,
) -> AbstractContextManager[None]:
    return _observe_write("movies.persistence", observation)


def observe_movie_credits_write(
    observation: WriteObservation,
) -> AbstractContextManager[None]:
    return _observe_write("movie_credits.persistence", observation)


def _record_write(name: str, event: WriteEvent) -> None:
    if not _enabled or event.kind in {"started", "succeeded", "failed"}:
        return
    try:
        logfire.info(
            name + ".event",
            event_kind=event.kind,
            outstanding=event.outstanding,
            in_flight=event.in_flight,
            attempt=event.attempt,
            duration_ms=event.duration_ms,
        )
    except Exception:  # noqa: BLE001, S110 — diagnostics cannot block persistence
        pass


def record_people_write(event: PeopleWriteEvent) -> None:
    _record_write("people.persistence", event)


def record_movies_write(event: WriteEvent) -> None:
    _record_write("movies.persistence", event)


def record_movie_credits_write(event: WriteEvent) -> None:
    _record_write("movie_credits.persistence", event)


class ObservedListTimeline:
    def __init__(self, inner: ListTimelinePort) -> None:
        self.inner = inner

    async def execute(
        self, request: TimelineRequest, context: GuestContext
    ) -> TimelinePage:
        with safe_span("timeline.list") as attributes:
            attributes["query_present"] = request.q is not None
            try:
                return await self.inner.execute(request, context)
            except TimelineFailed as error:
                attributes["failure_category"] = (
                    error.category
                    if error.category in TIMELINE_FAILURE_CATEGORIES
                    else "internal"
                )
                raise
            except TimeoutError:
                attributes["failure_category"] = "deadline"
                raise


class ObservedListFollowing:
    def __init__(self, inner: ListFollowingPort) -> None:
        self.inner = inner

    async def execute(self, context: GuestContext) -> FollowingSnapshot:
        with safe_span("following.list") as attributes:
            try:
                return await self.inner.execute(context)
            except (FollowingFailed, SearchFailed) as error:
                attributes["failure_category"] = (
                    error.category if error.category in _CATEGORIES else "internal"
                )
                raise
            except TimeoutError:
                attributes["failure_category"] = "deadline"
                raise


class ObservedFollowPerson:
    def __init__(self, inner: FollowPersonPort) -> None:
        self.inner = inner

    async def execute(
        self, identity: PersonIdentity, context: GuestContext
    ) -> FollowingSnapshot:
        with safe_span("following.follow") as attributes:
            try:
                return await self.inner.execute(identity, context)
            except (FollowingFailed, SearchFailed) as error:
                attributes["failure_category"] = (
                    error.category if error.category in _CATEGORIES else "internal"
                )
                raise
            except TimeoutError:
                attributes["failure_category"] = "deadline"
                raise


class ObservedUnfollowPerson:
    def __init__(self, inner: UnfollowPersonPort) -> None:
        self.inner = inner

    async def execute(self, identity: PersonIdentity, context: GuestContext) -> None:
        with safe_span("following.unfollow") as attributes:
            try:
                await self.inner.execute(identity, context)
            except (FollowingFailed, SearchFailed) as error:
                attributes["failure_category"] = (
                    error.category if error.category in _CATEGORIES else "internal"
                )
                raise
            except TimeoutError:
                attributes["failure_category"] = "deadline"
                raise


class ObservedSaveMovie:
    def __init__(self, inner: SaveMoviePort) -> None:
        self.inner = inner

    async def execute(
        self, target: WatchlistTarget, seen: bool, context: GuestContext
    ) -> WatchlistSnapshot:
        with safe_span("watchlist.save") as attributes:
            try:
                return await self.inner.execute(target, seen, context)
            except (WatchlistFailed, SearchFailed) as error:
                attributes["failure_category"] = (
                    error.category if error.category in _CATEGORIES else "internal"
                )
                raise
            except TimeoutError:
                attributes["failure_category"] = "deadline"
                raise


class ObservedRemoveMovie:
    def __init__(self, inner: RemoveMoviePort) -> None:
        self.inner = inner

    async def execute(self, target: WatchlistTarget, context: GuestContext) -> None:
        with safe_span("watchlist.remove") as attributes:
            try:
                await self.inner.execute(target, context)
            except (WatchlistFailed, SearchFailed) as error:
                attributes["failure_category"] = (
                    error.category if error.category in _CATEGORIES else "internal"
                )
                raise
            except TimeoutError:
                attributes["failure_category"] = "deadline"
                raise


class ObservedSetMovieSeen:
    def __init__(self, inner: SetMovieSeenPort) -> None:
        self.inner = inner

    async def execute(
        self, target: WatchlistTarget, seen: bool, context: GuestContext
    ) -> None:
        with safe_span("watchlist.set_seen") as attributes:
            try:
                await self.inner.execute(target, seen, context)
            except (WatchlistFailed, SearchFailed) as error:
                attributes["failure_category"] = (
                    error.category if error.category in _CATEGORIES else "internal"
                )
                raise
            except TimeoutError:
                attributes["failure_category"] = "deadline"
                raise


class ObservedGetProfile:
    def __init__(self, inner: GetProfilePort) -> None:
        self.inner = inner

    async def execute(self, context: GuestContext) -> ProfileSnapshot:
        with safe_span("profile.get") as attributes:
            try:
                return await self.inner.execute(context)
            except (FollowingFailed, WatchlistFailed, SearchFailed) as error:
                attributes["failure_category"] = (
                    error.category if error.category in _CATEGORIES else "internal"
                )
                raise
            except TimeoutError:
                attributes["failure_category"] = "deadline"
                raise


@contextmanager
def observe_query_embedding(observation: QueryEmbeddingObservation) -> Iterator[None]:
    with safe_span("timeline.query_embedding") as attributes:
        try:
            yield
        finally:
            attributes.update(
                cache_hit=observation.hit, duration_ms=observation.duration_ms
            )


_EMBEDDING_PASS_OUTCOMES = {"succeeded", "empty", "failed", "cancelled"}


@contextmanager
def observe_embedding_pass(observation: EmbeddingPassObservation) -> Iterator[None]:
    with safe_span("embeddings.pass") as attributes:
        try:
            yield
        finally:
            attributes.update(
                outcome=observation.outcome
                if observation.outcome in _EMBEDDING_PASS_OUTCOMES
                else "internal",
                pending=observation.pending,
                embedded=observation.embedded,
                duration_ms=observation.duration_ms,
            )


_MOVIE_CREDITS_PASS_OUTCOMES = {"succeeded", "empty", "stopped", "failed", "cancelled"}
_MOVIE_CREDITS_WRITE_FAILURES = {"timeout", "storage", "internal"}
_MOVIE_CREDITS_BATCH_OUTCOMES = {"empty", "written", "unwritten", "failed", "cancelled"}


def _write_failure_category(category: str | None) -> str | None:
    if category is None:
        return None
    return category if category in _MOVIE_CREDITS_WRITE_FAILURES else "internal"


@contextmanager
def observe_movie_credits_batch(
    observation: MovieCreditsBatchObservation,
) -> Iterator[None]:
    with safe_span("movie_credits.batch") as attributes:
        try:
            yield
        finally:
            attributes.update(
                outcome=observation.outcome
                if observation.outcome in _MOVIE_CREDITS_BATCH_OUTCOMES
                else "internal",
                movies=observation.movies,
                hydrated=observation.hydrated,
                permanent_failures=observation.permanent_failures,
                temporary_failures=observation.temporary_failures,
                struck_out=observation.struck_out,
                people=observation.people,
                credits=observation.credits,
                write_failures=observation.write_failures,
                select_ms=observation.select_ms,
                fetch_ms=observation.fetch_ms,
                write_ms=observation.write_ms,
                duration_ms=observation.duration_ms,
            )
            failure = _write_failure_category(observation.write_failure)
            if failure is not None:
                attributes["write_failure"] = failure


@contextmanager
def observe_movie_credits_pass(
    observation: MovieCreditsPassObservation,
) -> Iterator[None]:
    with safe_span("movie_credits.pass") as attributes:
        try:
            yield
        finally:
            attributes.update(
                outcome=observation.outcome
                if observation.outcome in _MOVIE_CREDITS_PASS_OUTCOMES
                else "internal",
                batches=observation.batches,
                hydrated=observation.hydrated,
                permanent_failures=observation.permanent_failures,
                temporary_failures=observation.temporary_failures,
                struck_out=observation.struck_out,
                people=observation.people,
                credits=observation.credits,
                duration_ms=observation.duration_ms,
                write_failures=observation.write_failures,
            )
            failure = _write_failure_category(observation.write_failure)
            if failure is not None:
                attributes["write_failure"] = failure


def record_hydration(event: HydrationEvent) -> None:
    with safe_span("filmography.queue") as attributes:
        attributes.update(
            event_kind=event.kind
            if event.kind in _HYDRATION_EVENT_KINDS
            else "internal",
            outstanding=event.outstanding,
            in_flight=event.in_flight,
            attempt=event.attempt,
            duration_ms=event.duration_ms,
        )


class ObservedFilmographyCatalog:
    def __init__(self, inner: FilmographyCatalog) -> None:
        self.inner = inner

    async def fetch(self, identity: PersonIdentity) -> PersonFilmography:
        with safe_span("filmography.provider") as attributes:
            try:
                return await self.inner.fetch(identity)
            except HydrationFailed as error:
                category = error.category
                attributes["failure_category"] = (
                    category
                    if category in _HYDRATION_PROVIDER_CATEGORIES
                    else "internal"
                )
                raise


class ObservedHydrateFilmography(HydrateFilmography):
    @override
    async def execute(self, identity: PersonIdentity, context: GuestContext) -> None:
        with safe_span("filmography.hydrate") as attributes:
            try:
                await super().execute(identity, context)
            except SearchFailed as error:
                category = (
                    error.category
                    if error.category in {"quota", "storage"}
                    else "internal"
                )
                attributes.update(
                    failure_category=category,
                    quota_outcome="rejected" if category == "quota" else "failed",
                )
                raise
            except HydrationFailed as error:
                category = error.category
                attributes["failure_category"] = (
                    category
                    if category == "storage"
                    or category in _HYDRATION_PROVIDER_CATEGORIES
                    else "internal"
                )
                raise
