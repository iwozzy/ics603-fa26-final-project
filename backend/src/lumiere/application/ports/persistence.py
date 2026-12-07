from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from types import TracebackType
from typing import Literal, Protocol, Self


class BatchUnitOfWork(Protocol):
    async def __aenter__(self) -> Self: ...
    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None: ...
    async def commit(self) -> None: ...


@dataclass(frozen=True)
class WriteEvent:
    kind: Literal["accepted", "dropped", "started", "succeeded", "retry", "failed"]
    outstanding: int
    in_flight: int
    attempt: int = 0
    duration_ms: int = 0


@dataclass
class WriteObservation:
    outstanding: int
    in_flight: int
    event_kind: Literal["succeeded", "failed", "cancelled"] = "failed"
    attempt: int = 0
    duration_ms: int = 0


type ObserveWrite = Callable[[WriteObservation], AbstractContextManager[None]]
