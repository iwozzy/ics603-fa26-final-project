from collections.abc import Awaitable, Callable
from typing import Protocol

from lumiere.domain.access import GuestContext


class ProviderGate(Protocol):
    """The one shared line every TMDB request waits in before it starts."""

    async def run[T](
        self, context: GuestContext, operation: Callable[[], Awaitable[T]]
    ) -> T: ...
