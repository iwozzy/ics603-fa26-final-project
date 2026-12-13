import asyncio
from collections import deque
from collections.abc import Awaitable, Callable

from lumiere.application.ports.hydration_clock import HydrationClock
from lumiere.application.ports.usage import UsageAdmission
from lumiere.domain.access import GuestContext
from lumiere.domain.errors import ProviderThrottled

_START_WINDOW_SECONDS = 1.0
_MIN_COOLDOWN_SECONDS = 60.0


class ProviderGateClosed(asyncio.CancelledError):
    """The gate refused a start because shutdown has begun."""


class ProviderDispatch:
    """Shared TMDB gate for every provider call on a single event loop.

    Callers wait in one strict first-come line: the lock is held while the head
    of the line waits for capacity, so a later caller can never start first.
    """

    def __init__(
        self,
        admission: UsageAdmission,
        clock: HydrationClock,
        *,
        rate_limit: int = 10,
        max_in_flight: int = 10,
    ) -> None:
        if min(rate_limit, max_in_flight) <= 0:
            raise ValueError("provider dispatch limits must be positive")
        self._admission = admission
        self._clock = clock
        self._rate_limit = rate_limit
        self._max_in_flight = max_in_flight
        self._starts: deque[float] = deque()
        self._cooldown_until = float("-inf")
        self._shutdown_deadline: float | None = None
        self._in_flight = 0
        self._capacity_available = asyncio.Event()
        self._capacity_available.set()
        self._line = asyncio.Lock()  # asyncio.Lock wakes waiters in arrival order.

    def stop_at(self, deadline: float) -> None:
        """Reject new starts at the event loop's monotonic drain deadline."""
        self._shutdown_deadline = deadline

    def observe_throttle(self, error: ProviderThrottled) -> None:
        """Apply a 429 immediately, retaining its receipt time across stream cleanup."""
        if error.received_at_monotonic is None:
            error.received_at_monotonic = self._clock.monotonic()
        delay = max(_MIN_COOLDOWN_SECONDS, error.retry_after_seconds or 0)
        self._cooldown_until = max(
            self._cooldown_until, error.received_at_monotonic + delay
        )

    def cooling_down(self) -> bool:
        """True during a 429 cooldown; callers that must not wait can skip the provider."""
        return self._clock.monotonic() < self._cooldown_until

    async def run[T](
        self,
        context: GuestContext | None,
        operation: Callable[[], Awaitable[T]],
    ) -> T:
        """Start ``operation`` in line; ``None`` is uncharged background work."""
        async with self._line:
            await self._wait_for_availability()
            now = self._clock.now()
            # Existing usage admission never yields. Gates, charge, and provider
            # entry happen in one event-loop turn.
            if (
                self._shutdown_deadline is not None
                and asyncio.get_running_loop().time() >= self._shutdown_deadline
            ):
                # A ready waiter can resume before the shutdown task cancels it.
                raise ProviderGateClosed
            if context is not None:
                await self._admission.admit_and_charge(context, now)
            self._starts.append(self._clock.monotonic())
            self._in_flight += 1
            if self._in_flight == self._max_in_flight:
                self._capacity_available.clear()
        try:
            return await operation()
        except ProviderThrottled as error:
            self.observe_throttle(error)
            raise
        finally:
            self._in_flight -= 1
            self._capacity_available.set()

    async def _wait_for_availability(self) -> None:
        while True:
            if self._in_flight == self._max_in_flight:
                await self._capacity_available.wait()
                continue

            now = self._clock.monotonic()
            while self._starts and self._starts[0] + _START_WINDOW_SECONDS <= now:
                self._starts.popleft()
            ready_at = self._cooldown_until
            if len(self._starts) == self._rate_limit:
                ready_at = max(ready_at, self._starts[0] + _START_WINDOW_SECONDS)
            if ready_at <= now:
                return
            await self._clock.sleep(ready_at - now)
