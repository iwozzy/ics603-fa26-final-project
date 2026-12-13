import json
from collections.abc import Iterator, Sequence
from datetime import UTC, date, datetime
from pathlib import Path
from uuid import uuid4

import httpx2
import logfire
import pytest
from openai import AsyncOpenAI
from opentelemetry.sdk.trace import ReadableSpan
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from pydantic_ai import Agent
from pydantic_ai.models.instrumented import InstrumentationSettings

import lumiere.observability as telemetry
from lumiere.adapters.outbound.clients.llm_suggestions import (
    PydanticAIMovieSuggester,
    build_suggestion_agent,
)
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


def span_dump(spans: Sequence[ReadableSpan]) -> str:
    return json.dumps(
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


async def test_suggestion_agent_spans_carry_prompt_and_output(
    exporter: InMemorySpanExporter,
) -> None:
    # Suggestion prompts hold only catalog names and titles from our own
    # database, never guest-typed text, so the agent exports them for debugging.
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
    agent = build_suggestion_agent("openai-chat:test-model", client)
    telemetry.observe_suggestion_agent(agent)
    suggest = telemetry.ObservedSuggestMovies(
        SuggestMovies(
            seeded_profile(context),
            PydanticAIMovieSuggester(agent),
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
    boundary = [s for s in spans if s.name == "movies.suggest"]
    assert len(boundary) == 1
    assert (boundary[0].attributes or {}).get("extracted_count") == 1
    agent_spans = [
        s
        for s in spans
        if s.instrumentation_scope and s.instrumentation_scope.name == "pydantic-ai"
    ]
    assert agent_spans, "agent spans were not exported"
    agent_dump = span_dump(agent_spans)
    for content in (PERSON, SAVED, SUGGESTED):
        assert content in agent_dump
    # The boundary span stays counts-only.
    boundary_dump = span_dump(boundary)
    for content in (PERSON, SAVED, SUGGESTED):
        assert content not in boundary_dump
    # Only this agent opts in: the default for note and photo agents is unchanged.
    default = Agent._instrument_default
    assert isinstance(default, InstrumentationSettings)
    assert not default.include_content


def test_suggestion_agent_is_left_alone_without_telemetry() -> None:
    telemetry.configure_observability(False)
    agent = build_suggestion_agent(
        "openai-chat:test-model",
        AsyncOpenAI(base_url="http://gateway.test/v1", api_key="synthetic"),
    )
    telemetry.observe_suggestion_agent(agent)
    assert agent.instrument is None
