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
from keycardsim.model.pins import PinLevels, Wiring, build_pin_plan
from keycardsim.model.records import Frame


def test_reader_reads_a_card_while_it_is_on_the_reader() -> None:
    clock = Clock()
    reader = Reader(clock)
    assert reader.read_uid() is None
    reader.place("3E640E07", 0.5)
    clock.advance(0.4)
    assert reader.read_uid() == "3E640E07"
    clock.advance(0.2)
    assert reader.read_uid() is None


def test_disturbed_reader_is_deaf_until_reinit() -> None:
    clock = Clock()
    reader = Reader(clock)
    reader.place("3E640E07", 5.0)
    clock.advance(1.0)
    reader.disturb()
    assert reader.read_uid() is None
    assert reader.card() == "3E640E07"
    assert reader.disturbed_at == 1.0
    clock.advance(0.3)
    reader.reinit()
    assert reader.read_uid() == "3E640E07"
    assert reader.reinit_at == 1.3


def test_button_pulls_gpio22_low_while_pressed() -> None:
    button = Button(PinLevels(build_pin_plan(1, Wiring.DIRECT)))
    assert not button.pressed
    button.press()
    assert button.pressed
    button.release()
    assert not button.pressed


def test_camera_returns_a_frame_and_counts_photos() -> None:
    camera = Camera()
    assert camera.capture("Room 101", 2.5, "DEADBEEF") == Frame("Room 101", 2.5, "DEADBEEF")
    assert camera.photos == 1


def test_expander_counts_writes() -> None:
    chip = Mcp23017(0x20)
    chip.record_write(1.5)
    chip.record_write(2.0)
    assert (chip.writes, chip.last_write) == (2, 2.0)


def test_relay_is_energized_while_its_input_is_low() -> None:
    plan = build_pin_plan(1, Wiring.DIRECT)
    levels = PinLevels(plan)
    assert not relay_energized(levels.snapshot(), plan.doors[1])
    levels.set_output(plan.doors[1].relay, False)
    assert relay_energized(levels.snapshot(), plan.doors[1])


def test_only_a_backwards_diode_with_a_closed_relay_shorts_the_supply() -> None:
    assert supply_shorted(DiodeMode.BACKWARDS, True)
    assert not supply_shorted(DiodeMode.BACKWARDS, False)
    assert not supply_shorted(DiodeMode.MISSING, True)
    assert not supply_shorted(DiodeMode.CORRECT, True)
