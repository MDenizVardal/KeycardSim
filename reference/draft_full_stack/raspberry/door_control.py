"""Relays, status LEDs and the emergency button. Pins are BCM numbers.

Every method except the button handler runs on the event loop thread.
"""

import asyncio
from collections.abc import Callable

from gpiozero import LED, Button, Factory, OutputDevice

RELAY_PINS = {1: 17, 2: 27}
GREEN_PINS = {1: 5, 2: 12}
RED_PINS = {1: 6, 2: 16}
BUTTON_PIN = 22


class DoorControl:
    def __init__(self, on_change: Callable[[int, bool], None], pin_factory: Factory | None = None):
        self._loop = asyncio.get_running_loop()
        self._on_change = on_change
        # The relay board is active-low: gpiozero drives the pin high while the lock is off.
        self._relays = {
            d: OutputDevice(p, active_high=False, initial_value=False, pin_factory=pin_factory)
            for d, p in RELAY_PINS.items()
        }
        self._green = {d: LED(p, pin_factory=pin_factory) for d, p in GREEN_PINS.items()}
        self._red = {d: LED(p, pin_factory=pin_factory) for d, p in RED_PINS.items()}
        self._button = Button(BUTTON_PIN, pull_up=True, bounce_time=0.05, pin_factory=pin_factory)
        self._until: dict[int, float] = {}  # door_id -> loop time its lock switches off
        self._lock_timers: dict[int, asyncio.TimerHandle] = {}
        self._red_timers: dict[int, asyncio.TimerHandle] = {}

    def on_emergency_button(self, callback: Callable[[], None]) -> None:
        """gpiozero calls the button from its own thread; the callback runs on the loop."""
        self._button.when_pressed = lambda: self._loop.call_soon_threadsafe(callback)

    def is_unlocked(self, door_id: int) -> bool:
        return door_id in self._until

    def unlock(self, door_id: int, seconds: float) -> None:
        until = self._loop.time() + seconds
        if until <= self._until.get(door_id, 0.0):
            return  # already unlocked for at least as long
        was_locked = door_id not in self._until
        self._until[door_id] = until
        if door_id in self._lock_timers:
            self._lock_timers.pop(door_id).cancel()
        self._relays[door_id].on()
        self._green[door_id].on()
        self._lock_timers[door_id] = self._loop.call_later(seconds, self.lock, door_id)
        if was_locked:
            self._on_change(door_id, True)

    def lock(self, door_id: int) -> None:
        if door_id in self._lock_timers:
            self._lock_timers.pop(door_id).cancel()
        was_unlocked = self._until.pop(door_id, None) is not None
        self._relays[door_id].off()
        self._green[door_id].off()
        if was_unlocked:
            self._on_change(door_id, False)

    def show_denied(self, door_id: int, seconds: float) -> None:
        if door_id in self._red_timers:
            self._red_timers.pop(door_id).cancel()
        self._red[door_id].on()
        self._red_timers[door_id] = self._loop.call_later(seconds, self._red[door_id].off)

    def close(self) -> None:
        for timer in [*self._lock_timers.values(), *self._red_timers.values()]:
            timer.cancel()
        for device in [*self._relays.values(), *self._green.values(), *self._red.values()]:
            device.off()
            device.close()
        self._button.close()
