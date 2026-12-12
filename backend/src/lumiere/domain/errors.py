class ProviderThrottled(Exception):
    """A provider asked us to slow down (HTTP 429), whatever the operation."""

    retry_after_seconds: float | None
    received_at_monotonic: float | None

    def _set_throttle(self, retry_after_seconds: float | None) -> None:
        self.retry_after_seconds = retry_after_seconds
        self.received_at_monotonic = None


class SearchFailed(Exception):
    def __init__(self, category: str) -> None:
        self.category = category
        super().__init__(category)


class SearchThrottled(SearchFailed, ProviderThrottled):
    def __init__(self, retry_after_seconds: float | None) -> None:
        super().__init__("provider_throttled")
        self._set_throttle(retry_after_seconds)


class FollowingFailed(Exception):
    def __init__(self, category: str) -> None:
        self.category = category
        super().__init__(category)


class WatchlistFailed(Exception):
    def __init__(self, category: str) -> None:
        self.category = category
        super().__init__(category)


class HydrationFailed(Exception):
    def __init__(self, category: str, *, retryable: bool = False) -> None:
        self.category = category
        self.retryable = retryable
        super().__init__(category)


class HydrationThrottled(HydrationFailed, ProviderThrottled):
    def __init__(self, retry_after_seconds: float | None) -> None:
        super().__init__("provider_throttled", retryable=True)
        self._set_throttle(retry_after_seconds)


class TimelineFailed(Exception):
    def __init__(self, category: str) -> None:
        self.category = category
        super().__init__(category)


class EmbeddingFailed(Exception):
    def __init__(self, category: str) -> None:
        self.category = category
        super().__init__(category)


class MovieDetailsFailed(Exception):
    def __init__(self, category: str) -> None:
        self.category = category
        super().__init__(category)
