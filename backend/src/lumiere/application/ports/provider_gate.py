from collections.abc import Awaitable, Callable
from typing import Protocol

from lumiere.domain.access import GuestContext


class ProviderGate(Protocol):
    """The one shared line every TMDB request waits in before it starts.

    A ``None`` context is uncharged background work: no quota charge and no
    per-minute admission, but the same line, limits, cooldown and shutdown.
    """

    def cooling_down(self) -> bool:
        """True during a 429 cooldown; callers that must not wait can skip the provider."""
        ...

    async def run[T](
        self, context: GuestContext | None, operation: Callable[[], Awaitable[T]]
    ) -> T: ...
