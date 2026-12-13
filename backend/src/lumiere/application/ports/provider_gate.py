from collections.abc import Awaitable, Callable
from typing import Protocol

from lumiere.domain.access import GuestContext


class ProviderGate(Protocol):
    """The one shared line every TMDB request waits in before it starts."""

    def cooling_down(self) -> bool:
        """True during a 429 cooldown; callers that must not wait can skip the provider."""
        ...

    async def run[T](
        self, context: GuestContext, operation: Callable[[], Awaitable[T]]
    ) -> T: ...
