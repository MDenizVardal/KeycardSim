from datetime import datetime

import pytest

from keycardsim.model.devices import DiodeMode
from keycardsim.model.pins import Wiring
from keycardsim.model.records import Reason, Role
from keycardsim.model.report import ReportFilters
from keycardsim.model.rig import Rig


def test_a_new_rig_is_idle() -> None:
    state = Rig(2, Wiring.DIRECT).state()
    assert [d.name for d in state.doors] == ["Room 101", "Room 102"]
    assert not any(d.lock_open or d.green or d.red for d in state.doors)
    assert len(state.cards) == 4
    assert state.log == []
    assert not state.emergency and not state.shorted
    assert state.electrical.checks


def test_tapping_the_own_card_opens_the_lock() -> None:
    rig = Rig(2, Wiring.DIRECT)
    rig.tap("3e640e07", 1)
    rig.advance(0.1)
    door = rig.state().doors[0]
    assert door.relay_closed and door.lock_open and door.green
    assert door.reader_card == "3E640E07"
    assert rig.state().log[0].reason is Reason.GRANTED


def test_bad_taps_raise() -> None:
    rig = Rig(2, Wiring.DIRECT)
    with pytest.raises(ValueError):
        rig.tap("3E640E07", 3)
    with pytest.raises(ValueError):
        rig.tap("nope", 1)


def test_clicking_the_button_presses_it_for_a_moment_and_toggles_emergency() -> None:
    rig = Rig(2, Wiring.DIRECT)
    rig.click_button()
    rig.advance(0.1)
    assert rig.state().button_pressed and rig.state().emergency
    rig.advance(0.2)
    assert not rig.state().button_pressed


def test_backwards_diode_keeps_the_lock_shut() -> None:
    rig = Rig(2, Wiring.DIRECT)
    rig.set_diode(DiodeMode.BACKWARDS)
    rig.tap("3E640E07", 1)
    rig.advance(0.1)
    state = rig.state()
    assert state.shorted
    assert state.doors[0].relay_closed and not state.doors[0].lock_open


def test_expander_doors_flash_the_i2c_wires() -> None:
    rig = Rig(6, Wiring.EXPANDER)
    rig.tap("A1000106", 6)
    rig.advance(0.1)
    assert rig.state().i2c_active
    assert rig.state().doors[5].lock_open
    rig.advance(0.3)
    assert not rig.state().i2c_active


def test_interference_switches_reach_the_pi() -> None:
    rig = Rig(2, Wiring.DIRECT)
    rig.set_interference(True)
    rig.set_reinit_fix(False)
    rig.tap("3E640E07", 1)
    rig.advance(0.1)
    assert rig.state().doors[1].reader_deaf


def test_reinit_shows_for_half_a_second() -> None:
    rig = Rig(2, Wiring.DIRECT)
    rig.tap("3E640E07", 1)
    rig.advance(0.4)
    assert rig.state().doors[1].reinit_recent
    rig.advance(0.6)
    assert not rig.state().doors[1].reinit_recent


def test_app_actions_change_the_cards_and_doors() -> None:
    rig = Rig(2, Wiring.DIRECT)
    rig.add_card("C0FFEE01", "Spare", Role.GUEST, 2)
    rig.revoke_card("3E640E07")
    rig.assign_card("C0FFEE01", 1)
    rig.rename_card("C0FFEE01", "Spare 101")
    rig.rename_door(1, "Suite")
    state = rig.state()
    assert state.doors[0].name == "Suite"
    cards = {card.uid: card for card in state.cards}
    assert cards["C0FFEE01"].door_id == 1 and cards["C0FFEE01"].label == "Spare 101"
    assert not cards["3E640E07"].active


def test_report_uses_the_session_start() -> None:
    start = datetime(2026, 12, 5, 9, 0, 0)
    rig = Rig(2, Wiring.DIRECT, started_at=start)
    rig.tap("DEADBEEF", 2)
    rig.advance(0.1)
    report = rig.report(ReportFilters(), datetime(2026, 12, 5, 9, 5, 0))
    assert [row.uid for row in report.rows] == ["DEADBEEF"]
    assert report.rows[0].time == "2026-12-05 09:00:00"


def test_emergency_from_the_app_and_from_the_button_toggle_each_other() -> None:
    rig = Rig(2, Wiring.DIRECT)
    rig.set_emergency(True)
    rig.advance(0.1)
    assert rig.state().emergency
    rig.click_button()
    rig.advance(0.3)
    assert not rig.state().emergency
    rig.click_button()
    rig.advance(0.3)
    assert rig.state().emergency
    rig.set_emergency(False)
    rig.advance(0.1)
    assert not rig.state().emergency
