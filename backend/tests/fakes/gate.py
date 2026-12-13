from collections.abc import Awaitable, Callable

from lumiere.application.ports.clock import Clock
from lumiere.application.ports.usage import UsageAdmission
from lumiere.domain.access import GuestContext
from tests.fakes.search import FakeClock


class AdmittingGate:
    """A gate with no waiting: admit and charge, then run the operation."""

    def __init__(self, admission: UsageAdmission, clock: Clock | None = None) -> None:
        self.admission = admission
        self.clock = clock or FakeClock()
        self.runs = 0
        self.error: BaseException | None = None
        self.cooling = False

    def cooling_down(self) -> bool:
        return self.cooling

    async def run[T](
        self, context: GuestContext | None, operation: Callable[[], Awaitable[T]]
    ) -> T:
        self.runs += 1
        if self.error is not None:
            raise self.error
        if context is not None:
            await self.admission.admit_and_charge(context, self.clock.now())
        return await operation()


class RecordingGate:
    """A gate with no waiting that records the guest context of every run."""

    def __init__(self) -> None:
        self.contexts: list[GuestContext | None] = []
        self.cooling = False

    def cooling_down(self) -> bool:
        return self.cooling

    async def run[T](
        self, context: GuestContext | None, operation: Callable[[], Awaitable[T]]
    ) -> T:
        self.contexts.append(context)
        return await operation()
