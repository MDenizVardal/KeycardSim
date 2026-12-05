"""Pin plan for 1 to 20 doors (spec §3.3), and the level of every pin."""

from dataclasses import dataclass
from enum import StrEnum

from keycardsim.model.limits import MAX_DOORS


class Wiring(StrEnum):
    DIRECT = "direct"
    EXPANDER = "expander"


WIRING_LABELS = {Wiring.DIRECT: "Direct GPIO", Wiring.EXPANDER: "I/O expander"}


@dataclass(frozen=True)
class Gpio:
    n: int


@dataclass(frozen=True)
class ExpanderPin:
    chip: int
    n: int


Output = Gpio | ExpanderPin


@dataclass(frozen=True)
class DoorPins:
    cs: Output
    rst: Gpio
    relay: Output
    green: Output
    red: Output


# Standard 40-pin header: physical pin -> BCM GPIO (same as reference/netlist.py).
HEADER: dict[int, int] = {
    3: 2, 5: 3, 7: 4, 8: 14, 10: 15, 11: 17, 12: 18, 13: 27, 15: 22, 16: 23, 18: 24, 19: 10,
    21: 9, 22: 25, 23: 11, 24: 8, 26: 7, 27: 0, 28: 1, 29: 5, 31: 6, 32: 12, 33: 13, 35: 19,
    36: 16, 37: 26, 38: 20, 40: 21,
}  # fmt: skip
PHYSICAL: dict[int, int] = {gpio: physical for physical, gpio in HEADER.items()}
POWER_PINS: dict[int, str] = {
    1: "3V3", 17: "3V3", 2: "5V", 4: "5V",
    6: "GND", 9: "GND", 14: "GND", 20: "GND", 25: "GND", 30: "GND", 34: "GND", 39: "GND",
}  # fmt: skip

SPI_GPIOS = {"SCK": 11, "MOSI": 10, "MISO": 9}
BUTTON_GPIO = 22
I2C_GPIOS = (2, 3)  # SDA, SCL
UART_GPIOS = (14, 15)
ID_EEPROM_GPIOS = (0, 1)  # reserved for HAT EEPROMs: never used
MAX_DIRECT_DOORS = 5
DOORS_PER_EXPANDER = 4
EXPANDER_BASE_ADDRESS = 0x20
SHARED_RESET = Gpio(25)  # readers 3 and up share reader 1's reset line

BUILT_DOORS = {
    1: DoorPins(Gpio(8), Gpio(25), Gpio(17), Gpio(5), Gpio(6)),
    2: DoorPins(Gpio(7), Gpio(24), Gpio(27), Gpio(12), Gpio(16)),
}
DIRECT_DOORS = {
    3: DoorPins(Gpio(4), SHARED_RESET, Gpio(23), Gpio(13), Gpio(19)),
    4: DoorPins(Gpio(18), SHARED_RESET, Gpio(26), Gpio(20), Gpio(21)),
    5: DoorPins(Gpio(14), SHARED_RESET, Gpio(15), Gpio(2), Gpio(3)),
}


def expander_door(door_id: int) -> DoorPins:
    """Door 3 and up: CS, relay, green, red on 4 outputs of one MCP23017."""
    chip, slot = divmod(door_id - 3, DOORS_PER_EXPANDER)
    base = slot * 4
    return DoorPins(
        ExpanderPin(chip, base),
        SHARED_RESET,
        ExpanderPin(chip, base + 1),
        ExpanderPin(chip, base + 2),
        ExpanderPin(chip, base + 3),
    )


def effective_wiring(doors: int, chosen: Wiring) -> Wiring:
    return Wiring.EXPANDER if doors > MAX_DIRECT_DOORS else chosen


@dataclass(frozen=True)
class PinPlan:
    doors: dict[int, DoorPins]
    wiring: Wiring
    expanders: int

    def outputs(self) -> list[Output]:
        found: list[Output] = []
        for pins in self.doors.values():
            for pin in (pins.cs, pins.rst, pins.relay, pins.green, pins.red):
                if pin not in found:
                    found.append(pin)
        return found

    def used_gpios(self) -> set[int]:
        used = {pin.n for pin in self.outputs() if isinstance(pin, Gpio)}
        used |= set(SPI_GPIOS.values()) | {BUTTON_GPIO}
        if self.expanders:
            used |= set(I2C_GPIOS)
        return used

    def free_gpios(self) -> list[int]:
        return sorted(set(HEADER.values()) - self.used_gpios() - set(ID_EEPROM_GPIOS))

    def special_pins_used(self) -> list[int]:
        """UART or I2C pins taken by door functions (direct wiring at 5 doors)."""
        door_gpios = {pin.n for pin in self.outputs() if isinstance(pin, Gpio)}
        return sorted(door_gpios & (set(UART_GPIOS) | set(I2C_GPIOS)))


def build_pin_plan(doors: int, wiring: Wiring) -> PinPlan:
    if not 1 <= doors <= MAX_DOORS:
        raise ValueError(f"a system has 1 to {MAX_DOORS} doors, got {doors}")
    if wiring is Wiring.DIRECT and doors > MAX_DIRECT_DOORS:
        raise ValueError(f"direct GPIO wiring stops at {MAX_DIRECT_DOORS} doors, got {doors}")
    plan: dict[int, DoorPins] = {}
    for door_id in range(1, doors + 1):
        if door_id in BUILT_DOORS:
            plan[door_id] = BUILT_DOORS[door_id]
        elif wiring is Wiring.DIRECT:
            plan[door_id] = DIRECT_DOORS[door_id]
        else:
            plan[door_id] = expander_door(door_id)
    expanders = 0 if wiring is Wiring.DIRECT else -(-max(doors - 2, 0) // DOORS_PER_EXPANDER)
    return PinPlan(plan, wiring, expanders)


def relay_boards(doors: int) -> list[int]:
    """Channel count of each relay board: 2 up to 2 doors, 4 up to 4, else 8-channel boards."""
    if doors <= 2:
        return [2]
    if doors <= 4:
        return [4]
    return [8] * -(-doors // 8)


def roles(plan: PinPlan) -> dict[Output, str]:
    """What each used pin does, for tooltips."""
    names: dict[Output, str] = {}
    resets: dict[Gpio, list[int]] = {}
    for door_id, pins in plan.doors.items():
        names[pins.cs] = f"door {door_id} reader CS"
        names[pins.relay] = f"door {door_id} relay IN (active low)"
        names[pins.green] = f"door {door_id} green LED"
        names[pins.red] = f"door {door_id} red LED"
        resets.setdefault(pins.rst, []).append(door_id)
    for rst, door_ids in resets.items():
        plural = "s" if len(door_ids) > 1 else ""
        names[rst] = f"reader RST (door{plural} {', '.join(map(str, door_ids))})"
    for name, gpio in SPI_GPIOS.items():
        names[Gpio(gpio)] = f"SPI {name}"
    names[Gpio(BUTTON_GPIO)] = "emergency button (pull-up)"
    if plan.expanders:
        names[Gpio(I2C_GPIOS[0])] = "I2C SDA"
        names[Gpio(I2C_GPIOS[1])] = "I2C SCL"
    return names


class PinLevels:
    """Level of every output (GPIO and expander) and of the one input, GPIO22."""

    def __init__(self, plan: PinPlan) -> None:
        self._outputs: dict[Output, bool] = {}
        for pins in plan.doors.values():
            self._outputs[pins.cs] = True  # reader not selected
            self._outputs[pins.rst] = True  # reader running
            self._outputs[pins.relay] = True  # active low: relay off (config.txt boot state)
            self._outputs[pins.green] = False
            self._outputs[pins.red] = False
        self._inputs: dict[Output, bool] = {Gpio(BUTTON_GPIO): True}  # pull-up

    def get(self, pin: Output) -> bool:
        if pin in self._inputs:
            return self._inputs[pin]
        if pin not in self._outputs:
            raise ValueError(f"{pin} is not wired")
        return self._outputs[pin]

    def set_output(self, pin: Output, level: bool) -> None:
        if pin not in self._outputs:
            raise ValueError(f"{pin} is not an output")
        self._outputs[pin] = level

    def set_input(self, pin: Output, level: bool) -> None:
        if pin not in self._inputs:
            raise ValueError(f"{pin} is not an input")
        self._inputs[pin] = level

    def snapshot(self) -> dict[Output, bool]:
        return {**self._outputs, **self._inputs}
