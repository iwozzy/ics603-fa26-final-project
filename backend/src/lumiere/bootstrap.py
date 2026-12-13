import asyncio
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import partial

import httpx
from sqlalchemy import text

from lumiere.adapters.inbound.http.deps import HttpServices
from lumiere.adapters.inbound.http.timeline_cursor import Base64TimelineCursorCodec
from lumiere.adapters.outbound.clients.embeddings import (
    PydanticAITextEmbedder,
    build_text_embedder,
)
from lumiere.adapters.outbound.clients.llm_titles import (
    PydanticAIMovieTitleExtractor,
    build_movie_title_extractor,
)
from lumiere.adapters.outbound.clients.tmdb_filmography.client import (
    TMDBFilmographyCatalog,
)
from lumiere.adapters.outbound.clients.tmdb_movie_credits.client import (
    TMDBMovieCreditsCatalog,
)
from lumiere.adapters.outbound.clients.tmdb_movies.client import TMDBMovieCatalog
from lumiere.adapters.outbound.clients.tmdb_people.client import TMDBPeopleCatalog
from lumiere.adapters.outbound.persistence.filmography_unit_of_work import (
    PostgresFilmographyUnitOfWork,
)
from lumiere.adapters.outbound.persistence.following_unit_of_work import (
    PostgresFollowingUnitOfWork,
)
from lumiere.adapters.outbound.persistence.movie_credits_unit_of_work import (
    PostgresMovieCreditsUnitOfWork,
)
from lumiere.adapters.outbound.persistence.movie_details_unit_of_work import (
    PostgresMovieDetailsUnitOfWork,
)
from lumiere.adapters.outbound.persistence.movies_unit_of_work import (
    PostgresMoviesUnitOfWork,
)
from lumiere.adapters.outbound.persistence.overview_embedding_unit_of_work import (
    PostgresOverviewEmbeddingUnitOfWork,
)
from lumiere.adapters.outbound.persistence.people_unit_of_work import (
    PostgresPeopleUnitOfWork,
)
from lumiere.adapters.outbound.persistence.pools import PoolRegistry
from lumiere.adapters.outbound.persistence.profile_unit_of_work import (
    PostgresProfileUnitOfWork,
)
from lumiere.adapters.outbound.persistence.timeline_unit_of_work import (
    PostgresTimelineUnitOfWork,
)
from lumiere.adapters.outbound.persistence.unit_of_work import PostgresAccessUnitOfWork
from lumiere.adapters.outbound.persistence.watchlist_unit_of_work import (
    PostgresWatchlistUnitOfWork,
)
from lumiere.application.filmography_hydrator import FilmographyHydrator
from lumiere.application.movie_credits_worker import MovieCreditsWorker
from lumiere.application.movie_credits_writer import MovieCreditsWriter
from lumiere.application.movies_writer import MoviesWriter
from lumiere.application.overview_embedding_worker import OverviewEmbeddingWorker
from lumiere.application.people_writer import PeopleWriter
from lumiere.application.provider_dispatch import ProviderDispatch
from lumiere.application.query_embeddings import CachedQueryEmbedder
from lumiere.application.use_cases.following import (
    FollowPerson,
    ListFollowing,
    UnfollowPerson,
)
from lumiere.application.use_cases.guest_identity import GuestIdentityService
from lumiere.application.use_cases.list_timeline import ListTimeline
from lumiere.application.use_cases.movie_details import GetMovieDetails
from lumiere.application.use_cases.profile import GetProfile
from lumiere.application.use_cases.search_movie_extract import SearchMovieExtract
from lumiere.application.use_cases.search_movies import SearchMovies
from lumiere.application.use_cases.search_people import SearchPeople
from lumiere.application.use_cases.usage_admission import UsageAdmissionService
from lumiere.application.use_cases.watchlist import RemoveMovie, SaveMovie, SetMovieSeen
from lumiere.application.wakeups import Wakeups
from lumiere.config import Settings
from lumiere.observability import (
    ObservedFilmographyCatalog,
    ObservedHydrateFilmography,
    ObservedTransport,
    configure_observability,
    instrument_database,
    observe_embedding_pass,
    observe_movie_credits_batch,
    observe_movie_credits_pass,
    observe_movie_credits_write,
    observe_movies_write,
    observe_people_write,
    observe_query_embedding,
    observe_services,
    record_catalog_counts,
    record_hydration,
    record_movie_credits_write,
    record_movies_write,
    record_people_write,
)


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)

    def monotonic(self) -> float:
        return asyncio.get_running_loop().time()

    async def sleep(self, seconds: float) -> None:
        await asyncio.sleep(seconds)


@dataclass
class AppContainer:
    services: HttpServices
    client: httpx.AsyncClient
    pools: PoolRegistry
    admission: UsageAdmissionService
    people_writer: PeopleWriter
    filmography_hydrator: FilmographyHydrator
    movies_writer: MoviesWriter
    title_extractor: PydanticAIMovieTitleExtractor
    text_embedder: PydanticAITextEmbedder
    embedding_worker: OverviewEmbeddingWorker
    movie_credits_worker: MovieCreditsWorker
    movie_credits_writer: MovieCreditsWriter
    _closing: asyncio.Task[None] | None = field(default=None, init=False, repr=False)

    async def startup(self) -> None:
        await self.admission.start(SystemClock().now())
        self.people_writer.start()
        self.movies_writer.start()
        self.movie_credits_writer.start()
        self.filmography_hydrator.start()
        self.embedding_worker.start()
        self.embedding_worker.request()
        self.movie_credits_worker.start()
        self.movie_credits_worker.request()

    async def close(self) -> None:
        if self._closing is None:
            self._closing = asyncio.create_task(
                self._close_resources(), name="application-close"
            )
        try:
            await asyncio.shield(self._closing)
        except asyncio.CancelledError:
            await asyncio.shield(self._closing)
            raise

    async def _close_resources(self) -> None:
        errors: list[BaseException] = []
        try:
            await self.filmography_hydrator.close()
        except BaseException as error:  # noqa: BLE001 — finish resource cleanup even on cancellation
            errors.append(error)
        results = await asyncio.gather(
            self.admission.close(),
            self.people_writer.close(),
            self.movies_writer.close(),
            self.movie_credits_writer.close(),
            self.embedding_worker.close(),
            self.movie_credits_worker.close(),
            return_exceptions=True,
        )
        errors.extend(result for result in results if isinstance(result, BaseException))
        try:
            await self.client.aclose()
        except BaseException as error:  # noqa: BLE001 — finish resource cleanup even on cancellation
            errors.append(error)
        try:
            await self.title_extractor.aclose()
        except BaseException as error:  # noqa: BLE001 — finish resource cleanup even on cancellation
            errors.append(error)
        try:
            await self.text_embedder.aclose()
        except BaseException as error:  # noqa: BLE001 — finish resource cleanup even on cancellation
            errors.append(error)
        try:
            await self.pools.close()
        except BaseException as error:  # noqa: BLE001 — finish resource cleanup
            errors.append(error)
        if errors:
            raise BaseExceptionGroup("application cleanup failed", errors)


def build_container(settings: Settings) -> AppContainer:
    configure_observability(settings.telemetry_enabled)
    pools = PoolRegistry()
    database_url = settings.database_url.get_secret_value()
    application = pools.register("application", database_url)
    people_pool = pools.register("people_writer", database_url)
    hydration_pool = pools.register("movie_hydration", database_url)
    movies_pool = pools.register("movie_writer", database_url)
    movie_credits_writer_pool = pools.register("movie_credits_writer", database_url)
    embeddings_pool = pools.register(
        "embeddings_worker", database_url, pool_size=1, max_overflow=0
    )
    movie_credits_pool = pools.register(
        "movie_credits_worker", database_url, pool_size=1, max_overflow=0
    )
    instrument_database(application.engine.sync_engine)
    instrument_database(people_pool.engine.sync_engine)
    instrument_database(hydration_pool.engine.sync_engine)
    instrument_database(movies_pool.engine.sync_engine)
    instrument_database(movie_credits_writer_pool.engine.sync_engine)
    instrument_database(embeddings_pool.engine.sync_engine)
    instrument_database(movie_credits_pool.engine.sync_engine)
    client = httpx.AsyncClient(
        base_url=settings.tmdb_base_url,
        headers={
            "Authorization": "Bearer " + settings.tmdb_access_token.get_secret_value()
        },
        transport=ObservedTransport(
            httpx.AsyncHTTPTransport(
                http2=True,
                retries=0,
                limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
            )
        ),
        timeout=httpx.Timeout(5, connect=2),
        follow_redirects=False,
        trust_env=False,
    )

    def uows() -> PostgresAccessUnitOfWork:
        return PostgresAccessUnitOfWork(application.sessions)

    async def ready() -> None:
        admission.check_ready()
        async with application.engine.connect() as connection:
            await connection.execute(text("SELECT 1"))

    def following_uows() -> PostgresFollowingUnitOfWork:
        return PostgresFollowingUnitOfWork(application.sessions)

    def watchlist_uows() -> PostgresWatchlistUnitOfWork:
        return PostgresWatchlistUnitOfWork(application.sessions)

    def profile_uows() -> PostgresProfileUnitOfWork:
        return PostgresProfileUnitOfWork(application.sessions)

    def timeline_uows() -> PostgresTimelineUnitOfWork:
        return PostgresTimelineUnitOfWork(application.sessions)

    def filmography_uows() -> PostgresFilmographyUnitOfWork:
        return PostgresFilmographyUnitOfWork(hydration_pool.sessions)

    def people_uows() -> PostgresPeopleUnitOfWork:
        return PostgresPeopleUnitOfWork(people_pool.sessions)

    def movies_uows() -> PostgresMoviesUnitOfWork:
        return PostgresMoviesUnitOfWork(movies_pool.sessions)

    policy = settings.usage_policy()
    admission = UsageAdmissionService(uows, policy)
    people_writer = PeopleWriter(
        people_uows, report=record_people_write, observe=observe_people_write
    )
    movies_writer = MoviesWriter(
        movies_uows, report=record_movies_write, observe=observe_movies_write
    )
    movie_credits_writer = MovieCreditsWriter(
        partial(PostgresMovieCreditsUnitOfWork, movie_credits_writer_pool.sessions),
        report=record_movie_credits_write,
        observe=observe_movie_credits_write,
    )
    clock = SystemClock()
    dispatch = ProviderDispatch(admission, clock)
    catalog = ObservedFilmographyCatalog(
        TMDBFilmographyCatalog(client, clock, on_throttle=dispatch.observe_throttle)
    )
    hydrate = ObservedHydrateFilmography(filmography_uows, catalog, dispatch, clock)
    text_embedder = build_text_embedder(
        settings.ai_embedding_model,
        settings.ai_gateway_base_url,
        settings.ai_gateway_api_key.get_secret_value(),
    )
    embedding_worker = OverviewEmbeddingWorker(
        partial(PostgresOverviewEmbeddingUnitOfWork, embeddings_pool.sessions),
        text_embedder,
        observe=observe_embedding_pass,
    )
    movie_credits_worker = MovieCreditsWorker(
        partial(PostgresMovieCreditsUnitOfWork, movie_credits_pool.sessions),
        TMDBMovieCreditsCatalog(client, clock, on_throttle=dispatch.observe_throttle),
        dispatch,
        clock,
        observe=observe_movie_credits_pass,
        observe_batch=observe_movie_credits_batch,
    )
    # Movie search writes deliberately wake neither worker.
    hydrator = FilmographyHydrator(
        hydrate,
        report=record_hydration,
        on_finished=Wakeups(embedding_worker.request, movie_credits_worker.request),
    )
    search = SearchPeople(
        TMDBPeopleCatalog(
            client,
            report=record_catalog_counts,
            clock=clock,
            on_throttle=dispatch.observe_throttle,
        ),
        dispatch,
        people_writer,
    )
    movie_catalog = TMDBMovieCatalog(
        client,
        report=record_catalog_counts,
        clock=clock,
        on_throttle=dispatch.observe_throttle,
    )
    title_extractor = build_movie_title_extractor(
        settings.ai_llm_model,
        settings.ai_llm_photo_model,
        settings.ai_gateway_base_url,
        settings.ai_gateway_api_key.get_secret_value(),
    )
    services = HttpServices(
        search,
        GuestIdentityService(uows, policy),
        settings.ip_hash_key.get_secret_value().encode(),
        settings.trusted_proxy_cidrs,
        ready,
        search_cache_max_age_seconds=settings.search_cache_max_age_seconds,
        search_movies=SearchMovies(movie_catalog, dispatch, movies_writer),
        search_movie_extract=SearchMovieExtract(
            title_extractor, admission, clock, movie_catalog, dispatch, movies_writer
        ),
        list_following=ListFollowing(following_uows),
        follow_person=FollowPerson(
            following_uows, hydrator, on_committed=embedding_worker.request
        ),
        unfollow_person=UnfollowPerson(following_uows),
        list_timeline=ListTimeline(
            timeline_uows,
            Base64TimelineCursorCodec(),
            CachedQueryEmbedder(text_embedder, observe=observe_query_embedding),
        ),
        save_movie=SaveMovie(
            watchlist_uows,
            on_committed=Wakeups(
                embedding_worker.request, movie_credits_worker.request
            ),
        ),
        remove_movie=RemoveMovie(watchlist_uows),
        set_movie_seen=SetMovieSeen(watchlist_uows),
        get_profile=GetProfile(profile_uows),
        get_movie_details=GetMovieDetails(
            partial(PostgresMovieDetailsUnitOfWork, application.sessions),
            TMDBMovieCreditsCatalog(
                client, clock, on_throttle=dispatch.observe_throttle
            ),
            dispatch,
            movie_credits_writer,
            clock,
        ),
    )
    return AppContainer(
        observe_services(services),
        client,
        pools,
        admission,
        people_writer,
        hydrator,
        movies_writer,
        title_extractor,
        text_embedder,
        embedding_worker,
        movie_credits_worker,
        movie_credits_writer,
    )
