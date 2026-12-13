import asyncio
import json
from collections.abc import Callable, Sequence
from datetime import date
from types import ModuleType
from typing import override
from uuid import uuid4

import httpx
import httpx2
import logfire
import pytest
from opentelemetry.sdk.trace import ReadableSpan
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from starlette.types import Message, Receive, Scope, Send

from lumiere.adapters.inbound.http.deps import HttpServices
from lumiere.adapters.outbound.clients.embeddings import build_text_embedder
from lumiere.adapters.outbound.clients.tmdb_people.client import TMDBPeopleCatalog
from lumiere.application.ports.embeddings import Embedding, TextEmbedder
from lumiere.application.use_cases.following import (
    FollowPerson,
    ListFollowing,
    UnfollowPerson,
)
from lumiere.application.use_cases.guest_identity import GuestIdentityService
from lumiere.application.use_cases.profile import GetProfile
from lumiere.application.use_cases.search_movie_extract import SearchMovieExtract
from lumiere.application.use_cases.search_movies import SearchMovies
from lumiere.application.use_cases.search_people import SearchPeople
from lumiere.application.use_cases.watchlist import RemoveMovie, SaveMovie, SetMovieSeen
from lumiere.domain.access import GuestContext, UsagePolicy
from lumiere.domain.errors import SearchFailed, TimelineFailed
from lumiere.domain.timeline import TimelinePage, TimelineRequest
from lumiere.main import create_app
from tests.fakes.access import MemoryAccess
from tests.fakes.following import MemoryFollowing
from tests.fakes.gate import AdmittingGate
from tests.fakes.hydration import RecordingFilmographyQueue
from tests.fakes.movie_details import movie_details_use_case
from tests.fakes.movie_note import FakeTitleExtractor
from tests.fakes.movie_search import FakeMovieCatalog, FakeMoviesQueue, sample_movie
from tests.fakes.profile import MemoryProfile
from tests.fakes.search import FakeAdmission, FakeCatalog, FakeClock, FakePeopleQueue
from tests.fakes.watchlist import MemoryWatchlist


class RejectedTimeline:
    async def execute(
        self, request: TimelineRequest, context: GuestContext
    ) -> TimelinePage:
        if request.cursor == "SENTINEL_CURSOR":
            raise TimelineFailed("invalid_cursor")
        raise TimelineFailed("SENTINEL_EXCEPTION")


async def test_sanitized_correlated_boundary_spans(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import lumiere.observability as telemetry

    exporter = InMemorySpanExporter()
    logfire.configure(
        send_to_logfire=False,
        console=False,
        inspect_arguments=False,
        add_baggage_to_attributes=False,
        additional_span_processors=[SimpleSpanProcessor(exporter)],
    )
    monkeypatch.setattr(telemetry, "_configure_export", lambda: True)
    telemetry.configure_observability(True)
    admission = FakeAdmission()
    async with httpx.AsyncClient(
        base_url="https://provider.test",
        transport=httpx.MockTransport(
            lambda _: httpx.Response(
                200,
                json={
                    "results": [
                        {"id": 1, "name": "SENTINEL_PAYLOAD"},
                        {"id": False, "name": "invalid"},
                    ]
                },
            )
        ),
    ) as provider:
        catalog = TMDBPeopleCatalog(provider, report=telemetry.record_catalog_counts)
        policy = UsagePolicy(
            100,
            100,
            100,
            100,
            100,
            100,
            100,
            100,
            100,
            100,
            100,
            100,
            100,
            100,
            100,
            100,
        )
        services = HttpServices(
            SearchPeople(
                catalog, AdmittingGate(admission, FakeClock()), FakePeopleQueue()
            ),
            GuestIdentityService(MemoryAccess(), policy),
            b"synthetic-key",
            search_movies=SearchMovies(
                FakeMovieCatalog(
                    (
                        sample_movie(
                            title="SENTINEL_TITLE",
                            overview="SENTINEL_OVERVIEW",
                            poster_image_url="https://image.test/SENTINEL_PATH",
                        ),
                    )
                ),
                AdmittingGate(admission, FakeClock()),
                FakeMoviesQueue(),
            ),
            search_movie_extract=SearchMovieExtract(
                FakeTitleExtractor(),
                FakeAdmission(),
                FakeClock(),
                FakeMovieCatalog(),
                AdmittingGate(FakeAdmission()),
                FakeMoviesQueue(),
            ),
            list_following=ListFollowing(MemoryFollowing()),
            follow_person=FollowPerson(MemoryFollowing(), RecordingFilmographyQueue()),
            unfollow_person=UnfollowPerson(MemoryFollowing()),
            list_timeline=RejectedTimeline(),
            save_movie=SaveMovie(MemoryWatchlist()),
            remove_movie=RemoveMovie(MemoryWatchlist()),
            set_movie_seen=SetMovieSeen(MemoryWatchlist()),
            get_profile=GetProfile(MemoryProfile(MemoryFollowing(), MemoryWatchlist())),
            get_movie_details=movie_details_use_case(),
        )
        app = create_app(telemetry.observe_services(services))
        telemetry.instrument_http(app)
        async with httpx.AsyncClient(
            base_url="https://app.test", transport=httpx.ASGITransport(app=app)
        ) as client:
            await client.post("/api/v1/guest-session")
            response = await client.get(
                "/api/v1/people/search?query=SENTINEL_QUERY",
                headers={
                    "Authorization": "SENTINEL_AUTH",
                    "X-Correlation-ID": "SENTINEL_CORRELATION",
                },
            )
            assert response.status_code == 200
            assert (
                await client.get("/api/v1/movies/search?query=SENTINEL_QUERY")
            ).status_code == 200
            admission.error = SearchFailed("quota")
            assert (
                await client.get("/api/v1/movies/search?query=SENTINEL_QUERY")
            ).status_code == 500
            admission.error = SearchFailed("SENTINEL_EXCEPTION")
            assert (
                await client.get("/api/v1/movies/search?query=SENTINEL_QUERY")
            ).status_code == 500
            admission.error = SearchFailed("quota")
            assert (
                await client.get("/api/v1/people/search?query=SENTINEL_QUERY")
            ).status_code == 500
            for query in (
                "?cursor=SENTINEL_CURSOR&direction=older",
                "",
                "?SENTINEL_QUERY=1",
            ):
                assert (await client.get(f"/api/v1/timeline{query}")).status_code == 500
    spans = exporter.get_finished_spans()
    serialized = json.dumps([dict(span.attributes or {}) for span in spans])
    for sentinel in (
        "SENTINEL_QUERY",
        "SENTINEL_PAYLOAD",
        "SENTINEL_AUTH",
        "SENTINEL_CORRELATION",
        "SENTINEL_CURSOR",
        "SENTINEL_EXCEPTION",
        "SENTINEL_TITLE",
        "SENTINEL_OVERVIEW",
        "SENTINEL_PATH",
    ):
        assert sentinel not in serialized
    attributes = [dict(span.attributes or {}) for span in spans]
    assert any(item.get("selected_count") == 1 for item in attributes)
    assert any(item.get("invalid_count") == 1 for item in attributes)
    assert any(item.get("quota_outcome") == "rejected" for item in attributes)
    assert any(item.get("failure_category") == "quota" for item in attributes)
    assert all(
        span.end_time is not None
        and span.start_time is not None
        and span.end_time >= span.start_time
        for span in spans
    )
    trace_ids = [
        span.context.trace_id
        for span in spans
        if span.context is not None and span.name in ("http.search", "people.search")
    ]
    assert len(trace_ids) >= 4 and len(set(trace_ids)) < len(trace_ids)
    assert {"http.movies.search", "movies.search"} <= {s.name for s in spans}
    for name, expected in (
        ("http.timeline.list", ["invalid_cursor", "internal", "invalid_request"]),
        ("timeline.list", ["invalid_cursor", "internal"]),
    ):
        assert [
            (span.attributes or {}).get("failure_category")
            for span in spans
            if span.name == name
        ] == expected
    telemetry.configure_observability(False)


@pytest.mark.parametrize("fails", [False, True])
def test_database_spans_capture_sql_without_parameters_or_connection(
    monkeypatch: pytest.MonkeyPatch, fails: bool
) -> None:
    from sqlalchemy import create_engine, text
    from sqlalchemy.exc import OperationalError

    import lumiere.observability as telemetry

    exporter = InMemorySpanExporter()
    logfire.configure(
        send_to_logfire=False,
        console=False,
        inspect_arguments=False,
        additional_span_processors=[SimpleSpanProcessor(exporter)],
    )
    monkeypatch.setattr(telemetry, "_configure_export", lambda: True)
    telemetry.configure_observability(True)
    engine = create_engine("sqlite:///:memory:", hide_parameters=True)
    telemetry.instrument_database(engine)
    statement = "SELECT :value FROM missing_table" if fails else "SELECT :value"
    with engine.connect() as connection:
        if fails:
            with pytest.raises(OperationalError):
                connection.scalar(text(statement), {"value": "SENTINEL_SQL"})
        else:
            assert (
                connection.scalar(text(statement), {"value": "SENTINEL_SQL"})
                == "SENTINEL_SQL"
            )
    spans = exporter.get_finished_spans()
    serialized = json.dumps([dict(span.attributes or {}) for span in spans])
    expected_sql = "SELECT ? FROM missing_table" if fails else "SELECT ?"
    assert any(
        span.name == "database.query"
        and (span.attributes or {}).get("db.query.text") == expected_sql
        for span in spans
    )
    assert "SENTINEL_SQL" not in serialized and "sqlite:" not in serialized
    engine.dispose()
    telemetry.configure_observability(False)


async def test_telemetry_failure_does_not_block_transport(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import lumiere.observability as telemetry

    def broken(*args: object, **kwargs: object) -> None:
        raise RuntimeError("synthetic exporter outage")

    monkeypatch.setattr(telemetry, "_configure_export", lambda: True)
    telemetry.configure_observability(True)
    monkeypatch.setattr(logfire, "span", broken)
    async with httpx.AsyncClient(
        transport=telemetry.ObservedTransport(
            httpx.MockTransport(lambda _: httpx.Response(200))
        )
    ) as client:
        assert (
            await client.get("https://provider.test/?query=SENTINEL_QUERY")
        ).status_code == 200
    telemetry.configure_observability(False)


def test_people_events_are_sanitized_and_reporter_outage_is_contained(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import lumiere.observability as telemetry
    from lumiere.application.ports.people import PeopleWriteEvent

    exporter = InMemorySpanExporter()
    logfire.configure(
        send_to_logfire=False,
        console=False,
        inspect_arguments=False,
        additional_span_processors=[SimpleSpanProcessor(exporter)],
    )
    monkeypatch.setattr(telemetry, "_configure_export", lambda: True)
    telemetry.configure_observability(True)
    telemetry.record_people_write(PeopleWriteEvent("retry", 4, 2, 1, 17))
    attributes = [
        dict(span.attributes or {})
        for span in exporter.get_finished_spans()
        if span.name == "people.persistence.event"
    ]
    assert any(
        item.get("event_kind") == "retry"
        and item.get("outstanding") == 4
        and item.get("in_flight") == 2
        and item.get("attempt") == 1
        and item.get("duration_ms") == 17
        and item.get("logfire.span_type") == "log"
        for item in attributes
    )

    def broken(*args: object, **kwargs: object) -> None:
        raise RuntimeError("SENTINEL_EXCEPTION")

    monkeypatch.setattr(logfire, "info", broken)
    telemetry.record_people_write(PeopleWriteEvent("retry", 0, 0))
    assert "SENTINEL" not in json.dumps(attributes)
    telemetry.configure_observability(False)


def test_movie_events_are_sanitized_and_reporter_outage_is_contained(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import lumiere.observability as telemetry
    from lumiere.application.ports.persistence import WriteEvent

    exporter = InMemorySpanExporter()
    logfire.configure(
        send_to_logfire=False,
        console=False,
        inspect_arguments=False,
        additional_span_processors=[SimpleSpanProcessor(exporter)],
    )
    monkeypatch.setattr(telemetry, "_configure_export", lambda: True)
    telemetry.configure_observability(True)
    telemetry.record_movies_write(WriteEvent("retry", 4, 2, 1, 17))
    attributes = [
        dict(span.attributes or {})
        for span in exporter.get_finished_spans()
        if span.name == "movies.persistence.event"
    ]
    assert any(
        item.get("event_kind") == "retry"
        and item.get("outstanding") == 4
        and item.get("in_flight") == 2
        and item.get("attempt") == 1
        and item.get("duration_ms") == 17
        and item.get("logfire.span_type") == "log"
        for item in attributes
    )

    def broken(*args: object, **kwargs: object) -> None:
        raise RuntimeError("SENTINEL_EXCEPTION")

    monkeypatch.setattr(logfire, "info", broken)
    telemetry.record_movies_write(WriteEvent("retry", 0, 0))
    assert "SENTINEL" not in json.dumps(attributes)
    telemetry.configure_observability(False)


@pytest.mark.parametrize(
    "category",
    [
        "missing_person",
        "follow_limit",
        "invalid_identity",
        "session",
        "storage",
        "deadline",
    ],
)
async def test_follow_spans_sanitize_identity_and_errors(
    monkeypatch: pytest.MonkeyPatch, category: str
) -> None:
    from uuid import uuid4

    import lumiere.observability as telemetry
    from lumiere.domain.access import GuestContext
    from lumiere.domain.errors import FollowingFailed
    from lumiere.domain.following import FollowingSnapshot, PersonIdentity
    from lumiere.domain.people import CatalogProvider
    from tests.fakes.search import sample_person

    exporter = InMemorySpanExporter()
    logfire.configure(
        send_to_logfire=False,
        console=False,
        inspect_arguments=False,
        additional_span_processors=[SimpleSpanProcessor(exporter)],
    )
    monkeypatch.setattr(telemetry, "_configure_export", lambda: True)
    telemetry.configure_observability(True)

    class Follow:
        async def execute(
            self, identity: PersonIdentity, context: GuestContext
        ) -> FollowingSnapshot:
            raise FollowingFailed(category)

    class Unfollow:
        async def execute(
            self, identity: PersonIdentity, context: GuestContext
        ) -> None:
            raise FollowingFailed(category)

    class List:
        async def execute(self, context: GuestContext) -> FollowingSnapshot:
            return FollowingSnapshot((sample_person(4139, name="SENTINEL_PERSON"),), 3)

    try:
        context = GuestContext(uuid4(), "SENTINEL_IP")
        with pytest.raises(FollowingFailed):
            await telemetry.ObservedFollowPerson(Follow()).execute(
                PersonIdentity(CatalogProvider.TMDB, 4139), context
            )
        with pytest.raises(FollowingFailed):
            await telemetry.ObservedUnfollowPerson(Unfollow()).execute(
                PersonIdentity(CatalogProvider.TMDB, 4139), context
            )
        await telemetry.ObservedListFollowing(List()).execute(context)
        spans = exporter.get_finished_spans()
        assert {s.name for s in spans} >= {
            "following.list",
            "following.follow",
            "following.unfollow",
        }
        attributes = [dict(s.attributes or {}) for s in spans]
        assert any(a.get("failure_category") == category for a in attributes)
        encoded = json.dumps(attributes)
        assert (
            "SENTINEL" not in encoded
            and "4139" not in encoded
            and str(context.profile_id) not in encoded
        )
    finally:
        telemetry.configure_observability(False)


@pytest.mark.parametrize(
    "category",
    [
        "provider_throttled",
        "provider_status",
        "provider_transport",
        "provider_response",
        "provider_oversize",
        "provider_identity_mismatch",
        "provider_credit_conflict",
        "SENTINEL_EXCEPTION",
    ],
)
async def test_hydration_telemetry_sanitizes_events_and_fetch_failures(
    monkeypatch: pytest.MonkeyPatch,
    category: str,
) -> None:
    from uuid import uuid4

    import lumiere.observability as telemetry
    from lumiere.application.ports.filmography import HydrationEvent
    from lumiere.application.provider_dispatch import ProviderDispatch
    from lumiere.domain.access import GuestContext
    from lumiere.domain.errors import HydrationFailed, HydrationThrottled
    from lumiere.domain.following import PersonIdentity
    from lumiere.domain.people import CatalogProvider
    from tests.fakes.hydration import (
        ControlledFilmography,
        ControlledFilmographyCatalog,
        ControlledHydrationClock,
        RecordingAdmission,
    )

    exporter = InMemorySpanExporter()
    logfire.configure(
        send_to_logfire=False,
        console=False,
        inspect_arguments=False,
        additional_span_processors=[SimpleSpanProcessor(exporter)],
    )
    monkeypatch.setattr(telemetry, "_configure_export", lambda: True)
    telemetry.configure_observability(True)
    clock = ControlledHydrationClock()
    catalog = ControlledFilmographyCatalog()
    catalog.errors.append(
        HydrationThrottled(120)
        if category == "provider_throttled"
        else HydrationFailed(category)
    )
    observed_catalog = telemetry.ObservedFilmographyCatalog(catalog)
    admission = RecordingAdmission()
    admission.reject = True
    hydrate = telemetry.ObservedHydrateFilmography(
        ControlledFilmography(clock),
        observed_catalog,
        ProviderDispatch(admission, clock),
        clock,
    )
    identity = PersonIdentity(CatalogProvider.TMDB, 4139)
    context = GuestContext(uuid4(), "SENTINEL_IP")
    try:
        telemetry.record_hydration(HydrationEvent("accepted", 4, 2, 0, 17))
        with pytest.raises(HydrationFailed):
            await observed_catalog.fetch(identity)
        with pytest.raises(SearchFailed, match="quota"):
            await hydrate.execute(identity, context)
        attributes = {
            s.name: dict(s.attributes or {}) for s in exporter.get_finished_spans()
        }
        expected_queue = {
            "event_kind": "accepted",
            "outstanding": 4,
            "in_flight": 2,
            "attempt": 0,
            "duration_ms": 17,
        }
        assert expected_queue.items() <= attributes["filmography.queue"].items()
        assert attributes["filmography.provider"]["failure_category"] == (
            "internal" if category.startswith("SENTINEL") else category
        )
        assert attributes["filmography.hydrate"]["quota_outcome"] == "rejected"
        assert attributes["filmography.hydrate"]["failure_category"] == "quota"
        encoded = json.dumps(attributes)
        assert (
            "SENTINEL" not in encoded
            and "4139" not in encoded
            and str(context.profile_id) not in encoded
        )
    finally:
        telemetry.configure_observability(False)


@pytest.mark.parametrize(
    "category",
    [
        "missing_movie",
        "watchlist_limit",
        "invalid_identity",
        "session",
        "storage",
        "deadline",
    ],
)
async def test_watchlist_and_profile_spans_sanitize_identity_and_errors(
    monkeypatch: pytest.MonkeyPatch, category: str
) -> None:
    from uuid import uuid4

    import lumiere.observability as telemetry
    from lumiere.domain.access import GuestContext
    from lumiere.domain.errors import WatchlistFailed
    from lumiere.domain.following import FollowingSnapshot
    from lumiere.domain.people import CatalogProvider
    from lumiere.domain.profile import ProfileSnapshot
    from lumiere.domain.watchlist import (
        MovieIdentity,
        WatchlistMovie,
        WatchlistSnapshot,
        WatchlistTarget,
    )

    exporter = InMemorySpanExporter()
    logfire.configure(
        send_to_logfire=False,
        console=False,
        inspect_arguments=False,
        additional_span_processors=[SimpleSpanProcessor(exporter)],
    )
    monkeypatch.setattr(telemetry, "_configure_export", lambda: True)
    telemetry.configure_observability(True)

    class Save:
        async def execute(
            self, target: WatchlistTarget, seen: bool, context: GuestContext
        ) -> WatchlistSnapshot:
            raise WatchlistFailed(category)

    class Remove:
        async def execute(self, target: WatchlistTarget, context: GuestContext) -> None:
            raise WatchlistFailed(category)

    class SetSeen:
        async def execute(
            self, target: WatchlistTarget, seen: bool, context: GuestContext
        ) -> None:
            raise TimeoutError()

    class Profile:
        def __init__(self, error: Exception | None) -> None:
            self.error = error

        async def execute(self, context: GuestContext) -> ProfileSnapshot:
            if self.error:
                raise self.error
            movie = WatchlistMovie(
                CatalogProvider.TMDB,
                122906,
                "SENTINEL_TITLE",
                date(2013, 1, 1),
                None,
                "SENTINEL_OVERVIEW",
                True,
                1,
            )
            return ProfileSnapshot(
                FollowingSnapshot((), 3), WatchlistSnapshot((movie,), 10)
            )

    try:
        context = GuestContext(uuid4(), "SENTINEL_IP")
        with pytest.raises(WatchlistFailed):
            await telemetry.ObservedSaveMovie(Save()).execute(
                MovieIdentity(CatalogProvider.TMDB, 122906), True, context
            )
        with pytest.raises(WatchlistFailed):
            await telemetry.ObservedRemoveMovie(Remove()).execute(
                MovieIdentity(CatalogProvider.TMDB, 122906), context
            )
        with pytest.raises(TimeoutError):
            await telemetry.ObservedSetMovieSeen(SetSeen()).execute(
                MovieIdentity(CatalogProvider.TMDB, 122906), True, context
            )
        await telemetry.ObservedGetProfile(Profile(None)).execute(context)
        with pytest.raises(SearchFailed):
            await telemetry.ObservedGetProfile(
                Profile(SearchFailed("storage"))
            ).execute(context)
        spans = exporter.get_finished_spans()
        assert {s.name for s in spans} >= {
            "watchlist.save",
            "watchlist.remove",
            "watchlist.set_seen",
            "profile.get",
        }
        by_name = {s.name: dict(s.attributes or {}) for s in spans}
        assert by_name["watchlist.remove"].get("failure_category") == category
        assert by_name["watchlist.set_seen"].get("failure_category") == "deadline"
        attributes = [dict(s.attributes or {}) for s in spans]
        assert any(a.get("failure_category") == category for a in attributes)
        assert any(a.get("failure_category") == "storage" for a in attributes)
        encoded = json.dumps(attributes)
        assert (
            "SENTINEL" not in encoded
            and "122906" not in encoded
            and str(context.profile_id) not in encoded
        )
    finally:
        telemetry.configure_observability(False)


async def test_http_span_records_photo_attributes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import lumiere.observability as telemetry

    exporter = InMemorySpanExporter()
    logfire.configure(
        send_to_logfire=False,
        console=False,
        inspect_arguments=False,
        additional_span_processors=[SimpleSpanProcessor(exporter)],
    )
    monkeypatch.setattr(telemetry, "_configure_export", lambda: True)
    telemetry.configure_observability(True)

    async def stub(scope: Scope, receive: Receive, send: Send) -> None:
        state = scope.setdefault("state", {})
        state.update(
            upload_ms=120,
            image_bytes=4096,
            image_format="jpeg",
            failure_category="payload_too_large",
            filename="SENTINEL_NAME.jpg",
        )
        await send({"type": "http.response.start", "status": 413, "headers": []})
        await send({"type": "http.response.body", "body": b""})

    try:
        async with httpx.AsyncClient(
            base_url="https://app.test",
            transport=httpx.ASGITransport(app=telemetry.HttpTelemetry(stub)),
        ) as client:
            await client.post("/api/v1/movies/search", files={"image": b"x"})
            await client.get("/api/v1/movies/search", params={"query": "x"})
        spans = {
            s.name: dict(s.attributes or {}) for s in exporter.get_finished_spans()
        }
        photo = spans["http.movies.search_photo"]
        assert photo["upload_ms"] == 120
        assert photo["image_bytes"] == 4096
        assert photo["image_format"] == "jpeg"
        assert photo["failure_category"] == "payload_too_large"
        assert "filename" not in photo
        assert "SENTINEL" not in json.dumps(spans, default=str)
        assert "http.movies.search" in spans
    finally:
        telemetry.configure_observability(False)


async def test_http_spans_name_watchlist_and_profile(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import lumiere.observability as telemetry

    exporter = InMemorySpanExporter()
    logfire.configure(
        send_to_logfire=False,
        console=False,
        inspect_arguments=False,
        additional_span_processors=[SimpleSpanProcessor(exporter)],
    )
    monkeypatch.setattr(telemetry, "_configure_export", lambda: True)
    telemetry.configure_observability(True)
    admission = FakeAdmission()
    policy = UsagePolicy(
        100, 100, 100, 100, 100, 100, 100, 100, 100, 100, 100, 100, 100, 100, 100, 100
    )
    following = MemoryFollowing()
    services = HttpServices(
        SearchPeople(
            FakeCatalog(), AdmittingGate(admission, FakeClock()), FakePeopleQueue()
        ),
        GuestIdentityService(MemoryAccess(), policy),
        b"synthetic-key",
        search_movies=SearchMovies(
            FakeMovieCatalog(), AdmittingGate(admission, FakeClock()), FakeMoviesQueue()
        ),
        search_movie_extract=SearchMovieExtract(
            FakeTitleExtractor(),
            FakeAdmission(),
            FakeClock(),
            FakeMovieCatalog(),
            AdmittingGate(FakeAdmission()),
            FakeMoviesQueue(),
        ),
        list_following=ListFollowing(following),
        follow_person=FollowPerson(following, RecordingFilmographyQueue()),
        unfollow_person=UnfollowPerson(following),
        list_timeline=RejectedTimeline(),
        save_movie=SaveMovie(MemoryWatchlist()),
        remove_movie=RemoveMovie(MemoryWatchlist()),
        set_movie_seen=SetMovieSeen(MemoryWatchlist()),
        get_profile=GetProfile(MemoryProfile(following, MemoryWatchlist())),
        get_movie_details=movie_details_use_case(),
    )
    app = create_app(telemetry.observe_services(services))
    telemetry.instrument_http(app)
    try:
        async with httpx.AsyncClient(
            base_url="https://app.test", transport=httpx.ASGITransport(app=app)
        ) as client:
            await client.post("/api/v1/guest-session")
            assert (await client.get("/api/v1/profile")).status_code == 200
            assert (
                await client.post(
                    "/api/v1/watchlist",
                    json={"provider": "tmdb", "provider_id": 122906, "seen": False},
                )
            ).status_code == 500
            assert (
                await client.post(
                    "/api/v1/watchlist",
                    json={
                        "provider": "tmdb",
                        "provider_id": 122906,
                        "seen": "SENTINEL",
                    },
                )
            ).status_code == 500
            assert (
                await client.request(
                    "DELETE",
                    "/api/v1/watchlist",
                    json={"provider": "tmdb", "provider_id": 122906},
                )
            ).status_code == 204
            assert (
                await client.patch(
                    "/api/v1/watchlist",
                    json={"provider": "tmdb", "provider_id": 122906, "seen": True},
                )
            ).status_code == 204
        spans = {s.name: [] for s in exporter.get_finished_spans()}
        for span in exporter.get_finished_spans():
            spans[span.name].append(dict(span.attributes or {}))
        assert {
            "http.profile.get",
            "profile.get",
            "http.watchlist.save",
            "watchlist.save",
            "http.watchlist.remove",
            "watchlist.remove",
            "http.watchlist.set_seen",
            "watchlist.set_seen",
        } <= set(spans)
        assert len(spans["http.watchlist.save"]) == 2
        assert (
            len(spans["http.watchlist.remove"])
            == len(spans["http.watchlist.set_seen"])
            == 1
        )
        assert [a.get("failure_category") for a in spans["http.watchlist.save"]] == [
            "session",
            "invalid_identity",
        ]
        assert "SENTINEL" not in json.dumps(spans) and "122906" not in json.dumps(spans)
    finally:
        telemetry.configure_observability(False)


async def test_note_search_span_has_only_allowlisted_attributes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import lumiere.observability as telemetry
    from lumiere.application.use_cases.search_movie_extract import SearchMovieExtract
    from tests.fakes.movie_note import FakeTitleExtractor

    exporter = InMemorySpanExporter()
    logfire.configure(
        send_to_logfire=False,
        console=False,
        inspect_arguments=False,
        add_baggage_to_attributes=False,
        additional_span_processors=[SimpleSpanProcessor(exporter)],
    )
    monkeypatch.setattr(telemetry, "_configure_export", lambda: True)
    telemetry.configure_observability(True)
    note = "SENTINEL_NOTE " + "x" * 40
    context = GuestContext(uuid4(), "SENTINEL_IP")
    extractor = FakeTitleExtractor(("SENTINEL_TITLE", "Whiplash", "Parasite"))
    admission = FakeAdmission()
    catalog = FakeMovieCatalog(
        pages={"Whiplash": (sample_movie(1, title="SENTINEL_MOVIE"),)}
    )
    search = telemetry.ObservedMovieExtractSearch(
        SearchMovieExtract(
            extractor,
            admission,
            FakeClock(),
            catalog,
            AdmittingGate(admission),
            FakeMoviesQueue(),
        )
    )
    result = await search.execute(note, context)
    assert len(result.movies) == 1 and len(result.extracted_titles) == 3
    extractor.error = RuntimeError("SENTINEL_EXCEPTION")
    with pytest.raises(SearchFailed):
        await search.execute(note, context)
    spans = [s for s in exporter.get_finished_spans() if s.name == "movies.search_note"]
    assert len(spans) == 2
    attributes = [dict(span.attributes or {}) for span in spans]
    assert attributes[0].get("selected_count") == 1
    assert attributes[0].get("extracted_count") == 3
    assert attributes[0].get("quota_outcome") == "admitted"
    assert attributes[1].get("failure_category") == "provider"
    assert attributes[1].get("quota_outcome") == "failed"
    serialized = json.dumps(attributes)
    for sentinel in (
        "SENTINEL_NOTE",
        "SENTINEL_TITLE",
        "SENTINEL_MOVIE",
        "SENTINEL_EXCEPTION",
        "SENTINEL_IP",
    ):
        assert sentinel not in serialized


async def test_photo_search_span_name_and_counts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import lumiere.observability as telemetry
    from lumiere.application.use_cases.search_movie_extract import SearchMovieExtract
    from lumiere.domain.movie_photo import MoviePhoto
    from tests.fakes.movie_note import FakeTitleExtractor

    exporter = InMemorySpanExporter()
    logfire.configure(
        send_to_logfire=False,
        console=False,
        inspect_arguments=False,
        add_baggage_to_attributes=False,
        additional_span_processors=[SimpleSpanProcessor(exporter)],
    )
    monkeypatch.setattr(telemetry, "_configure_export", lambda: True)
    telemetry.configure_observability(True)
    try:
        photo = MoviePhoto(b"\xff\xd8\xffSENTINEL_IMAGE", "image/jpeg")
        extractor = FakeTitleExtractor(("SENTINEL_TITLE", "Whiplash"))
        admission = FakeAdmission()
        catalog = FakeMovieCatalog(
            pages={"Whiplash": (sample_movie(1, title="SENTINEL_MOVIE"),)}
        )
        search = telemetry.ObservedMovieExtractSearch(
            SearchMovieExtract(
                extractor,
                admission,
                FakeClock(),
                catalog,
                AdmittingGate(admission),
                FakeMoviesQueue(),
            )
        )
        await search.execute(photo, GuestContext(uuid4(), "SENTINEL_IP"))
        extractor.error = RuntimeError("SENTINEL_EXCEPTION")
        with pytest.raises(SearchFailed):
            await search.execute(photo, GuestContext(uuid4(), "SENTINEL_IP"))
        finished = exporter.get_finished_spans()
        assert [s.name for s in finished if s.name.startswith("movies.")] == [
            "movies.search_photo",
            "movies.search_photo",
        ]
        attributes = [
            dict(s.attributes or {})
            for s in finished
            if s.name == "movies.search_photo"
        ]
        assert attributes[0].get("selected_count") == 1
        assert attributes[0].get("extracted_count") == 2
        assert attributes[0].get("quota_outcome") == "admitted"
        assert attributes[1].get("failure_category") == "provider"
        assert "SENTINEL" not in json.dumps(attributes, default=str)
    finally:
        telemetry.configure_observability(False)


def test_observe_services_wraps_note_search() -> None:
    import lumiere.observability as telemetry
    from lumiere.application.use_cases.search_movie_extract import SearchMovieExtract
    from tests.fakes.movie_note import FakeTitleExtractor

    note_search = SearchMovieExtract(
        FakeTitleExtractor(),
        FakeAdmission(),
        FakeClock(),
        FakeMovieCatalog(),
        AdmittingGate(FakeAdmission()),
        FakeMoviesQueue(),
    )
    services = HttpServices(
        SearchPeople(
            FakeCatalog(),
            AdmittingGate(FakeAdmission(), FakeClock()),
            FakePeopleQueue(),
        ),
        GuestIdentityService(MemoryAccess(), UsagePolicy(*(100 for _ in range(16)))),
        b"synthetic-key",
        search_movies=SearchMovies(
            FakeMovieCatalog(),
            AdmittingGate(FakeAdmission(), FakeClock()),
            FakeMoviesQueue(),
        ),
        search_movie_extract=note_search,
        list_following=ListFollowing(MemoryFollowing()),
        follow_person=FollowPerson(MemoryFollowing(), RecordingFilmographyQueue()),
        unfollow_person=UnfollowPerson(MemoryFollowing()),
        list_timeline=RejectedTimeline(),
        save_movie=SaveMovie(MemoryWatchlist()),
        remove_movie=RemoveMovie(MemoryWatchlist()),
        set_movie_seen=SetMovieSeen(MemoryWatchlist()),
        get_profile=GetProfile(MemoryProfile(MemoryFollowing(), MemoryWatchlist())),
        get_movie_details=movie_details_use_case(),
    )
    observed = telemetry.observe_services(services).search_movie_extract
    assert isinstance(observed, telemetry.ObservedMovieExtractSearch)
    assert observed.inner is note_search


async def test_timeline_search_spans_record_query_presence_cache_and_provider(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import lumiere.observability as telemetry
    from lumiere.adapters.inbound.http.timeline_cursor import (
        Base64TimelineCursorCodec,
    )
    from lumiere.application.query_embeddings import CachedQueryEmbedder
    from lumiere.application.use_cases.list_timeline import ListTimeline
    from lumiere.domain.timeline import TimelineWindow
    from tests.fakes.timeline import NoEmbedder, StubTimeline

    class ScriptedEmbedder:
        def __init__(self) -> None:
            self.fail = False

        async def embed_query(self, text: str) -> tuple[float, ...]:
            if self.fail:
                raise RuntimeError("SENTINEL_EXCEPTION")
            return (1.0, 0.0)

        async def embed_documents(
            self, texts: Sequence[str]
        ) -> list[tuple[float, ...]]:
            raise AssertionError

    exporter = InMemorySpanExporter()
    logfire.configure(
        send_to_logfire=False,
        console=False,
        inspect_arguments=False,
        additional_span_processors=[SimpleSpanProcessor(exporter)],
    )
    monkeypatch.setattr(telemetry, "_configure_export", lambda: True)
    telemetry.configure_observability(True)
    store = StubTimeline(TimelineWindow((), False, False, date(2026, 1, 2), None))
    model = ScriptedEmbedder()
    cached = CachedQueryEmbedder(model, observe=telemetry.observe_query_embedding)
    searching = telemetry.ObservedListTimeline(
        ListTimeline(store, Base64TimelineCursorCodec(), cached)
    )
    plain = telemetry.ObservedListTimeline(
        ListTimeline(store, Base64TimelineCursorCodec(), NoEmbedder())
    )
    context = GuestContext(uuid4(), "SENTINEL_IP")
    try:
        await searching.execute(TimelineRequest(q="SENTINEL_QUERY one"), context)
        await searching.execute(TimelineRequest(q="SENTINEL_QUERY one"), context)
        model.fail = True
        with pytest.raises(TimelineFailed, match="provider"):
            await searching.execute(TimelineRequest(q="SENTINEL_QUERY two"), context)
        await plain.execute(TimelineRequest(), context)
        spans = exporter.get_finished_spans()
        timeline = [
            dict(span.attributes or {})
            for span in spans
            if span.name == "timeline.list"
        ]
        assert [item.get("query_present") for item in timeline] == [
            True,
            True,
            True,
            False,
        ]
        assert [item.get("failure_category") for item in timeline] == [
            None,
            None,
            "provider",
            None,
        ]
        embedding = [
            dict(span.attributes or {})
            for span in spans
            if span.name == "timeline.query_embedding"
        ]
        # A failed miss is observed too, so provider failures are visible.
        assert [item.get("cache_hit") for item in embedding] == [False, True, False]
        assert all(isinstance(item.get("duration_ms"), int) for item in embedding)
        serialized = json.dumps([dict(span.attributes or {}) for span in spans])
        assert "SENTINEL" not in serialized
    finally:
        telemetry.configure_observability(False)


def test_embedding_pass_span_records_only_counts_outcome_and_duration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import lumiere.observability as telemetry
    from lumiere.application.ports.overview_embeddings import (
        EmbeddingPassObservation,
    )

    exporter = InMemorySpanExporter()
    logfire.configure(
        send_to_logfire=False,
        console=False,
        inspect_arguments=False,
        additional_span_processors=[SimpleSpanProcessor(exporter)],
    )
    monkeypatch.setattr(telemetry, "_configure_export", lambda: True)
    telemetry.configure_observability(True)
    try:
        for observation in (
            EmbeddingPassObservation("succeeded", 3, 2, 17),
            EmbeddingPassObservation("failed", 5, 0, 30001),
            EmbeddingPassObservation("cancelled", 0, 0, 4),
        ):
            with telemetry.observe_embedding_pass(observation):
                pass
        spans = [
            dict(span.attributes or {})
            for span in exporter.get_finished_spans()
            if span.name == "embeddings.pass"
        ]
        ours = [
            {
                key: value
                for key, value in span.items()
                if not key.startswith(("logfire.", "code."))
            }
            for span in spans
        ]
        assert ours == [
            {"outcome": "succeeded", "pending": 3, "embedded": 2, "duration_ms": 17},
            {"outcome": "failed", "pending": 5, "embedded": 0, "duration_ms": 30001},
            {"outcome": "cancelled", "pending": 0, "embedded": 0, "duration_ms": 4},
        ]
    finally:
        telemetry.configure_observability(False)


def test_movie_credits_pass_span_records_counts_outcome_and_duration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import lumiere.observability as telemetry
    from lumiere.application.ports.movie_credits import MovieCreditsPassObservation

    exporter = InMemorySpanExporter()
    logfire.configure(
        send_to_logfire=False,
        console=False,
        inspect_arguments=False,
        additional_span_processors=[SimpleSpanProcessor(exporter)],
    )
    monkeypatch.setattr(telemetry, "_configure_export", lambda: True)
    telemetry.configure_observability(True)
    try:
        for observation in (
            MovieCreditsPassObservation("succeeded", 3, 25, 1, 0, 0, 400, 900, 17),
            MovieCreditsPassObservation(
                "stopped", 1, 9, 0, 1, 1, 90, 200, 30001, 3, "timeout"
            ),
            MovieCreditsPassObservation(
                "bogus",  # type: ignore[arg-type]
                0,
                0,
                0,
                0,
                0,
                0,
                0,
                4,
                1,
                "secret detail",
            ),
        ):
            with telemetry.observe_movie_credits_pass(observation):
                pass
        spans = [
            dict(span.attributes or {})
            for span in exporter.get_finished_spans()
            if span.name == "movie_credits.pass"
        ]
        ours = [
            {
                key: value
                for key, value in span.items()
                if not key.startswith(("logfire.", "code."))
            }
            for span in spans
        ]
        keys = (
            "batches",
            "hydrated",
            "permanent_failures",
            "temporary_failures",
            "struck_out",
            "people",
            "credits",
            "duration_ms",
        )
        assert ours == [
            {
                "outcome": "succeeded",
                **dict(zip(keys, (3, 25, 1, 0, 0, 400, 900, 17))),
                "write_failures": 0,
            },
            {
                "outcome": "stopped",
                **dict(zip(keys, (1, 9, 0, 1, 1, 90, 200, 30001))),
                "write_failures": 3,
                "write_failure": "timeout",
            },
            {
                "outcome": "internal",
                **dict(zip(keys, (0, 0, 0, 0, 0, 0, 0, 4))),
                "write_failures": 1,
                "write_failure": "internal",
            },
        ]
    finally:
        telemetry.configure_observability(False)


def test_movie_credits_batch_span_records_counts_outcome_and_durations(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import lumiere.observability as telemetry
    from lumiere.application.ports.movie_credits import MovieCreditsBatchObservation

    exporter = InMemorySpanExporter()
    logfire.configure(
        send_to_logfire=False,
        console=False,
        inspect_arguments=False,
        additional_span_processors=[SimpleSpanProcessor(exporter)],
    )
    monkeypatch.setattr(telemetry, "_configure_export", lambda: True)
    telemetry.configure_observability(True)
    counts = {
        "movies": 10,
        "hydrated": 9,
        "permanent_failures": 1,
        "temporary_failures": 0,
        "struck_out": 0,
        "people": 230,
        "credits": 240,
        "write_failures": 1,
        "select_ms": 220,
        "fetch_ms": 1300,
        "write_ms": 4100,
        "duration_ms": 5650,
    }
    try:
        for observation in (
            MovieCreditsBatchObservation(
                outcome="written", write_failure="timeout", **counts
            ),
            MovieCreditsBatchObservation(outcome="empty"),
            MovieCreditsBatchObservation(
                outcome="bogus",  # type: ignore[arg-type]
                write_failure="secret detail",
            ),
        ):
            with telemetry.observe_movie_credits_batch(observation):
                pass
        ours = [
            {
                key: value
                for key, value in dict(span.attributes or {}).items()
                if not key.startswith(("logfire.", "code."))
            }
            for span in exporter.get_finished_spans()
            if span.name == "movie_credits.batch"
        ]
        zeros = dict.fromkeys(counts, 0)
        assert ours == [
            {"outcome": "written", **counts, "write_failure": "timeout"},
            {"outcome": "empty", **zeros},
            {"outcome": "internal", **zeros, "write_failure": "internal"},
        ]
    finally:
        telemetry.configure_observability(False)


EMBEDDING_MODEL = "fixture-embedding-model"


def fixture_text_embedder(failing: Callable[[], bool] = lambda: False) -> TextEmbedder:
    """The real adapter over a mock gateway: one 1536-dimension vector per input."""

    def handler(request: httpx2.Request) -> httpx2.Response:
        if failing():
            return httpx2.Response(500, json={"error": {"message": "unavailable"}})
        inputs = json.loads(request.content)["input"]
        count = 1 if isinstance(inputs, str) else len(inputs)
        return httpx2.Response(
            200,
            json={
                "object": "list",
                "data": [
                    {"object": "embedding", "index": index, "embedding": [1.0] * 1536}
                    for index in range(count)
                ],
                "model": EMBEDDING_MODEL,
                "usage": {"prompt_tokens": 1, "total_tokens": 1},
            },
        )

    return build_text_embedder(
        EMBEDDING_MODEL,
        "http://gw.test/v1",
        "synthetic",
        http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(handler)),
    )


def span_id(span: ReadableSpan) -> int | None:
    return span.context.span_id if span.context is not None else None


def configure_exporter(
    monkeypatch: pytest.MonkeyPatch, telemetry: ModuleType
) -> InMemorySpanExporter:
    exporter = InMemorySpanExporter()
    logfire.configure(
        send_to_logfire=False,
        console=False,
        inspect_arguments=False,
        additional_span_processors=[SimpleSpanProcessor(exporter)],
    )
    monkeypatch.setattr(telemetry, "_configure_export", lambda: True)
    telemetry.configure_observability(True)
    return exporter


async def test_embedding_pass_span_encloses_its_queries_and_provider_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import lumiere.observability as telemetry
    from lumiere.application.overview_embedding_worker import OverviewEmbeddingWorker
    from lumiere.application.ports.overview_embeddings import PendingOverview
    from tests.fakes.embeddings import MemoryOverviewEmbeddings

    class QueriedOverviews(MemoryOverviewEmbeddings):
        """Each repository call opens a database span, as instrument_database does."""

        @override
        async def pending(
            self, limit: int, character_budget: int
        ) -> list[PendingOverview]:
            with telemetry.safe_span("database.query"):
                return await super().pending(limit, character_budget)

        @override
        async def store(self, embeddings: Sequence[tuple[int, Embedding]]) -> int:
            with telemetry.safe_span("database.query"):
                return await super().store(embeddings)

    exporter = configure_exporter(monkeypatch, telemetry)
    worker = OverviewEmbeddingWorker(
        QueriedOverviews(
            [PendingOverview(1, "SENTINEL_OVERVIEW one"), PendingOverview(2, "two")]
        ),
        fixture_text_embedder(),
        observe=telemetry.observe_embedding_pass,
    )
    worker.start()
    try:
        worker.request()
        async with asyncio.timeout(2):
            while not any(
                span.name == "embeddings.pass" for span in exporter.get_finished_spans()
            ):
                await asyncio.sleep(0.01)
        spans = exporter.get_finished_spans()
        [root] = [span for span in spans if span.name == "embeddings.pass"]
        assert root.parent is None
        assert (root.attributes or {}).get("embedded") == 2
        children = [
            span.name
            for span in spans
            if span.parent is not None and span.parent.span_id == span_id(root)
        ]
        assert children == [
            "database.query",
            f"embeddings {EMBEDDING_MODEL}",
            "database.query",
        ]
        [call] = [span for span in spans if span.name.startswith("embeddings ")]
        assert (call.attributes or {}).get("inputs_count") == 2
        serialized = json.dumps([dict(span.attributes or {}) for span in spans])
        assert "SENTINEL" not in serialized
    finally:
        await worker.close()
        telemetry.configure_observability(False)


async def test_query_embedding_span_encloses_the_provider_call_on_a_miss(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import lumiere.observability as telemetry
    from lumiere.adapters.inbound.http.timeline_cursor import (
        Base64TimelineCursorCodec,
    )
    from lumiere.application.query_embeddings import CachedQueryEmbedder
    from lumiere.application.use_cases.list_timeline import ListTimeline
    from lumiere.domain.timeline import TimelineWindow
    from tests.fakes.timeline import StubTimeline

    exporter = configure_exporter(monkeypatch, telemetry)
    store = StubTimeline(TimelineWindow((), False, False, date(2026, 1, 2), None))
    searching = telemetry.ObservedListTimeline(
        ListTimeline(
            store,
            Base64TimelineCursorCodec(),
            CachedQueryEmbedder(
                fixture_text_embedder(), observe=telemetry.observe_query_embedding
            ),
        )
    )
    context = GuestContext(uuid4(), "SENTINEL_IP")
    try:
        await searching.execute(TimelineRequest(q="SENTINEL_QUERY"), context)
        await searching.execute(TimelineRequest(q="SENTINEL_QUERY"), context)
        spans = exporter.get_finished_spans()
        by_id = {span_id(span): span for span in spans}

        def ancestry(name: str) -> list[list[str]]:
            chains: list[list[str]] = []
            for span in spans:
                if span.name != name:
                    continue
                chain: list[str] = []
                current: ReadableSpan | None = span
                while current is not None:
                    chain.append(current.name)
                    parent = current.parent
                    current = by_id.get(parent.span_id) if parent else None
                chains.append(chain)
            return chains

        assert ancestry(f"embeddings {EMBEDDING_MODEL}") == [
            [
                f"embeddings {EMBEDDING_MODEL}",
                "timeline.query_embedding",
                "timeline.list",
            ]
        ]
        assert ancestry("timeline.query_embedding") == [
            ["timeline.query_embedding", "timeline.list"],
            ["timeline.query_embedding", "timeline.list"],
        ]
        serialized = json.dumps([dict(span.attributes or {}) for span in spans])
        assert "SENTINEL" not in serialized
    finally:
        telemetry.configure_observability(False)


@pytest.mark.parametrize(
    ("method", "path", "category", "name", "recorded"),
    [
        ("GET", "/api/v1/movies/550", None, "http.movies.details", None),
        ("GET", "/api/v1/movies/550", "not_found", "http.movies.details", "not_found"),
        (
            "GET",
            "/api/v1/movies/abc",
            "invalid_request",
            "http.movies.details",
            "invalid_request",
        ),
        ("GET", "/api/v1/movies/search", None, "http.movies.search", None),
        ("POST", "/api/v1/movies/550", None, "http.other", None),
    ],
)
async def test_movie_details_requests_get_their_own_http_span(
    monkeypatch: pytest.MonkeyPatch,
    method: str,
    path: str,
    category: str | None,
    name: str,
    recorded: str | None,
) -> None:
    import lumiere.observability as telemetry

    exporter = InMemorySpanExporter()
    logfire.configure(
        send_to_logfire=False,
        console=False,
        inspect_arguments=False,
        additional_span_processors=[SimpleSpanProcessor(exporter)],
    )
    monkeypatch.setattr(telemetry, "_configure_export", lambda: True)
    telemetry.configure_observability(True)

    async def app(scope: Scope, receive: Receive, send: Send) -> None:
        if category:
            scope.setdefault("state", {})["failure_category"] = category
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b""})

    async def receive() -> Message:
        return {"type": "http.request", "body": b""}

    async def send(_message: Message) -> None:
        return None

    scope: Scope = {"type": "http", "method": method, "path": path, "state": {}}
    await telemetry.HttpTelemetry(app)(scope, receive, send)
    spans = [s for s in exporter.get_finished_spans() if s.name.startswith("http.")]
    assert [s.name for s in spans] == [name]
    assert (spans[0].attributes or {}).get("failure_category") == recorded
    telemetry.configure_observability(False)


async def _details_span(
    monkeypatch: pytest.MonkeyPatch, state: dict[str, object]
) -> dict[str, object]:
    import lumiere.observability as telemetry

    exporter = InMemorySpanExporter()
    logfire.configure(
        send_to_logfire=False,
        console=False,
        inspect_arguments=False,
        additional_span_processors=[SimpleSpanProcessor(exporter)],
    )
    monkeypatch.setattr(telemetry, "_configure_export", lambda: True)
    telemetry.configure_observability(True)

    async def app(scope: Scope, receive: Receive, send: Send) -> None:
        scope.setdefault("state", {}).update(state)
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b""})

    async def receive() -> Message:
        return {"type": "http.request", "body": b""}

    async def send(_message: Message) -> None:
        return None

    scope: Scope = {
        "type": "http",
        "method": "GET",
        "path": "/api/v1/movies/550",
        "state": {},
    }
    try:
        await telemetry.HttpTelemetry(app)(scope, receive, send)
    finally:
        telemetry.configure_observability(False)
    [span] = [s for s in exporter.get_finished_spans() if s.name.startswith("http.")]
    assert span.name == "http.movies.details"
    return dict(span.attributes or {})


async def test_http_details_span_records_credits_source_and_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    attributes = await _details_span(
        monkeypatch,
        {"credits_source": "fallback", "credits_fallback": "provider_status"},
    )
    assert attributes.get("credits_source") == "fallback"
    assert attributes.get("credits_fallback") == "provider_status"
    for category in ("cooldown", "deadline", "closed", "quota", "provider_not_found"):
        attributes = await _details_span(
            monkeypatch, {"credits_source": "fallback", "credits_fallback": category}
        )
        assert attributes.get("credits_fallback") == category
    attributes = await _details_span(monkeypatch, {"credits_source": "provider"})
    assert attributes.get("credits_source") == "provider"
    assert "credits_fallback" not in attributes


async def test_unknown_fallback_category_becomes_internal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    attributes = await _details_span(
        monkeypatch,
        {"credits_source": "SENTINEL_SOURCE", "credits_fallback": "SENTINEL_TEXT"},
    )
    assert attributes.get("credits_fallback") == "internal"
    assert "credits_source" not in attributes
    assert "SENTINEL" not in json.dumps(attributes)
