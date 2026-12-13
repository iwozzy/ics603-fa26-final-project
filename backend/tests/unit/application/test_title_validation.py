import asyncio
from typing import override
from uuid import uuid4

from lumiere.application.title_validation import TitleValidator
from lumiere.domain.access import GuestContext
from lumiere.domain.movie_search import MovieSearchCandidate
from tests.fakes.gate import AdmittingGate
from tests.fakes.movie_search import FakeMovieCatalog, sample_movie
from tests.fakes.search import FakeAdmission

CONTEXT = GuestContext(uuid4(), "synthetic-ip")


def validator(catalog: FakeMovieCatalog, *, timeout: float = 10) -> TitleValidator:
    return TitleValidator(
        catalog, AdmittingGate(FakeAdmission()), phase_timeout=timeout
    )


class BlockingCatalog(FakeMovieCatalog):
    """Every search waits forever; records how each call ended."""

    def __init__(self) -> None:
        super().__init__((sample_movie(),))
        self.release = asyncio.Event()
        self.outcomes: list[str] = []

    @override
    async def search_first_page(self, query: str) -> tuple[MovieSearchCandidate, ...]:
        self.queries.append(query)
        try:
            await self.release.wait()
        except asyncio.CancelledError:
            self.outcomes.append("cancelled")
            raise
        self.outcomes.append("finished")
        return self.movies


async def test_one_page_per_title_in_order() -> None:
    page_a = (sample_movie(1, title="A"), sample_movie(2, title="A2"))
    page_b = (sample_movie(3, title="B"),)
    catalog = FakeMovieCatalog(pages={"A": page_a, "B": page_b})
    assert await validator(catalog).search(("A", "B"), CONTEXT) == [page_a, page_b]


async def test_invalid_title_is_a_miss() -> None:
    catalog = FakeMovieCatalog((sample_movie(),))
    assert await validator(catalog).search(("   ",), CONTEXT) == [()]
    assert catalog.queries == []


async def test_failing_title_drops_out() -> None:
    page_a = (sample_movie(1, title="A"),)
    catalog = FakeMovieCatalog(pages={"A": page_a}, errors={"B": RuntimeError("x")})
    assert await validator(catalog).search(("A", "B"), CONTEXT) == [page_a, None]


async def test_phase_deadline_cancels_pending() -> None:
    catalog = BlockingCatalog()
    assert await validator(catalog, timeout=0.01).search(("A",), CONTEXT) == [None]
    assert catalog.outcomes == ["cancelled"]
