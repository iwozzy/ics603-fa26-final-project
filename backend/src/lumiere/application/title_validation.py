import asyncio

from lumiere.application.ports.catalog import MovieCatalog
from lumiere.application.ports.provider_gate import ProviderGate
from lumiere.application.provider_dispatch import ProviderGateClosed
from lumiere.domain.access import GuestContext
from lumiere.domain.errors import SearchFailed
from lumiere.domain.movie_search import MovieSearchCandidate
from lumiere.domain.search import normalize_movie_query

type TitlePage = tuple[MovieSearchCandidate, ...]


class TitleValidator:
    """Search each model-supplied title on the catalog concurrently, within one deadline.

    Shared by note/photo extraction and movie suggestions.
    """

    def __init__(
        self, catalog: MovieCatalog, gate: ProviderGate, *, phase_timeout: float = 10
    ) -> None:
        self.catalog = catalog
        self.gate = gate
        self.phase_timeout = phase_timeout

    async def search(
        self, titles: tuple[str, ...], context: GuestContext
    ) -> list[TitlePage | None]:
        """Search concurrently; a title that fails or is still pending drops out.

        ``None`` marks a transient drop-out; a deterministic miss is an empty page.
        """
        tasks = [asyncio.create_task(self._search(t, context)) for t in titles]
        done: set[asyncio.Task[TitlePage | None]] = set()
        try:
            if tasks:
                done, _ = await asyncio.wait(tasks, timeout=self.phase_timeout)
        finally:
            # Request cancellation and the phase deadline both end every search.
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        return [
            task.result()
            if task in done and not task.cancelled() and task.exception() is None
            else None
            for task in tasks
        ]

    async def _search(self, title: str, context: GuestContext) -> TitlePage | None:
        try:
            query = normalize_movie_query(title)
        except SearchFailed:
            return ()  # Invalid on every retry: a miss, not a transient drop-out.

        async def fetch() -> TitlePage:
            return await self.catalog.search_first_page(query)

        try:
            return await self.gate.run(context, fetch)
        except ProviderGateClosed:
            # Shutdown refusal is not request cancellation: only this title drops out.
            return None
        except Exception:  # noqa: BLE001 — quota, provider, or throttle: the title drops out
            return None
