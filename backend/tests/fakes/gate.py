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

    async def run[T](
        self, context: GuestContext, operation: Callable[[], Awaitable[T]]
    ) -> T:
        self.runs += 1
        if self.error is not None:
            raise self.error
        await self.admission.admit_and_charge(context, self.clock.now())
        return await operation()
