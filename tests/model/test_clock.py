import pytest

from keycardsim.model.clock import Clock


def test_advance_runs_due_callbacks_in_time_order() -> None:
    clock = Clock()
    calls: list[tuple[str, float]] = []
    clock.call_later(2.0, lambda: calls.append(("b", clock.now)))
    clock.call_later(1.0, lambda: calls.append(("a", clock.now)))
    clock.advance(3.0)
    assert calls == [("a", 1.0), ("b", 2.0)]
    assert clock.now == 3.0


def test_callbacks_after_the_window_wait() -> None:
    clock = Clock()
    calls: list[int] = []
    clock.call_later(5.0, lambda: calls.append(1))
    clock.advance(4.9)
    assert calls == []
    clock.advance(0.2)
    assert calls == [1]


def test_cancelled_timer_never_runs() -> None:
    clock = Clock()
    calls: list[int] = []
    timer = clock.call_later(1.0, lambda: calls.append(1))
    timer.cancel()
    clock.advance(2.0)
    assert calls == []


def test_a_callback_can_schedule_inside_the_same_advance() -> None:
    clock = Clock()
    calls: list[float] = []

    def tick() -> None:
        calls.append(clock.now)
        clock.call_later(1.0, tick)

    clock.call_later(1.0, tick)
    clock.advance(3.5)
    assert calls == [1.0, 2.0, 3.0]


def test_negative_delay_raises() -> None:
    with pytest.raises(ValueError):
        Clock().call_later(-0.1, lambda: None)


def test_negative_advance_raises() -> None:
    with pytest.raises(ValueError):
        Clock().advance(-1.0)
