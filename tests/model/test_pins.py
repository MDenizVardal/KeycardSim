import pytest

from keycardsim.model.pins import (
    BUTTON_GPIO,
    DoorPins,
    ExpanderPin,
    Gpio,
    PinLevels,
    Wiring,
    build_pin_plan,
    effective_wiring,
    relay_boards,
    roles,
)

DOOR_1 = DoorPins(Gpio(8), Gpio(25), Gpio(17), Gpio(5), Gpio(6))
DOOR_2 = DoorPins(Gpio(7), Gpio(24), Gpio(27), Gpio(12), Gpio(16))


def test_doors_one_and_two_are_the_built_rig_in_both_wirings() -> None:
    for wiring in Wiring:
        plan = build_pin_plan(2, wiring)
        assert plan.doors == {1: DOOR_1, 2: DOOR_2}
        assert plan.expanders == 0


def test_direct_extra_doors() -> None:
    plan = build_pin_plan(5, Wiring.DIRECT)
    assert plan.doors[3] == DoorPins(Gpio(4), Gpio(25), Gpio(23), Gpio(13), Gpio(19))
    assert plan.doors[4] == DoorPins(Gpio(18), Gpio(25), Gpio(26), Gpio(20), Gpio(21))
    assert plan.doors[5] == DoorPins(Gpio(14), Gpio(25), Gpio(15), Gpio(2), Gpio(3))


def test_two_doors_leave_twelve_free_gpios() -> None:
    assert build_pin_plan(2, Wiring.DIRECT).free_gpios() == [
        2, 3, 4, 13, 14, 15, 18, 19, 20, 21, 23, 26,
    ]


def test_four_direct_doors_use_every_plain_pin() -> None:
    plan = build_pin_plan(4, Wiring.DIRECT)
    assert plan.free_gpios() == [2, 3, 14, 15]
    assert plan.special_pins_used() == []


def test_five_direct_doors_use_the_uart_and_i2c_pins() -> None:
    plan = build_pin_plan(5, Wiring.DIRECT)
    assert plan.free_gpios() == []
    assert plan.special_pins_used() == [2, 3, 14, 15]


def test_direct_wiring_stops_at_five_doors() -> None:
    with pytest.raises(ValueError):
        build_pin_plan(6, Wiring.DIRECT)


@pytest.mark.parametrize("doors", [0, 21])
def test_door_count_outside_one_to_twenty_raises(doors: int) -> None:
    with pytest.raises(ValueError):
        build_pin_plan(doors, Wiring.EXPANDER)


def test_expander_doors_take_four_outputs_each() -> None:
    plan = build_pin_plan(20, Wiring.EXPANDER)
    assert plan.expanders == 5
    assert plan.doors[3] == DoorPins(
        ExpanderPin(0, 0), Gpio(25), ExpanderPin(0, 1), ExpanderPin(0, 2), ExpanderPin(0, 3)
    )
    assert plan.doors[6].red == ExpanderPin(0, 15)
    assert plan.doors[7].cs == ExpanderPin(1, 0)
    assert plan.doors[20] == DoorPins(
        ExpanderPin(4, 4), Gpio(25), ExpanderPin(4, 5), ExpanderPin(4, 6), ExpanderPin(4, 7)
    )


@pytest.mark.parametrize("doors", range(3, 21))
def test_expander_count_is_one_per_four_extra_doors(doors: int) -> None:
    assert build_pin_plan(doors, Wiring.EXPANDER).expanders == -(-(doors - 2) // 4)


def test_expander_wiring_reserves_the_i2c_pins() -> None:
    plan = build_pin_plan(3, Wiring.EXPANDER)
    assert {2, 3} <= plan.used_gpios()
    assert plan.special_pins_used() == []


@pytest.mark.parametrize(
    ("doors", "wiring"),
    [(d, Wiring.EXPANDER) for d in range(1, 21)] + [(d, Wiring.DIRECT) for d in range(1, 6)],
)
def test_no_pin_is_used_twice(doors: int, wiring: Wiring) -> None:
    plan = build_pin_plan(doors, wiring)
    own = [pin for p in plan.doors.values() for pin in (p.cs, p.relay, p.green, p.red)]
    assert len(own) == len(set(own))
    shared = {Gpio(n) for n in (9, 10, 11, BUTTON_GPIO)} | {p.rst for p in plan.doors.values()}
    if plan.expanders:
        shared |= {Gpio(2), Gpio(3)}
    assert not shared & set(own)


def test_effective_wiring_forces_expanders_above_five_doors() -> None:
    assert effective_wiring(5, Wiring.DIRECT) is Wiring.DIRECT
    assert effective_wiring(6, Wiring.DIRECT) is Wiring.EXPANDER


def test_roles_name_every_door_pin() -> None:
    names = roles(build_pin_plan(4, Wiring.DIRECT))
    assert names[Gpio(17)] == "door 1 relay IN (active low)"
    assert names[Gpio(25)] == "reader RST (doors 1, 3, 4)"
    assert names[Gpio(22)] == "emergency button (pull-up)"


def test_levels_start_in_the_boot_state() -> None:
    levels = PinLevels(build_pin_plan(2, Wiring.DIRECT))
    assert levels.get(Gpio(17)) is True  # relay off: active low
    assert levels.get(Gpio(5)) is False  # LEDs off
    assert levels.get(Gpio(8)) is True  # reader not selected
    assert levels.get(Gpio(BUTTON_GPIO)) is True  # pull-up


def test_outputs_and_inputs_keep_to_their_side() -> None:
    levels = PinLevels(build_pin_plan(2, Wiring.DIRECT))
    levels.set_output(Gpio(17), False)
    assert levels.get(Gpio(17)) is False
    levels.set_input(Gpio(BUTTON_GPIO), False)
    assert levels.get(Gpio(BUTTON_GPIO)) is False
    with pytest.raises(ValueError):
        levels.set_output(Gpio(BUTTON_GPIO), False)
    with pytest.raises(ValueError):
        levels.set_input(Gpio(17), True)
    with pytest.raises(ValueError):
        levels.get(Gpio(4))


@pytest.mark.parametrize(
    ("doors", "boards"),
    [(1, [2]), (2, [2]), (3, [4]), (4, [4]), (5, [8]), (8, [8]), (9, [8, 8]), (20, [8, 8, 8])],
)
def test_relay_boards(doors: int, boards: list[int]) -> None:
    assert relay_boards(doors) == boards
