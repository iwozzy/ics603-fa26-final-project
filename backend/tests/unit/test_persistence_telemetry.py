import asyncio
import json
from collections.abc import Callable, Iterator
from types import TracebackType
from typing import Self

import logfire
import pytest
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from sqlalchemy import Engine, create_engine, text

import lumiere.observability as telemetry
from lumiere.application.movies_writer import MoviesWriter
from lumiere.application.people_writer import PeopleWriter
from lumiere.application.ports.movies import MoviesRepository
from lumiere.application.ports.people import PeopleRepository
from lumiere.domain.movie_search import MovieSearchCandidate
from lumiere.domain.people import PersonSummary
from tests.fakes.movie_search import sample_movie
from tests.fakes.search import sample_person


@pytest.fixture
def exported(
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[InMemorySpanExporter]:
    exporter = InMemorySpanExporter()
    logfire.configure(
        send_to_logfire=False,
        console=False,
        inspect_arguments=False,
        additional_span_processors=[SimpleSpanProcessor(exporter)],
    )
    monkeypatch.setattr(telemetry, "_enabled", True)
    yield exporter


@pytest.fixture
def store() -> Iterator["SqlStore"]:
    engine = create_engine("sqlite:///:memory:", hide_parameters=True)
    telemetry.instrument_database(engine)
    yield SqlStore(engine)
    engine.dispose()


class SqlStore:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        self.failures = 0
        self.commits = 0
        self.entered = asyncio.Event()
        self.release = asyncio.Event()
        self.release.set()

    def __call__(self) -> "SqlUow":
        return SqlUow(self)

    async def write(self) -> None:
        with self.engine.connect() as connection:
            connection.execute(text("SELECT :value"), {"value": "SENTINEL_PAYLOAD"})
        self.entered.set()
        await self.release.wait()
        if self.failures:
            self.failures -= 1
            raise RuntimeError("SENTINEL_EXCEPTION")


class SqlPeopleRepository:
    def __init__(self, store: SqlStore) -> None:
        self.store = store

    async def upsert_batch(self, people: tuple[PersonSummary, ...]) -> None:
        await self.store.write()


class SqlMoviesRepository:
    def __init__(self, store: SqlStore) -> None:
        self.store = store

    async def upsert_batch(self, movies: tuple[MovieSearchCandidate, ...]) -> None:
        await self.store.write()


class SqlUow:
    def __init__(self, store: SqlStore) -> None:
        self.store = store
        self.people: PeopleRepository = SqlPeopleRepository(store)
        self.movies: MoviesRepository = SqlMoviesRepository(store)

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        pass

    async def commit(self) -> None:
        self.store.commits += 1

    async def rollback(self) -> None:
        pass


def make_writer(
    kind: str, store: SqlStore
) -> tuple[MoviesWriter | PeopleWriter, Callable[[int], bool]]:
    if kind == "movies":
        movies = MoviesWriter(
            store,
            retry_delay=0.01,
            shutdown_timeout=0.01,
            report=telemetry.record_movies_write,
            observe=telemetry.observe_movies_write,
        )
        return movies, lambda identifier: movies.enqueue(
            (sample_movie(provider_id=identifier),)
        )
    people = PeopleWriter(
        store,
        retry_delay=0.01,
        shutdown_timeout=0.01,
        report=telemetry.record_people_write,
        observe=telemetry.observe_people_write,
    )
    return people, lambda identifier: people.enqueue((sample_person(identifier),))


@pytest.mark.parametrize("kind", ["movies", "people"])
@pytest.mark.parametrize("failures", [0, 1, 3])
async def test_one_operation_span_groups_queries_and_retries(
    kind: str, failures: int, store: SqlStore, exported: InMemorySpanExporter
) -> None:
    store.failures = failures
    writer, enqueue = make_writer(kind, store)
    writer.start()
    try:
        with telemetry.safe_span("request"):
            assert enqueue(1)
        await asyncio.wait_for(writer.drain(), 1)
    finally:
        await writer.close()
    spans = exported.get_finished_spans()
    operations = [s for s in spans if s.name == f"{kind}.persistence"]
    assert len(operations) == 1
    operation = operations[0]
    attributes = dict(operation.attributes or {})
    assert attributes["event_kind"] == ("failed" if failures == 3 else "succeeded")
    assert attributes["attempt"] == min(failures + 1, 3)
    duration = attributes["duration_ms"]
    assert isinstance(duration, int)
    assert duration >= min(failures, 2) * 10
    queries = [s for s in spans if s.name == "database.query"]
    assert len(queries) == min(failures + 1, 3)
    assert operation.context is not None
    assert operation.start_time is not None and operation.end_time is not None
    for query in queries:
        assert query.parent == operation.context
        assert query.start_time is not None and query.end_time is not None
        assert (
            operation.start_time
            <= query.start_time
            <= query.end_time
            <= operation.end_time
        )
    assert store.commits == (0 if failures == 3 else 1)
    assert not any(
        s.name == f"{kind}.persistence"
        and (s.attributes or {}).get("event_kind") in {"started", "retry"}
        for s in spans
    )
    retries = [s for s in spans if (s.attributes or {}).get("event_kind") == "retry"]
    assert len(retries) == min(failures, 2)
    assert all(s.parent == operation.context for s in retries)
    assert "SENTINEL" not in json.dumps([dict(s.attributes or {}) for s in spans])


@pytest.mark.parametrize("kind", ["movies", "people"])
async def test_concurrent_batches_have_distinct_operation_parents(
    kind: str, store: SqlStore, exported: InMemorySpanExporter
) -> None:
    store.release.clear()
    writer, enqueue = make_writer(kind, store)
    writer.start()
    try:
        assert enqueue(1) and enqueue(2)
        await asyncio.wait_for(store.entered.wait(), 1)
        await asyncio.sleep(0)
        store.release.set()
        await asyncio.wait_for(writer.drain(), 1)
    finally:
        await writer.close()
    spans = exported.get_finished_spans()
    operations = [s for s in spans if s.name == f"{kind}.persistence"]
    queries = [s for s in spans if s.name == "database.query"]
    assert len(operations) == len(queries) == 2
    assert {s.context.span_id for s in operations if s.context} == {
        s.parent.span_id for s in queries if s.parent
    }
    assert len({s.parent.span_id for s in queries if s.parent}) == 2


@pytest.mark.parametrize("kind", ["movies", "people"])
async def test_shutdown_cancellation_closes_operation_span(
    kind: str, store: SqlStore, exported: InMemorySpanExporter
) -> None:
    store.release.clear()
    writer, enqueue = make_writer(kind, store)
    writer.start()
    try:
        assert enqueue(1)
        await asyncio.wait_for(store.entered.wait(), 1)
    finally:
        await writer.close()
    operations = [
        s for s in exported.get_finished_spans() if s.name == f"{kind}.persistence"
    ]
    assert len(operations) == 1
    assert (operations[0].attributes or {}).get("event_kind") == "cancelled"
    assert (operations[0].attributes or {}).get("attempt") == 1
    assert store.commits == writer.outstanding == writer.in_flight == 0


@pytest.mark.parametrize("kind", ["movies", "people"])
@pytest.mark.parametrize("mode", ["disabled", "broken"])
async def test_telemetry_outage_does_not_prevent_persistence(
    kind: str,
    mode: str,
    store: SqlStore,
    exported: InMemorySpanExporter,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broken(*args: object, **kwargs: object) -> None:
        raise RuntimeError("SENTINEL_EXPORTER")

    if mode == "disabled":
        monkeypatch.setattr(telemetry, "_enabled", False)
    else:
        monkeypatch.setattr(logfire, "span", broken)
        monkeypatch.setattr(logfire, "info", broken)
    writer, enqueue = make_writer(kind, store)
    writer.start()
    try:
        assert enqueue(1)
        await asyncio.wait_for(writer.drain(), 1)
    finally:
        await writer.close()
    assert store.commits == 1
    assert not exported.get_finished_spans()


@pytest.mark.parametrize("kind", ["movies", "people"])
async def test_attribute_outage_still_closes_queries_and_operation(
    kind: str,
    store: SqlStore,
    exported: InMemorySpanExporter,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    original = logfire.LogfireSpan.set_attribute

    def fail_sql_attribute(span: logfire.LogfireSpan, key: str, value: object) -> None:
        if key == "db.query.text":
            raise RuntimeError("SENTINEL_ATTRIBUTE_OUTAGE")
        original(span, key, value)

    monkeypatch.setattr(logfire.LogfireSpan, "set_attribute", fail_sql_attribute)
    store.failures = 1
    writer, enqueue = make_writer(kind, store)
    writer.start()
    try:
        assert enqueue(1)
        await asyncio.wait_for(writer.drain(), 1)
    finally:
        await writer.close()
    spans = exported.get_finished_spans()
    operations = [s for s in spans if s.name == f"{kind}.persistence"]
    queries = [s for s in spans if s.name == "database.query"]
    assert len(operations) == 1 and len(queries) == 2
    assert all(query.parent == operations[0].context for query in queries)
    assert store.commits == 1
