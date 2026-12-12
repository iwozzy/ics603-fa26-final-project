from collections.abc import Callable


class Wakeups:
    """One callback that wakes several background workers, in order.

    A failing listener cannot keep the others asleep.
    """

    def __init__(self, *listeners: Callable[[], None]) -> None:
        self.listeners: tuple[Callable[[], None], ...] = listeners

    def __call__(self) -> None:
        for listener in self.listeners:
            try:
                listener()
            except Exception:  # noqa: BLE001, S112 — a wake-up is best effort
                continue
