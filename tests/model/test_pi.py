from dataclasses import dataclass

import pytest

from keycardsim.model.clock import Clock
from keycardsim.model.devices import Camera, Mcp23017, Reader
from keycardsim.model.pi import PiProgram
from keycardsim.model.pins import (
    BUTTON_GPIO,
    EXPANDER_BASE_ADDRESS,
    ExpanderPin,
    Gpio,
    Output,
    PinLevels,
    Wiring,
    build_pin_plan,
)
from keycardsim.model.records import Frame, Reason
from keycardsim.model.store import Store

RELAY1, GREEN1, RED1, RELAY2 = Gpio(17), Gpio(5), Gpio(6), Gpio(27)
BUTTON = Gpio(BUTTON_GPIO)


@dataclass
class Bench:
    clock: Clock
    levels: PinLevels
    readers: dict[int, Reader]
    cameras: dict[int, Camera]
    expanders: list[Mcp23017]
    store: Store
    pi: PiProgram

    def tap(self, uid: str, door_id: int, seconds: float = 0.5) -> None:
        self.readers[door_id].place(uid, seconds)

    def level(self, pin: Output) -> bool:
        return self.levels.get(pin)

    def press(self) -> None:
        self.levels.set_input(BUTTON, False)
        self.clock.advance(0.1)
        self.levels.set_input(BUTTON, True)
        self.clock.advance(0.1)


def bench(doors: int = 2, wiring: Wiring = Wiring.DIRECT) -> Bench:
    clock = Clock()
    plan = build_pin_plan(doors, wiring)
    levels = PinLevels(plan)
    readers = {d: Reader(clock) for d in plan.doors}
    cameras = {d: Camera() for d in plan.doors}
    expanders = [Mcp23017(EXPANDER_BASE_ADDRESS + i) for i in range(plan.expanders)]
    store = Store(doors)
    pi = PiProgram(clock, plan, levels, readers, cameras, expanders, store)
    pi.start()
    return Bench(clock, levels, readers, cameras, expanders, store, pi)


def test_own_card_unlocks_for_three_seconds() -> None:
    b = bench()
    b.tap("3E640E07", 1)
    b.clock.advance(0.1)
    assert b.level(RELAY1) is False and b.level(GREEN1) is True
    b.clock.advance(2.8)
    assert b.level(RELAY1) is False
    b.clock.advance(0.3)
    assert b.level(RELAY1) is True and b.level(GREEN1) is False
    assert [e.reason for e in b.store.log()] == [Reason.GRANTED]


def test_wrong_door_lights_red_for_two_seconds_and_takes_a_photo() -> None:
    b = bench()
    b.tap("5A641007", 1)
    b.clock.advance(0.1)
    assert b.level(RED1) is True and b.level(RELAY1) is True
    b.clock.advance(1.8)
    assert b.level(RED1) is True
    b.clock.advance(0.3)
    assert b.level(RED1) is False
    entry = b.store.log()[0]
    assert entry.reason is Reason.WRONG_DOOR
    assert entry.frame == Frame("Room 101", entry.time, "5A641007")
    assert b.cameras[1].photos == 1


def test_a_card_held_on_the_reader_counts_once() -> None:
    b = bench()
    b.tap("3E640E07", 1, seconds=5.0)
    b.clock.advance(5.5)
    assert len(b.store.log()) == 1


def test_same_card_within_two_seconds_is_ignored() -> None:
    b = bench()
    b.tap("3E640E07", 1)
    b.clock.advance(1.0)
    b.tap("3E640E07", 1)
    b.clock.advance(3.0)
    assert len(b.store.log()) == 1
    b.tap("3E640E07", 1)
    b.clock.advance(1.0)
    assert len(b.store.log()) == 2


def test_another_unlock_during_the_pulse_extends_it() -> None:
    b = bench()
    b.tap("3E640E07", 1)
    b.clock.advance(2.0)
    b.tap("AD000001", 1)
    b.clock.advance(2.5)
    assert b.level(RELAY1) is False
    b.clock.advance(0.8)
    assert b.level(RELAY1) is True
    assert [e.reason for e in b.store.log()] == [Reason.GRANTED, Reason.ADMIN]


def test_a_new_deny_restarts_the_red_led() -> None:
    b = bench()
    b.tap("DEADBEEF", 1)
    b.clock.advance(1.5)
    b.tap("5A641007", 1)
    b.clock.advance(1.5)
    assert b.level(RED1) is True
    b.clock.advance(0.7)
    assert b.level(RED1) is False


def test_button_toggles_emergency() -> None:
    b = bench()
    b.press()
    assert b.pi.emergency
    assert b.level(RELAY1) is False and b.level(RELAY2) is False
    b.press()
    assert not b.pi.emergency
    assert b.level(RELAY1) is True and b.level(RELAY2) is True
    assert [(e.active, e.actor) for e in b.store.emergencies()] == [
        (True, "button"),
        (False, "button"),
    ]


def test_holding_the_button_counts_once() -> None:
    b = bench()
    b.levels.set_input(BUTTON, False)
    b.clock.advance(2.0)
    assert b.pi.emergency


def test_emergency_releases_locks_after_15_seconds_but_stays_active() -> None:
    b = bench()
    b.pi.set_emergency(True, "app")
    b.clock.advance(14.9)
    assert b.level(RELAY1) is False
    b.clock.advance(0.2)
    assert b.level(RELAY1) is True
    assert b.pi.emergency
    b.tap("DEADBEEF", 2)
    b.clock.advance(0.1)
    assert b.store.log()[-1].reason is Reason.EMERGENCY
    assert b.level(RELAY2) is False


def test_emergency_off_releases_at_once() -> None:
    b = bench()
    b.pi.set_emergency(True, "app")
    b.clock.advance(1.0)
    b.pi.set_emergency(False, "app")
    assert b.level(RELAY1) is True and b.level(RELAY2) is True
    assert b.pi.released_at == {1: 1.0, 2: 1.0}


def test_setting_the_same_emergency_state_raises() -> None:
    with pytest.raises(ValueError):
        bench().pi.set_emergency(False, "app")


def test_interference_without_the_fix_leaves_readers_deaf() -> None:
    b = bench()
    b.pi.interference = True
    b.pi.reinit_fix = False
    b.tap("3E640E07", 1)
    b.clock.advance(0.1)
    assert b.readers[2].deaf
    b.tap("5A641007", 2)
    b.clock.advance(1.0)
    assert len(b.store.log()) == 1


def test_reinit_fix_brings_readers_back_after_0_3_seconds() -> None:
    b = bench()
    b.pi.interference = True
    b.tap("3E640E07", 1)
    b.clock.advance(0.1)
    assert b.readers[2].deaf
    b.clock.advance(0.3)
    assert not b.readers[2].deaf
    b.tap("5A641007", 2)
    b.clock.advance(0.2)
    assert len(b.store.log()) == 2


def test_expander_door_is_driven_through_the_mcp23017() -> None:
    b = bench(3, Wiring.EXPANDER)
    b.tap("A1000103", 3)
    b.clock.advance(0.1)
    assert b.level(ExpanderPin(0, 1)) is False  # relay, active low
    assert b.level(ExpanderPin(0, 2)) is True  # green
    assert b.expanders[0].writes == 2
    assert b.expanders[0].last_write == pytest.approx(0.05)
