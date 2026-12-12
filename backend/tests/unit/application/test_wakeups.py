from lumiere.application.wakeups import Wakeups


def test_calls_every_listener_in_order() -> None:
    calls: list[str] = []
    wake = Wakeups(lambda: calls.append("first"), lambda: calls.append("second"))
    wake()
    assert calls == ["first", "second"]


def test_failing_listener_does_not_stop_the_rest() -> None:
    calls: list[str] = []

    def failing() -> None:
        calls.append("failing")
        raise RuntimeError("synthetic")

    wake = Wakeups(failing, lambda: calls.append("after"))
    wake()
    assert calls == ["failing", "after"]
