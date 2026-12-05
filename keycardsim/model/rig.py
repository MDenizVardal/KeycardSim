"""Rig: the one object the UI talks to. Builds the clock, pins, devices, store and Pi program."""

from dataclasses import dataclass
from datetime import datetime

from keycardsim.model.clock import Clock
from keycardsim.model.devices import (
    Button,
    Camera,
    DiodeMode,
    Mcp23017,
    Reader,
    relay_energized,
    supply_shorted,
)
from keycardsim.model.electrical import ElectricalReport, compute
from keycardsim.model.pi import PiProgram
from keycardsim.model.pins import (
    EXPANDER_BASE_ADDRESS,
    Output,
    PinLevels,
    PinPlan,
    Wiring,
    build_pin_plan,
)
from keycardsim.model.records import Card, LogEntry, Role
from keycardsim.model.report import LogReport, ReportFilters, build_report
from keycardsim.model.store import Store, normalize_uid

TAP_SECONDS = 0.5
BUTTON_HOLD_SECONDS = 0.2
I2C_FLASH_SECONDS = 0.15
REINIT_BADGE_SECONDS = 0.5


@dataclass(frozen=True)
class DoorState:
    id: int
    name: str
    relay_closed: bool
    lock_open: bool
    green: bool
    red: bool
    reader_card: str | None
    reader_deaf: bool
    reinit_recent: bool
    released_at: float | None


@dataclass(frozen=True)
class RigState:
    time: float
    started_at: datetime
    plan: PinPlan
    levels: dict[Output, bool]
    doors: list[DoorState]
    cards: list[Card]
    log: list[LogEntry]
    emergency: bool
    button_pressed: bool
    shorted: bool
    diode: DiodeMode
    interference: bool
    reinit_fix: bool
    electrical: ElectricalReport
    i2c_active: bool


class Rig:
    def __init__(self, doors: int, wiring: Wiring, started_at: datetime | None = None) -> None:
        self.started_at = started_at if started_at is not None else datetime.now()
        self.plan = build_pin_plan(doors, wiring)
        self._clock = Clock()
        self._levels = PinLevels(self.plan)
        self._readers = {d: Reader(self._clock) for d in self.plan.doors}
        self._expanders = [
            Mcp23017(EXPANDER_BASE_ADDRESS + i) for i in range(self.plan.expanders)
        ]
        self._button = Button(self._levels)
        self._store = Store(doors)
        self._diode = DiodeMode.CORRECT
        self._pi = PiProgram(
            self._clock,
            self.plan,
            self._levels,
            self._readers,
            {d: Camera() for d in self.plan.doors},
            self._expanders,
            self._store,
        )
        self._pi.start()

    def advance(self, seconds: float) -> None:
        self._clock.advance(seconds)

    def tap(self, uid: str, door_id: int) -> None:
        if door_id not in self._readers:
            raise ValueError(f"unknown door {door_id}")
        self._readers[door_id].place(normalize_uid(uid), TAP_SECONDS)

    def click_button(self) -> None:
        self._button.press()
        self._clock.call_later(BUTTON_HOLD_SECONDS, self._button.release)

    def set_emergency(self, active: bool) -> None:
        self._pi.set_emergency(active, "app")

    def set_interference(self, on: bool) -> None:
        self._pi.interference = on

    def set_reinit_fix(self, on: bool) -> None:
        self._pi.reinit_fix = on

    def set_diode(self, mode: DiodeMode) -> None:
        self._diode = mode

    def add_card(self, uid: str, label: str, role: Role, door_id: int | None) -> Card:
        return self._store.add_card(uid, label, role, door_id)

    def revoke_card(self, uid: str) -> None:
        self._store.revoke_card(uid)

    def assign_card(self, uid: str, door_id: int) -> None:
        self._store.assign_card(uid, door_id)

    def rename_card(self, uid: str, label: str) -> None:
        self._store.rename_card(uid, label)

    def rename_door(self, door_id: int, name: str) -> None:
        self._store.rename_door(door_id, name)

    def report(self, filters: ReportFilters, generated_at: datetime) -> LogReport:
        return build_report(self._store, filters, self.started_at, generated_at, self.plan.wiring)

    def state(self) -> RigState:
        now = self._clock.now
        levels = self._levels.snapshot()
        closed = {d: relay_energized(levels, pins) for d, pins in self.plan.doors.items()}
        shorted = supply_shorted(self._diode, any(closed.values()))
        doors = []
        for door in self._store.doors():
            pins = self.plan.doors[door.id]
            reader = self._readers[door.id]
            doors.append(
                DoorState(
                    id=door.id,
                    name=door.name,
                    relay_closed=closed[door.id],
                    lock_open=closed[door.id] and not shorted,
                    green=levels[pins.green],
                    red=levels[pins.red],
                    reader_card=reader.card(),
                    reader_deaf=reader.deaf,
                    reinit_recent=reader.reinit_at is not None
                    and now - reader.reinit_at < REINIT_BADGE_SECONDS,
                    released_at=self._pi.released_at.get(door.id),
                )
            )
        i2c_active = any(
            chip.last_write is not None and now - chip.last_write < I2C_FLASH_SECONDS
            for chip in self._expanders
        )
        return RigState(
            time=now,
            started_at=self.started_at,
            plan=self.plan,
            levels=levels,
            doors=doors,
            cards=self._store.cards(),
            log=self._store.log(),
            emergency=self._pi.emergency,
            button_pressed=self._button.pressed,
            shorted=shorted,
            diode=self._diode,
            interference=self._pi.interference,
            reinit_fix=self._pi.reinit_fix,
            electrical=compute(self.plan, levels, self._diode),
            i2c_active=i2c_active,
        )
