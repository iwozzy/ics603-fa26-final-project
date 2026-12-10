from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager


@contextmanager
def observed[O](
    observe: Callable[[O], AbstractContextManager[None]] | None, observation: O
) -> Iterator[None]:
    """Run the body inside the observer's context; the observer can never fail it.

    The observer sees no exception content and cannot suppress cancellation.
    """
    manager = None
    if observe is not None:
        try:
            manager = observe(observation)
            manager.__enter__()
        except Exception:  # noqa: BLE001 — observation cannot prevent the work
            manager = None
    try:
        yield
    finally:
        if manager is not None:
            try:
                manager.__exit__(None, None, None)
            except Exception:  # noqa: BLE001, S110 — best-effort observation
                pass
