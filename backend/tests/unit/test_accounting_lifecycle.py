import asyncio
from typing import cast
from uuid import uuid4

import httpx
import pytest

from lumiere.adapters.inbound.http.deps import HttpServices
from lumiere.adapters.outbound.persistence.pools import PoolRegistry
from lumiere.application.movie_credits_worker import MovieCreditsWorker
from lumiere.application.movie_credits_writer import MovieCreditsWriter
from lumiere.application.movies_writer import MoviesWriter
from lumiere.application.overview_embedding_worker import OverviewEmbeddingWorker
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
from lumiere.domain.access import CounterKey, GuestContext, UsagePolicy
from lumiere.domain.errors import SearchFailed
from tests.fakes.access import MemoryUow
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
)
from tests.fakes.people import ControlledPeoplePersistence
from tests.fakes.profile import MemoryProfile
from tests.fakes.search import FakeAdmission, FakeCatalog, FakeClock, FakePeopleQueue
from tests.fakes.timeline import UnexpectedTimeline
from tests.fakes.watchlist import MemoryWatchlist

POLICY = UsagePolicy(*(100 for _ in range(16)))
TOTAL = CounterKey("global", "all", "people_provider", "total")
NOW = FakeClock().now()
CONTEXT = GuestContext(uuid4(), "synthetic-ip")


class EngineProbe:
    def __init__(self, access: ControlledAccess) -> None:
        self.access = access
        self.disposed = False

    async def close(self) -> None:
        assert not self.access.active
        self.disposed = True


def make_container(
    access: ControlledAccess,
    admission: UsageAdmissionService,
    probe: EngineProbe,
    embedding_worker: OverviewEmbeddingWorker | None = None,
    movie_credits_worker: MovieCreditsWorker | None = None,
    movie_credits_writer: MovieCreditsWriter | None = None,
) -> AppContainer:
    hydration = controlled_hydrator(admission)
    services = HttpServices(
        SearchPeople(
            FakeCatalog(), AdmittingGate(admission, FakeClock()), FakePeopleQueue()
        ),
        GuestIdentityService(access, POLICY),
        b"synthetic-test-key",
        search_movies=SearchMovies(
            FakeMovieCatalog(),
            AdmittingGate(FakeAdmission(), FakeClock()),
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
        cast(PoolRegistry, probe),
        admission,
        PeopleWriter(ControlledPeoplePersistence()),
        hydration,
        MoviesWriter(ControlledMoviesPersistence()),
        synthetic_title_extractor(),
        synthetic_text_embedder(),
        embedding_worker or idle_embedding_worker(),
        movie_credits_worker or idle_movie_credits_worker(),
        movie_credits_writer or MovieCreditsWriter(MemoryMovieCredits()),
    )


async def test_container_hydrates_before_serving_and_drains_before_disposal() -> None:
    access = ControlledAccess()
    access.counts[TOTAL] = 3
    admission = UsageAdmissionService(access, POLICY)
    probe = EngineProbe(access)
    container = make_container(access, admission, probe)
    try:
        await container.startup()
        access.allow_flush.clear()
        await admission.admit_and_charge(CONTEXT, NOW)
        await asyncio.wait_for(access.entered.wait(), 1)
        closing = asyncio.create_task(container.close())
        # Concurrent, cancellation-safe cleanup schedules both writer closes.
        # Wait for admission's observable stop rather than a fixed loop count.
        async with asyncio.timeout(1):
            while True:
                try:
                    admission.check_ready()
                except SearchFailed:
                    break
                await asyncio.sleep(0)
        assert not probe.disposed
        with pytest.raises(SearchFailed, match="storage"):
            await admission.admit_and_charge(CONTEXT, NOW)
        access.allow_flush.set()
        await asyncio.wait_for(closing, 1)
        assert access.counts[TOTAL] == 4
        assert container.client.is_closed
        assert probe.disposed
    finally:
        access.allow_flush.set()
        await container.close()


async def test_container_cleans_up_after_startup_failure() -> None:
    access = ControlledAccess()

    def unavailable() -> MemoryUow:
        raise SearchFailed("storage")

    admission = UsageAdmissionService(unavailable, POLICY)
    probe = EngineProbe(access)
    container = make_container(access, admission, probe)
    try:
        with pytest.raises(SearchFailed, match="storage"):
            await container.startup()
    finally:
        await container.close()
    assert container.client.is_closed
    assert probe.disposed
