import asyncio
from typing import cast
from uuid import uuid4

import httpx
import pytest

from lumiere.adapters.inbound.http.deps import HttpServices
from lumiere.adapters.outbound.persistence.pools import PoolRegistry
from lumiere.application.movie_credits_writer import MovieCreditsWriter
from lumiere.application.movies_writer import MoviesWriter
from lumiere.application.people_writer import PeopleWriter
from lumiere.application.use_cases.following import (
    FollowPerson,
    ListFollowing,
    UnfollowPerson,
)
from lumiere.application.use_cases.guest_identity import GuestIdentityService
from lumiere.application.use_cases.movie_details import GetMovieDetails
from lumiere.application.use_cases.profile import GetProfile
from lumiere.application.use_cases.search_movie_extract import SearchMovieExtract
from lumiere.application.use_cases.search_movies import SearchMovies
from lumiere.application.use_cases.search_people import SearchPeople
from lumiere.application.use_cases.usage_admission import UsageAdmissionService
from lumiere.application.use_cases.watchlist import RemoveMovie, SaveMovie, SetMovieSeen
from lumiere.bootstrap import AppContainer
from lumiere.domain.access import GuestContext, UsagePolicy
from lumiere.domain.errors import SearchFailed
from tests.fakes.accounting import ControlledAccess
from tests.fakes.embeddings import idle_embedding_worker, synthetic_text_embedder
from tests.fakes.following import MemoryFollowing
from tests.fakes.gate import AdmittingGate
from tests.fakes.hydration import controlled_hydrator
from tests.fakes.movie_credits import MemoryMovieCredits, idle_movie_credits_worker
from tests.fakes.movie_details import StubMovieDetails
from tests.fakes.movie_note import FakeTitleExtractor, synthetic_title_extractor
from tests.fakes.movie_search import (
    ControlledMoviesPersistence,
    FakeMovieCatalog,
    FakeMoviesQueue,
    sample_movie,
)
from tests.fakes.people import ControlledPeoplePersistence
from tests.fakes.profile import MemoryProfile
from tests.fakes.search import FakeAdmission, FakeCatalog, FakeClock, sample_person
from tests.fakes.timeline import UnexpectedTimeline
from tests.fakes.watchlist import MemoryWatchlist

POLICY = UsagePolicy(*(100 for _ in range(16)))


class PoolsProbe:
    def __init__(
        self,
        access: ControlledAccess,
        people: ControlledPeoplePersistence,
        movies: ControlledMoviesPersistence,
    ) -> None:
        self.access, self.people, self.movies = access, people, movies
        self.closed = False
        self.calls = 0

    async def close(self) -> None:
        assert not self.access.active and not self.people.active_session_tokens
        assert not self.movies.active_session_tokens
        self.closed = True
        self.calls += 1


def container_for(
    access: ControlledAccess,
    people: ControlledPeoplePersistence,
    movies: ControlledMoviesPersistence | None = None,
) -> tuple[AppContainer, PoolsProbe]:
    movies = movies or ControlledMoviesPersistence()
    admission = UsageAdmissionService(access, POLICY, shutdown_timeout=0.03)
    writer = PeopleWriter(people, shutdown_timeout=0.03)
    movies_writer = MoviesWriter(movies, shutdown_timeout=0.03)
    pools = PoolsProbe(access, people, movies)
    hydration = controlled_hydrator(admission)
    services = HttpServices(
        SearchPeople(FakeCatalog(), AdmittingGate(admission, FakeClock()), writer),
        GuestIdentityService(access, POLICY),
        b"synthetic-test-key",
        search_movies=SearchMovies(
            FakeMovieCatalog(),
            AdmittingGate(FakeAdmission(), FakeClock()),
            movies_writer,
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
        follow_person=FollowPerson(MemoryFollowing(), hydration),
        unfollow_person=UnfollowPerson(MemoryFollowing()),
        list_timeline=UnexpectedTimeline(),
        save_movie=SaveMovie(MemoryWatchlist()),
        remove_movie=RemoveMovie(MemoryWatchlist()),
        set_movie_seen=SetMovieSeen(MemoryWatchlist()),
        get_profile=GetProfile(MemoryProfile(MemoryFollowing(), MemoryWatchlist())),
        get_movie_details=GetMovieDetails(StubMovieDetails()),
    )
    return AppContainer(
        services,
        httpx.AsyncClient(),
        cast(PoolRegistry, pools),
        admission,
        writer,
        hydration,
        movies_writer,
        synthetic_title_extractor(),
        synthetic_text_embedder(),
        idle_embedding_worker(),
        idle_movie_credits_worker(),
        MovieCreditsWriter(MemoryMovieCredits()),
    ), pools


async def test_both_writers_finish_before_pool_disposal_and_close_is_repeatable() -> (
    None
):
    access, people = ControlledAccess(), ControlledPeoplePersistence()
    container, pools = container_for(access, people)
    await container.startup()
    access.allow_flush.clear()
    people.allow_commit.clear()
    await container.admission.admit_and_charge(
        GuestContext(uuid4(), "synthetic"), FakeClock().now()
    )
    assert container.people_writer.enqueue((sample_person(),))
    await asyncio.wait_for(
        asyncio.gather(access.entered.wait(), people.committing.wait()), 1
    )
    await asyncio.wait_for(container.close(), 0.5)
    await container.close()
    assert pools.closed and container.client.is_closed and pools.calls == 1
    assert container.people_writer.outstanding == 0


async def test_blocked_people_write_does_not_block_accounting() -> None:
    access, people = ControlledAccess(), ControlledPeoplePersistence()
    container, pools = container_for(access, people)
    await container.startup()
    people.allow_commit.clear()
    try:
        container.people_writer.enqueue((sample_person(),))
        await asyncio.wait_for(people.committing.wait(), 1)
        await container.admission.admit_and_charge(
            GuestContext(uuid4(), "synthetic"), FakeClock().now()
        )
        await asyncio.wait_for(container.admission.drain(), 1)
        assert access.counts and people.commits == 0
        assert not pools.closed
    finally:
        await container.close()


async def test_partial_startup_hydration_failure_cleans_every_resource(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    access, people = ControlledAccess(), ControlledPeoplePersistence()
    container, pools = container_for(access, people)

    async def fail(now: object) -> None:
        raise SearchFailed("storage")

    monkeypatch.setattr(container.admission, "start", fail)
    with pytest.raises(SearchFailed):
        await container.startup()
    await container.close()
    assert pools.closed and container.client.is_closed
    assert not container.people_writer.enqueue((sample_person(),))
    assert people.attempts == 0


async def test_one_writer_close_error_does_not_skip_other_cleanup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    access, people = ControlledAccess(), ControlledPeoplePersistence()
    container, pools = container_for(access, people)
    await container.startup()
    original = container.admission.close

    async def fail() -> None:
        await original()
        raise RuntimeError("synthetic")

    monkeypatch.setattr(container.admission, "close", fail)
    with pytest.raises(ExceptionGroup):
        await container.close()
    assert pools.closed and container.client.is_closed
    assert not container.people_writer.enqueue((sample_person(),))


async def test_movie_writer_close_error_does_not_skip_other_cleanup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    access, people = ControlledAccess(), ControlledPeoplePersistence()
    container, pools = container_for(access, people)
    await container.startup()
    original = container.movies_writer.close

    async def fail() -> None:
        await original()
        raise RuntimeError("synthetic")

    monkeypatch.setattr(container.movies_writer, "close", fail)
    with pytest.raises(ExceptionGroup):
        await container.close()
    assert pools.closed and container.client.is_closed
    assert not container.people_writer.enqueue((sample_person(),))
    with pytest.raises(SearchFailed, match="storage"):
        container.admission.check_ready()


async def test_blocked_movie_write_does_not_block_people_or_shutdown() -> None:
    access, people, movies = (
        ControlledAccess(),
        ControlledPeoplePersistence(),
        ControlledMoviesPersistence(),
    )
    container, pools = container_for(access, people, movies)
    await container.startup()
    movies.barrier(122906)
    try:
        assert container.movies_writer.enqueue((sample_movie(),))
        await asyncio.wait_for(movies.entry(122906).wait(), 1)
        assert container.people_writer.enqueue((sample_person(),))
        await asyncio.wait_for(container.people_writer.drain(), 1)
        assert people.commits == 1 and movies.commits == 0
    finally:
        await asyncio.wait_for(container.close(), 1)
    assert pools.closed and not movies.active_session_tokens


async def test_cancelling_container_close_waits_for_writers_before_disposal() -> None:
    access, people = ControlledAccess(), ControlledPeoplePersistence()
    container, pools = container_for(access, people)
    await container.startup()
    people.allow_commit.clear()
    container.people_writer.enqueue((sample_person(),))
    await asyncio.wait_for(people.committing.wait(), 1)
    closing = asyncio.create_task(container.close())
    await asyncio.sleep(0)
    closing.cancel()
    with pytest.raises(asyncio.CancelledError):
        await closing
    assert pools.closed and container.client.is_closed
    assert not people.active_session_tokens


async def test_runtime_assigns_distinct_named_factories_and_instruments_all(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from pydantic import SecretStr
    from sqlalchemy import Engine
    from sqlalchemy.pool import AsyncAdaptedQueuePool

    from lumiere import bootstrap
    from lumiere.adapters.outbound.clients.tmdb_filmography.client import (
        TMDBFilmographyCatalog,
    )
    from lumiere.adapters.outbound.persistence.filmography_unit_of_work import (
        PostgresFilmographyUnitOfWork,
    )
    from lumiere.adapters.outbound.persistence.following_unit_of_work import (
        PostgresFollowingUnitOfWork,
    )
    from lumiere.adapters.outbound.persistence.movies_unit_of_work import (
        PostgresMoviesUnitOfWork,
    )
    from lumiere.adapters.outbound.persistence.people_unit_of_work import (
        PostgresPeopleUnitOfWork,
    )
    from lumiere.adapters.outbound.persistence.timeline_unit_of_work import (
        PostgresTimelineUnitOfWork,
    )
    from lumiere.adapters.outbound.persistence.unit_of_work import (
        PostgresAccessUnitOfWork,
    )
    from lumiere.application.use_cases.list_timeline import ListTimeline
    from lumiere.config import Settings
    from lumiere.observability import (
        ObservedFilmographyCatalog,
        ObservedFollowPerson,
        ObservedListFollowing,
        ObservedListTimeline,
        ObservedMoviesSearch,
        ObservedUnfollowPerson,
    )

    engines: list[Engine] = []
    monkeypatch.setattr(bootstrap, "instrument_database", engines.append)
    # model_construct bypasses all environment discovery; values are test-only.
    settings = Settings.model_construct(
        _fields_set=None,
        database_url=SecretStr("postgresql+psycopg://unused@127.0.0.1:1/unused"),
        tmdb_access_token=SecretStr("synthetic"),
        ip_hash_key=SecretStr("synthetic"),
        ai_llm_model="openai-chat:synthetic-model",
        ai_llm_photo_model="openai-chat:synthetic-photo-model",
        ai_embedding_model="synthetic-embedding-model",
        ai_gateway_base_url="http://gateway.test/v1",
        ai_gateway_api_key=SecretStr("synthetic"),
        **{name: 100 for name in UsagePolicy.__dataclass_fields__},
    )
    container = bootstrap.build_container(settings)
    application = container.pools.get("application")
    people = container.pools.get("people_writer")
    hydration = container.pools.get("movie_hydration")
    movies = container.pools.get("movie_writer")
    try:
        assert (
            len({application.engine, people.engine, hydration.engine, movies.engine})
            == 4
        )
        assert engines == [
            application.engine.sync_engine,
            people.engine.sync_engine,
            hydration.engine.sync_engine,
            movies.engine.sync_engine,
            container.pools.get("movie_credits_writer").engine.sync_engine,
            container.pools.get("embeddings_worker").engine.sync_engine,
            container.pools.get("movie_credits_worker").engine.sync_engine,
        ]
        observed_follow = container.services.follow_person
        assert isinstance(observed_follow, ObservedFollowPerson)
        follow = observed_follow.inner
        assert isinstance(follow, FollowPerson)
        follow_uow = follow.factory()
        assert isinstance(follow_uow, PostgresFollowingUnitOfWork)
        assert follow_uow.factory is application.sessions
        assert follow.hydration is container.filmography_hydrator

        observed_following = container.services.list_following
        assert isinstance(observed_following, ObservedListFollowing)
        following = observed_following.inner
        assert isinstance(following, ListFollowing)
        following_uow = following.factory()
        assert isinstance(following_uow, PostgresFollowingUnitOfWork)
        assert following_uow.factory is application.sessions

        observed_unfollow = container.services.unfollow_person
        assert isinstance(observed_unfollow, ObservedUnfollowPerson)
        unfollow = observed_unfollow.inner
        assert isinstance(unfollow, UnfollowPerson)
        unfollow_uow = unfollow.factory()
        assert isinstance(unfollow_uow, PostgresFollowingUnitOfWork)
        assert unfollow_uow.factory is application.sessions

        observed_timeline = container.services.list_timeline
        assert isinstance(observed_timeline, ObservedListTimeline)
        timeline = observed_timeline.inner
        assert isinstance(timeline, ListTimeline)
        timeline_uow = timeline.factory()
        assert isinstance(timeline_uow, PostgresTimelineUnitOfWork)
        assert timeline_uow.factory is application.sessions

        access_uow = container.admission.uow_factory()
        assert isinstance(access_uow, PostgresAccessUnitOfWork)
        assert access_uow.factory is application.sessions
        people_uow = container.people_writer.uow_factory()
        assert isinstance(people_uow, PostgresPeopleUnitOfWork)
        assert people_uow.factory is people.sessions
        movies_uow = container.movies_writer.uow_factory()
        assert isinstance(movies_uow, PostgresMoviesUnitOfWork)
        assert movies_uow.factory is movies.sessions

        observed_movies = container.services.search_movies
        assert isinstance(observed_movies, ObservedMoviesSearch)
        search_movies = observed_movies.inner
        assert isinstance(search_movies, SearchMovies)
        assert search_movies.movies_queue is container.movies_writer

        hydrate = container.filmography_hydrator.hydrate
        hydration_uow = hydrate.factory()
        assert isinstance(hydration_uow, PostgresFilmographyUnitOfWork)
        assert hydration_uow.factory is hydration.sessions
        observed_catalog = hydrate.catalog
        assert isinstance(observed_catalog, ObservedFilmographyCatalog)
        catalog = observed_catalog.inner
        assert isinstance(catalog, TMDBFilmographyCatalog)
        assert catalog.client is container.client
        assert catalog.on_throttle == hydrate.dispatch.observe_throttle
        assert hydrate.dispatch._admission is container.admission
        for pool in (application, people, hydration, movies):
            connection_pool = pool.engine.pool
            assert isinstance(connection_pool, AsyncAdaptedQueuePool)
            assert connection_pool.size() == 5
            assert connection_pool._max_overflow == 5
            assert connection_pool.checkedout() == 0
    finally:
        await container.close()
