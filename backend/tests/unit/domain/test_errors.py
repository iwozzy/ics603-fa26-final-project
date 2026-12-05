from lumiere.domain.errors import (
    HydrationFailed,
    HydrationThrottled,
    ProviderThrottled,
    SearchFailed,
    SearchThrottled,
)


def test_throttle_types_share_provider_base() -> None:
    h, s = HydrationThrottled(3.0), SearchThrottled(None)
    assert isinstance(h, ProviderThrottled) and isinstance(h, HydrationFailed)
    assert h.category == "provider_throttled" and h.retryable is True
    assert h.retry_after_seconds == 3.0 and h.received_at_monotonic is None
    assert isinstance(s, ProviderThrottled) and isinstance(s, SearchFailed)
    assert s.category == "provider_throttled" and s.retry_after_seconds is None
    assert s.received_at_monotonic is None
