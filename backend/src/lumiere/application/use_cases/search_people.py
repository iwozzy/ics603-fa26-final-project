from lumiere.application.ports.catalog import PeopleCatalog
from lumiere.application.ports.people import PeoplePersistenceQueue
from lumiere.application.ports.provider_gate import ProviderGate
from lumiere.domain.access import GuestContext
from lumiere.domain.errors import SearchFailed
from lumiere.domain.people import PersonSummary, SearchPeopleResult, normalize_query


class SearchPeople:
    def __init__(
        self,
        catalog: PeopleCatalog,
        gate: ProviderGate,
        people_queue: PeoplePersistenceQueue,
    ) -> None:
        self.catalog = catalog
        self.gate = gate
        self.people_queue = people_queue

    async def execute(
        self, raw_query: str, context: GuestContext
    ) -> SearchPeopleResult:
        query = normalize_query(raw_query)

        async def fetch() -> tuple[PersonSummary, ...]:
            try:
                return await self.catalog.search_first_page(query)
            except Exception:  # noqa: BLE001 — translate provider failures; cancellation propagates
                raise SearchFailed("provider") from None

        # The gate admits and charges at start; its own failures propagate unchanged.
        candidates = await self.gate.run(context, fetch)
        selected = candidates[:7]
        if selected:
            try:
                self.people_queue.enqueue(selected)
            except Exception:  # noqa: BLE001, S110 — persistence never gates search
                pass
        return SearchPeopleResult(query, selected)
