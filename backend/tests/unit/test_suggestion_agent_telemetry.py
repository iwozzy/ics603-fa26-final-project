import json
from collections.abc import Iterator
from datetime import UTC, date, datetime
from pathlib import Path
from uuid import uuid4

import httpx2
import logfire
import pytest
from openai import AsyncOpenAI
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

import lumiere.observability as telemetry
from lumiere.adapters.outbound.clients.llm_suggestions import build_movie_suggester
from lumiere.application.title_validation import TitleValidator
from lumiere.application.use_cases.suggest_movies import SuggestMovies
from lumiere.domain.access import GuestContext
from lumiere.domain.people import CatalogProvider
from lumiere.domain.watchlist import WatchlistMovie
from tests.fakes.following import MemoryFollowing
from tests.fakes.gate import AdmittingGate
from tests.fakes.movie_search import FakeMovieCatalog, FakeMoviesQueue, sample_movie
from tests.fakes.profile import MemoryProfile
from tests.fakes.search import FakeAdmission, FakeClock, sample_person
from tests.fakes.watchlist import MemoryWatchlist

PERSON = "Synthetic Person"
SAVED = "Synthetic Title"
SUGGESTED = "Synthetic Suggestion"


@pytest.fixture
def exporter(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> Iterator[InMemorySpanExporter]:
    exported = InMemorySpanExporter()
    logfire.configure(
        send_to_logfire=False,
        console=False,
        inspect_arguments=False,
        add_baggage_to_attributes=False,
        config_dir=tmp_path,
        data_dir=tmp_path,
        additional_span_processors=[SimpleSpanProcessor(exported)],
    )
    monkeypatch.setattr(telemetry, "_configure_export", lambda: True)
    yield exported
    telemetry.configure_observability(False)


def seeded_profile(context: GuestContext) -> MemoryProfile:
    following, watchlist = MemoryFollowing(), MemoryWatchlist()
    following.people[1] = sample_person(10, name=PERSON)
    following.memberships[context.profile_id, 1] = datetime(2026, 1, 1, tzinfo=UTC)
    watchlist.movies[2] = WatchlistMovie(
        CatalogProvider.TMDB, 2, SAVED, date(2013, 1, 1), None, None, False, 2
    )
    watchlist.memberships[context.profile_id, 2] = (1, False)
    return MemoryProfile(following, watchlist)


async def test_suggestion_spans_carry_no_names_or_titles(
    exporter: InMemorySpanExporter,
) -> None:
    telemetry.configure_observability(True)
    prompts: list[str] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        prompts.append(request.content.decode())
        return httpx2.Response(
            200,
            json={
                "id": "synthetic",
                "object": "chat.completion",
                "created": 0,
                "model": "test-model",
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "stop",
                        "message": {
                            "role": "assistant",
                            "content": json.dumps({"response": [SUGGESTED]}),
                        },
                    }
                ],
                "usage": {
                    "prompt_tokens": 1,
                    "completion_tokens": 1,
                    "total_tokens": 2,
                },
            },
        )

    client = AsyncOpenAI(
        base_url="http://gateway.test/v1",
        api_key="synthetic",
        max_retries=0,
        http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(handler)),
    )
    context = GuestContext(uuid4(), "synthetic")
    admission = FakeAdmission()
    suggest = telemetry.ObservedSuggestMovies(
        SuggestMovies(
            seeded_profile(context),
            build_movie_suggester("openai-chat:test-model", client),
            admission,
            FakeClock(),
            TitleValidator(
                FakeMovieCatalog((sample_movie(5, title=SUGGESTED),)),
                AdmittingGate(admission),
            ),
            FakeMoviesQueue(),
        )
    )
    try:
        result = await suggest.execute(context)
    finally:
        await client.close()
    assert [m.title for m in result.movies] == [SUGGESTED]
    assert PERSON in prompts[0] and SAVED in prompts[0]  # the model did see them
    spans = exporter.get_finished_spans()
    assert [s.name for s in spans if s.name == "movies.suggest"] == ["movies.suggest"]
    assert any(
        s.instrumentation_scope and s.instrumentation_scope.name == "pydantic-ai"
        for s in spans
    ), "agent spans were not exported"
    serialized = json.dumps(
        [
            {
                "name": s.name,
                "attributes": {k: str(v) for k, v in (s.attributes or {}).items()},
                "status": s.status.description,
                "events": [
                    {k: str(v) for k, v in (e.attributes or {}).items()}
                    for e in s.events
                ],
            }
            for s in spans
        ]
    )
    for private in (PERSON, SAVED, SUGGESTED):
        assert private not in serialized
