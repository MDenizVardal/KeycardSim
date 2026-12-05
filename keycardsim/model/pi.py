"""The Pi's door program: polls readers, applies the rules and drives pins (spec §3.7)."""

from keycardsim.model.clock import Clock, Timer
from keycardsim.model.devices import Camera, Mcp23017, Reader
from keycardsim.model.pins import BUTTON_GPIO, ExpanderPin, Gpio, Output, PinLevels, PinPlan
from keycardsim.model.records import Decision
from keycardsim.model.rules import decide
from keycardsim.model.store import Store

STEP_SECONDS = 0.05
UNLOCK_SECONDS = 3.0
DEBOUNCE_SECONDS = 2.0
DENY_LED_SECONDS = 2.0
EMERGENCY_MAX_SECONDS = 15.0
BUTTON_DEBOUNCE_SECONDS = 0.05
REINIT_DELAY_SECONDS = 0.3


class PiProgram:
    def __init__(
        self,
        clock: Clock,
        plan: PinPlan,
        levels: PinLevels,
        readers: dict[int, Reader],
        cameras: dict[int, Camera],
        expanders: list[Mcp23017],
        store: Store,
    ) -> None:
        self._clock = clock
        self._plan = plan
        self._levels = levels
        self._readers = readers
        self._cameras = cameras
        self._expanders = expanders
        self._store = store
        self.emergency = False
        self.interference = False
        self.reinit_fix = True
        self.released_at: dict[int, float] = {}
        self._seen: dict[tuple[int, str], float] = {}
        self._unlock_ends: dict[int, float] = {}
        self._unlock_timers: dict[int, Timer] = {}
        self._red_timers: dict[int, Timer] = {}
        self._reinit_timer: Timer | None = None
        self._button_low = False
        self._last_press = float("-inf")

    def start(self) -> None:
        self._clock.call_later(STEP_SECONDS, self._tick)

    def step(self) -> None:
        self._check_button()
        for door_id, reader in self._readers.items():
            uid = reader.read_uid()
            if uid is not None:
                self._on_card(door_id, uid)

    def set_emergency(self, active: bool, actor: str) -> None:
        if active == self.emergency:
            raise ValueError(f"emergency is already {'on' if active else 'off'}")
        self.emergency = active
        self._store.add_emergency(self._clock.now, active, actor)
        for door_id in self._plan.doors:
            if active:
                self._pulse(door_id, EMERGENCY_MAX_SECONDS)
            elif door_id in self._unlock_ends:
                self._unlock_timers[door_id].cancel()
                self._release(door_id)

    def _tick(self) -> None:
        self.step()
        self._clock.call_later(STEP_SECONDS, self._tick)

    def _check_button(self) -> None:
        low = not self._levels.get(Gpio(BUTTON_GPIO))
        falling = low and not self._button_low
        self._button_low = low
        if falling and self._clock.now - self._last_press >= BUTTON_DEBOUNCE_SECONDS:
            self._last_press = self._clock.now
            self.set_emergency(not self.emergency, "button")

    def _on_card(self, door_id: int, uid: str) -> None:
        key = (door_id, uid)
        last = self._seen.get(key)
        self._seen[key] = self._clock.now  # every read refreshes: a held card counts once
        if last is not None and self._clock.now - last < DEBOUNCE_SECONDS:
            return
        verdict = decide(self._store.card(uid), door_id, self.emergency)
        frame = None
        if verdict.photo:
            name = self._store.door(door_id).name
            frame = self._cameras[door_id].capture(name, self._clock.now, uid)
        self._store.add_entry(self._clock.now, door_id, uid, verdict, frame)
        if verdict.decision is Decision.UNLOCK:
            self._pulse(door_id, UNLOCK_SECONDS)
        else:
            self._flash_red(door_id)

    def _pulse(self, door_id: int, seconds: float) -> None:
        end = self._clock.now + seconds
        current = self._unlock_ends.get(door_id)
        if current is not None:
            if end <= current:
                return
            self._unlock_timers[door_id].cancel()
        self._unlock_ends[door_id] = end
        self._unlock_timers[door_id] = self._clock.call_later(
            seconds, lambda: self._release(door_id)
        )
        if current is None:
            pins = self._plan.doors[door_id]
            self._write(pins.relay, False)  # active low: low pulls the relay in
            self._write(pins.green, True)
            self._relay_changed()

    def _release(self, door_id: int) -> None:
        pins = self._plan.doors[door_id]
        self._write(pins.relay, True)
        self._write(pins.green, False)
        del self._unlock_ends[door_id]
        del self._unlock_timers[door_id]
        self.released_at[door_id] = self._clock.now
        self._relay_changed()

    def _flash_red(self, door_id: int) -> None:
        if door_id in self._red_timers:
            self._red_timers[door_id].cancel()
        self._write(self._plan.doors[door_id].red, True)
        self._red_timers[door_id] = self._clock.call_later(
            DENY_LED_SECONDS, lambda: self._red_off(door_id)
        )

    def _red_off(self, door_id: int) -> None:
        del self._red_timers[door_id]
        self._write(self._plan.doors[door_id].red, False)

    def _relay_changed(self) -> None:
        if self.interference:
            for reader in self._readers.values():
                reader.disturb()
        if self.reinit_fix:
            if self._reinit_timer is not None:
                self._reinit_timer.cancel()
            self._reinit_timer = self._clock.call_later(
                REINIT_DELAY_SECONDS, self._reinit_readers
            )

    def _reinit_readers(self) -> None:
        self._reinit_timer = None
        for reader in self._readers.values():
            reader.reinit()

    def _write(self, pin: Output, level: bool) -> None:
        if self._levels.get(pin) == level:
            return
        self._levels.set_output(pin, level)
        if isinstance(pin, ExpanderPin):
            self._expanders[pin.chip].record_write(self._clock.now)
