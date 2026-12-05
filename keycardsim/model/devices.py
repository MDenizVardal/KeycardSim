"""Simulated parts: RC522 readers, button, cameras, MCP23017, relays and the 12 V side."""

from collections.abc import Mapping
from enum import StrEnum

from keycardsim.model.clock import Clock
from keycardsim.model.pins import BUTTON_GPIO, DoorPins, Gpio, Output, PinLevels
from keycardsim.model.records import Frame


class DiodeMode(StrEnum):
    CORRECT = "correct"
    MISSING = "missing"
    BACKWARDS = "backwards"


class Reader:
    """RC522: reads the card on it unless lock switching has made it deaf."""

    def __init__(self, clock: Clock) -> None:
        self._clock = clock
        self._uid: str | None = None
        self._until = 0.0
        self.deaf = False
        self.disturbed_at: float | None = None
        self.reinit_at: float | None = None

    def place(self, uid: str, seconds: float) -> None:
        self._uid = uid
        self._until = self._clock.now + seconds

    def card(self) -> str | None:
        if self._uid is None or self._clock.now >= self._until:
            return None
        return self._uid

    def read_uid(self) -> str | None:
        return None if self.deaf else self.card()

    def disturb(self) -> None:
        self.deaf = True
        self.disturbed_at = self._clock.now

    def reinit(self) -> None:
        self.deaf = False
        self.reinit_at = self._clock.now


class Button:
    """Emergency button between GPIO22 (pull-up) and GND."""

    def __init__(self, levels: PinLevels) -> None:
        self._levels = levels
        self._pin = Gpio(BUTTON_GPIO)

    def press(self) -> None:
        self._levels.set_input(self._pin, False)

    def release(self) -> None:
        self._levels.set_input(self._pin, True)

    @property
    def pressed(self) -> bool:
        return not self._levels.get(self._pin)


class Camera:
    """USB webcam, opened only to take a photo."""

    def __init__(self) -> None:
        self.photos = 0

    def capture(self, door_name: str, time: float, uid: str) -> Frame:
        self.photos += 1
        return Frame(door_name, time, uid)


class Mcp23017:
    """I2C I/O expander. Its output levels live in PinLevels; it counts writes for the drawing."""

    def __init__(self, address: int) -> None:
        self.address = address
        self.writes = 0
        self.last_write: float | None = None

    def record_write(self, now: float) -> None:
        self.writes += 1
        self.last_write = now


def relay_energized(levels: Mapping[Output, bool], pins: DoorPins) -> bool:
    """Active low: the relay pulls in while its input is low."""
    return not levels[pins.relay]


def supply_shorted(diode: DiodeMode, any_relay_closed: bool) -> bool:
    """A backwards diode across a lock shorts the 12 V adapter as soon as a relay closes."""
    return diode is DiodeMode.BACKWARDS and any_relay_closed
