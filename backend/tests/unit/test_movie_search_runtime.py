import asyncio
from dataclasses import replace
from uuid import uuid4

import pytest
from pydantic import SecretStr

from lumiere import bootstrap
from lumiere.application.provider_dispatch import ProviderDispatch
from lumiere.application.use_cases.search_movies import SearchMovies
from lumiere.application.use_cases.search_people import SearchPeople
from lumiere.application.use_cases.usage_admission import UsageAdmissionService
from lumiere.config import Settings
from lumiere.domain.access import CounterKey, GuestContext, UsagePolicy
from lumiere.domain.errors import SearchFailed
from lumiere.domain.filmography import FilmographyPerson, PersonFilmography
from lumiere.domain.following import PersonIdentity
from lumiere.domain.people import CatalogProvider
from tests.fakes.access import MemoryAccess
from tests.fakes.hydration import ControlledHydrationClock, RecordingAdmission
from tests.fakes.movie_search import FakeMovieCatalog, FakeMoviesQueue, sample_movie
from tests.fakes.search import FakeCatalog, FakePeopleQueue


async def test_movie_runtime_shares_admission_and_client() -> None:
    settings = Settings.model_construct(
        _fields_set=None,
        database_url=SecretStr("postgresql+psycopg://unused@127.0.0.1:1/unused"),
        tmdb_access_token=SecretStr("synthetic"),
        ip_hash_key=SecretStr("synthetic"),
        ai_llm_model="openai-chat:synthetic-model",
        ai_llm_photo_model="openai-chat:synthetic-photo-model",
        ai_llm_suggestion_model="openai-chat:synthetic-suggestion-model",
        ai_embedding_model="synthetic-embedding-model",
        ai_gateway_base_url="http://gateway.test/v1",
        ai_gateway_api_key=SecretStr("synthetic"),
        **{name: 100 for name in UsagePolicy.__dataclass_fields__},
    )
    container = bootstrap.build_container(settings)
    try:
        movies = container.services.search_movies.inner  # type: ignore[attr-defined]
        people = container.services.search_people.inner  # type: ignore[attr-defined]
        dispatch = container.filmography_hydrator.hydrate.dispatch
        assert movies.gate is people.gate is dispatch
        assert dispatch._admission is container.admission
        assert movies.catalog.client is people.catalog.client is container.client
        assert movies.catalog.on_throttle == dispatch.observe_throttle
        assert people.catalog.on_throttle == dispatch.observe_throttle
    finally:
        await container.close()


async def test_note_search_runtime_shares_admission_and_closes_extractor() -> None:
    from lumiere.adapters.outbound.clients.llm_titles import (
        PydanticAIMovieTitleExtractor,
    )
    from lumiere.application.use_cases.search_movie_extract import SearchMovieExtract
    from lumiere.observability import ObservedMovieExtractSearch

    settings = Settings.model_construct(
        _fields_set=None,
        database_url=SecretStr("postgresql+psycopg://unused@127.0.0.1:1/unused"),
        tmdb_access_token=SecretStr("synthetic"),
        ip_hash_key=SecretStr("synthetic"),
        ai_llm_model="openai-chat:synthetic-model",
        ai_llm_photo_model="openai-chat:synthetic-photo-model",
        ai_llm_suggestion_model="openai-chat:synthetic-suggestion-model",
        ai_embedding_model="synthetic-embedding-model",
        ai_gateway_base_url="http://gateway.test/v1",
        ai_gateway_api_key=SecretStr("synthetic"),
        **{name: 100 for name in UsagePolicy.__dataclass_fields__},
    )
    container = bootstrap.build_container(settings)
    extractor = container.title_extractor
    try:
        assert isinstance(extractor, PydanticAIMovieTitleExtractor)
        observed = container.services.search_movie_extract
        assert isinstance(observed, ObservedMovieExtractSearch)
        note = observed.inner
        assert isinstance(note, SearchMovieExtract)
        assert note.extractor is extractor
        assert note.admission is container.admission
        movies = container.services.search_movies.inner  # type: ignore[attr-defined]
        assert note.catalog is movies.catalog
        assert (
            note.gate is movies.gate is container.filmography_hydrator.hydrate.dispatch
        )
        assert not extractor._client.is_closed()
    finally:
        await container.close()
    assert extractor._client.is_closed()


async def test_people_movies_and_hydration_share_allowance() -> None:
    access, clock = MemoryAccess(), ControlledHydrationClock()
    policy = replace(UsagePolicy(*(100 for _ in range(16))), global_provider_total=3)
    admission = UsageAdmissionService(access, policy)
    await admission.start(clock.now())
    context = GuestContext(uuid4(), "synthetic")
    catalog = FakeMovieCatalog()
    dispatch = ProviderDispatch(admission, clock)
    try:
        await SearchPeople(FakeCatalog(), dispatch, FakePeopleQueue()).execute(
            "People", context
        )
        await SearchMovies(catalog, dispatch, FakeMoviesQueue()).execute(
            "Movie", context
        )
        identity = PersonIdentity(CatalogProvider.TMDB, 1)

        async def hydration():
            return PersonFilmography(FilmographyPerson(identity, "Person", None), ())

        await dispatch.run(context, hydration)
        with pytest.raises(SearchFailed, match="quota"):
            await SearchMovies(catalog, dispatch, FakeMoviesQueue()).execute(
                "Rejected", context
            )
        assert catalog.queries == ["Movie"]
        await admission.drain()
        assert (
            access.counts[CounterKey("global", "all", "people_provider", "total")] == 3
        )
    finally:
        await admission.close()


async def test_searches_and_hydration_share_one_in_flight_cap() -> None:
    clock = ControlledHydrationClock()
    dispatch = ProviderDispatch(RecordingAdmission(), clock)
    context = GuestContext(uuid4(), "synthetic")
    releases = [asyncio.Event() for _ in range(10)]
    identity = PersonIdentity(CatalogProvider.TMDB, 1)

    async def hydration(release: asyncio.Event) -> PersonFilmography:
        await release.wait()
        return PersonFilmography(FilmographyPerson(identity, "Person", None), ())

    held = [
        asyncio.create_task(dispatch.run(context, lambda r=r: hydration(r)))
        for r in releases
    ]
    await asyncio.sleep(0)
    await clock.advance(1)  # The rate window is clear; only in-flight capacity blocks.
    catalog = FakeMovieCatalog((sample_movie(),))
    search = asyncio.create_task(
        SearchMovies(catalog, dispatch, FakeMoviesQueue()).execute("Movie", context)
    )
    await clock.advance(1)
    assert catalog.queries == []
    releases[0].set()
    result = await search
    assert catalog.queries == ["Movie"] and len(result.movies) == 1
    for release in releases:
        release.set()
    await asyncio.gather(*held)
