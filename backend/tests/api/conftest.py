from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import date

import httpx
import pytest
from asgi_lifespan import LifespanManager

from lumiere.adapters.inbound.http.deps import HttpServices
from lumiere.adapters.inbound.http.timeline_cursor import Base64TimelineCursorCodec
from lumiere.application.title_validation import TitleValidator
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
from lumiere.application.use_cases.suggest_movies import SuggestMovies
from lumiere.application.use_cases.watchlist import RemoveMovie, SaveMovie, SetMovieSeen
from lumiere.domain.access import UsagePolicy
from lumiere.domain.timeline import TimelineWindow
from lumiere.main import create_app
from tests.fakes.access import MemoryAccess
from tests.fakes.following import MemoryFollowing
from tests.fakes.gate import AdmittingGate
from tests.fakes.hydration import RecordingFilmographyQueue
from tests.fakes.movie_credits import ScriptedMovieCreditsCatalog
from tests.fakes.movie_details import RecordingMovieCreditsQueue, StubMovieDetails
from tests.fakes.movie_note import FakeTitleExtractor
from tests.fakes.movie_search import FakeMovieCatalog, FakeMoviesQueue, sample_movie
from tests.fakes.movie_suggestions import FakeMovieSuggester
from tests.fakes.profile import MemoryProfile
from tests.fakes.search import (
    FakeAdmission,
    FakeCatalog,
    FakeClock,
    FakePeopleQueue,
    sample_person,
)
from tests.fakes.timeline import FakeQueryEmbedder, StubTimeline
from tests.fakes.watchlist import MemoryWatchlist


@dataclass
class Api:
    client: httpx.AsyncClient
    catalog: FakeCatalog
    admission: FakeAdmission
    services: HttpServices
    following: MemoryFollowing
    access: MemoryAccess
    timeline: StubTimeline
    movies: FakeMovieCatalog
    watchlist: MemoryWatchlist
    profile: MemoryProfile
    extractor: FakeTitleExtractor
    movies_queue: FakeMoviesQueue
    movie_details: StubMovieDetails
    movie_credits: ScriptedMovieCreditsCatalog
    movie_credits_queue: RecordingMovieCreditsQueue
    suggester: FakeMovieSuggester


@pytest.fixture
async def api() -> AsyncIterator[Api]:
    catalog = FakeCatalog((sample_person(known_for=("Alien",)),))
    admission = FakeAdmission()
    access = MemoryAccess()
    following = MemoryFollowing()
    watchlist = MemoryWatchlist()
    profile = MemoryProfile(following, watchlist)
    timeline = StubTimeline(TimelineWindow((), False, False, date(2026, 11, 26), None))
    sessions = GuestIdentityService(
        access,
        UsagePolicy(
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
        ),
    )
    movies = FakeMovieCatalog(
        (sample_movie(release_date=date(2013, 6, 27), provider_poster_path="/a.jpg"),)
    )
    extractor = FakeTitleExtractor()
    movies_queue = FakeMoviesQueue()
    movie_details = StubMovieDetails()
    # Stored credits are fresh unless a test says otherwise.
    movie_details.hydrated_at = FakeClock().now()
    movie_credits = ScriptedMovieCreditsCatalog()
    movie_credits_queue = RecordingMovieCreditsQueue()
    suggester = FakeMovieSuggester()
    services = HttpServices(
        SearchPeople(catalog, AdmittingGate(admission, FakeClock()), FakePeopleQueue()),
        sessions,
        b"synthetic-test-key",
        search_movies=SearchMovies(
            movies, AdmittingGate(admission, FakeClock()), movies_queue
        ),
        search_movie_extract=SearchMovieExtract(
            extractor,
            admission,
            FakeClock(),
            movies,
            AdmittingGate(admission, FakeClock()),
            movies_queue,
        ),
        list_following=ListFollowing(following),
        follow_person=FollowPerson(following, RecordingFilmographyQueue()),
        unfollow_person=UnfollowPerson(following),
        list_timeline=ListTimeline(
            timeline, Base64TimelineCursorCodec(), FakeQueryEmbedder()
        ),
        save_movie=SaveMovie(watchlist),
        remove_movie=RemoveMovie(watchlist),
        set_movie_seen=SetMovieSeen(watchlist),
        get_profile=GetProfile(profile),
        get_movie_details=GetMovieDetails(
            movie_details,
            movie_credits,
            AdmittingGate(admission, FakeClock()),
            movie_credits_queue,
            FakeClock(),
        ),
        suggest_movies=SuggestMovies(
            profile,
            suggester,
            admission,
            FakeClock(),
            TitleValidator(movies, AdmittingGate(admission, FakeClock())),
            movies_queue,
        ),
    )
    app = create_app(services)
    async with (
        LifespanManager(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="https://app.test",
        ) as client,
    ):
        yield Api(
            client,
            catalog,
            admission,
            services,
            following,
            access,
            timeline,
            movies,
            watchlist,
            profile,
            extractor,
            movies_queue,
            movie_details,
            movie_credits,
            movie_credits_queue,
            suggester,
        )
