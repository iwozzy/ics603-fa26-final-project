import asyncio

from lumiere.application.movie_credits_writer import MovieCreditsWriter
from lumiere.application.ports.movie_credits import StampOnly
from lumiere.application.ports.persistence import WriteEvent
from tests.fakes.movie_credits import MemoryMovieCredits, hydrated_movie


async def test_batch_splits_into_hydrated_and_stamp_only() -> None:
    store = MemoryMovieCredits()
    writer = MovieCreditsWriter(store)
    writer.start()
    try:
        assert writer.enqueue((hydrated_movie(1), StampOnly(2)))
        await asyncio.wait_for(writer.drain(), 1)
    finally:
        await writer.close()
    assert store.write_attempts == [([1], [2])]
    assert store.writes == [([1], [2])]


def test_defaults_give_writes_thirty_seconds() -> None:
    writer = MovieCreditsWriter(MemoryMovieCredits())
    assert writer.attempt_timeout == 30
    assert writer.max_attempts == 3
    assert writer.retry_delay == 1
    assert writer.name == "movie_credits"


async def test_a_failing_write_is_retried() -> None:
    store = MemoryMovieCredits()
    failures = [RuntimeError("SENTINEL")]
    store.write_error = lambda hydrated, stamp_only: (
        failures.pop() if failures else None
    )
    events: list[WriteEvent] = []
    writer = MovieCreditsWriter(store, retry_delay=0, report=events.append)
    writer.start()
    try:
        assert writer.enqueue((hydrated_movie(1),))
        await asyncio.wait_for(writer.drain(), 1)
    finally:
        await writer.close()
    assert len(store.write_attempts) == 2
    assert store.writes == [([1], [])]
    assert [event.kind for event in events if event.kind == "retry"] == ["retry"]
