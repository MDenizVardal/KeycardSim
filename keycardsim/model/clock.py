"""Simulated time. The UI advances it with real elapsed time; tests advance it by hand."""

import heapq
import itertools
from collections.abc import Callable
from dataclasses import dataclass, field


@dataclass(order=True)
class _Entry:
    due: float
    seq: int
    fn: Callable[[], None] = field(compare=False)
    cancelled: bool = field(default=False, compare=False)


class Timer:
    def __init__(self, entry: _Entry) -> None:
        self._entry = entry

    def cancel(self) -> None:
        self._entry.cancelled = True


class Clock:
    def __init__(self) -> None:
        self.now = 0.0
        self._queue: list[_Entry] = []
        self._seq = itertools.count()

    def call_later(self, delay: float, fn: Callable[[], None]) -> Timer:
        if delay < 0:
            raise ValueError(f"negative delay {delay}")
        entry = _Entry(self.now + delay, next(self._seq), fn)
        heapq.heappush(self._queue, entry)
        return Timer(entry)

    def advance(self, seconds: float) -> None:
        """Run every callback due within the next `seconds`, in time order."""
        if seconds < 0:
            raise ValueError(f"negative advance {seconds}")
        end = self.now + seconds
        while self._queue and self._queue[0].due <= end:
            entry = heapq.heappop(self._queue)
            if entry.cancelled:
                continue
            self.now = entry.due
            entry.fn()
        self.now = end
