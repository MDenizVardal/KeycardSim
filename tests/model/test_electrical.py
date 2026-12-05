import pytest

from keycardsim.model.devices import DiodeMode
from keycardsim.model.electrical import (
    Check,
    ElectricalReport,
    Status,
    compute,
    led_ma,
    release,
    release_current,
    supply_size,
)
from keycardsim.model.pins import Gpio, Output, PinLevels, PinPlan, Wiring, build_pin_plan


def idle(plan: PinPlan) -> dict[Output, bool]:
    return PinLevels(plan).snapshot()


def checks(report: ElectricalReport) -> dict[str, Check]:
    return {check.name: check for check in report.checks}


def test_led_currents() -> None:
    assert led_ma("green") == pytest.approx(5.4545, abs=1e-3)
    assert led_ma("red") == pytest.approx(5.9091, abs=1e-3)


def test_two_idle_doors_like_the_real_rig() -> None:
    plan = build_pin_plan(2, Wiring.DIRECT)
    report = compute(plan, idle(plan), DiodeMode.CORRECT)
    assert report.now.amps_12v == 0.0
    assert report.now.ma_3v3 == pytest.approx(27.0)
    assert report.worst.amps_12v == pytest.approx(1.6)
    assert report.worst.amps_5v == pytest.approx(1.744)
    assert report.worst.ma_3v3 == pytest.approx(31.2)
    found = checks(report)
    assert found["12 V supply"].status is Status.FLAGGED
    assert found["12 V supply"].suggestion == "Use a 12 V supply of at least 2 A"
    assert found["5 V supply"].status is Status.OK
    assert found["3.3 V rail"].status is Status.OK
    assert found["GPIO pins"].status is Status.OK
    assert found["GPIO current"].status is Status.OK
    assert found["USB cameras"].status is Status.OK
    assert found["Flyback diodes"].status is Status.OK
    assert found["Reader wiring"].status is Status.NOTE
    assert "Expander current" not in found


def test_an_open_lock_draws_0_8_amps() -> None:
    plan = build_pin_plan(2, Wiring.DIRECT)
    levels = idle(plan)
    levels[Gpio(17)] = False
    levels[Gpio(5)] = True
    report = compute(plan, levels, DiodeMode.CORRECT)
    assert report.lock_amps == {1: 0.8, 2: 0.0}
    assert report.now.amps_12v == pytest.approx(0.8)
    assert report.output_ma[Gpio(5)] == pytest.approx(led_ma("green"))
    assert report.output_ma[Gpio(17)] == pytest.approx(2.1)


def test_backwards_diode_shorts_the_supply_when_a_relay_closes() -> None:
    plan = build_pin_plan(2, Wiring.DIRECT)
    levels = idle(plan)
    levels[Gpio(17)] = False
    report = compute(plan, levels, DiodeMode.BACKWARDS)
    assert report.shorted
    assert report.lock_amps[1] == 0.0
    assert checks(report)["12 V supply"].now == "short circuit"
    assert checks(report)["Flyback diodes"].status is Status.FLAGGED


def test_backwards_diode_with_every_relay_open_is_not_a_short_yet() -> None:
    plan = build_pin_plan(2, Wiring.DIRECT)
    report = compute(plan, idle(plan), DiodeMode.BACKWARDS)
    assert not report.shorted
    assert checks(report)["Flyback diodes"].status is Status.FLAGGED


def test_missing_diode_is_flagged() -> None:
    plan = build_pin_plan(1, Wiring.DIRECT)
    found = checks(compute(plan, idle(plan), DiodeMode.MISSING))
    assert found["Flyback diodes"].status is Status.FLAGGED
    assert "arcs" in found["Flyback diodes"].reason


def test_the_3v3_flag_appears_at_four_direct_doors() -> None:
    three = build_pin_plan(3, Wiring.DIRECT)
    four = build_pin_plan(4, Wiring.DIRECT)
    assert checks(compute(three, idle(three), DiodeMode.CORRECT))["3.3 V rail"].status is Status.OK
    report = compute(four, idle(four), DiodeMode.CORRECT)
    assert report.worst.ma_3v3 == pytest.approx(62.4)
    assert checks(report)["3.3 V rail"].status is Status.FLAGGED


def test_twenty_doors() -> None:
    plan = build_pin_plan(20, Wiring.EXPANDER)
    report = compute(plan, idle(plan), DiodeMode.CORRECT)
    found = checks(report)
    assert report.worst.amps_5v == pytest.approx(3.44)
    assert found["5 V supply"].status is Status.FLAGGED
    assert found["12 V supply"].suggestion == "Use a 12 V supply of at least 20 A"
    assert found["USB cameras"].status is Status.FLAGGED
    assert found["Card polling"].status is Status.OK
    assert found["Card polling"].now == "100 ms a round"
    assert found["GPIO pins"].status is Status.OK
    assert found["Expander current"].status is Status.OK


def test_five_direct_doors_flag_the_uart_and_i2c_pins() -> None:
    direct = build_pin_plan(5, Wiring.DIRECT)
    expander = build_pin_plan(5, Wiring.EXPANDER)
    flagged = checks(compute(direct, idle(direct), DiodeMode.CORRECT))["GPIO pins"]
    assert flagged.status is Status.FLAGGED
    assert "2, 3, 14, 15" in flagged.reason
    ok = checks(compute(expander, idle(expander), DiodeMode.CORRECT))["GPIO pins"]
    assert ok.status is Status.OK


def test_supply_size() -> None:
    assert supply_size(1.6) == 2.0
    assert supply_size(16.0) == 20.0
    with pytest.raises(ValueError):
        supply_size(40.0)


def test_release_with_the_diode_fitted_correctly() -> None:
    rel = release(DiodeMode.CORRECT)
    assert rel.stop_seconds == pytest.approx(0.008875, abs=1e-5)
    assert rel.contact_volts == pytest.approx(12.9)
    assert release_current(0.0) == pytest.approx(0.8)
    assert 0.0 < release_current(0.004) < 0.8
    assert release_current(rel.stop_seconds) == 0.0


@pytest.mark.parametrize("mode", [DiodeMode.MISSING, DiodeMode.BACKWARDS])
def test_release_without_a_working_diode_has_no_curve(mode: DiodeMode) -> None:
    rel = release(mode)
    assert rel.stop_seconds is None and rel.contact_volts is None
    assert rel.summary
