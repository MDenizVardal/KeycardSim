"""Currents, power budgets and limit checks worked out from pin levels (spec §3.8)."""

import math
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum

from keycardsim.model import parts
from keycardsim.model.devices import DiodeMode, relay_energized, supply_shorted
from keycardsim.model.pins import ExpanderPin, Gpio, Output, PinPlan


class Status(StrEnum):
    OK = "ok"
    FLAGGED = "flagged"
    NOTE = "note"


@dataclass(frozen=True)
class Check:
    name: str
    status: Status
    now: str
    worst: str
    reason: str
    suggestion: str


@dataclass(frozen=True)
class Rails:
    amps_12v: float
    amps_5v: float
    ma_3v3: float
    gpio_total_ma: float
    gpio_max_pin_ma: float
    expander_max_pin_ma: float
    expander_max_chip_ma: float


@dataclass(frozen=True)
class ElectricalReport:
    now: Rails
    worst: Rails
    shorted: bool
    lock_amps: dict[int, float]
    output_ma: dict[Output, float]
    checks: list[Check]


@dataclass(frozen=True)
class Release:
    mode: DiodeMode
    stop_seconds: float | None
    contact_volts: float | None
    summary: str


def led_ma(color: str) -> float:
    return (parts.RAIL_3V3_VOLTS - parts.LED_DROP_VOLTS[color]) / parts.LED_OHMS * 1000


def output_currents(plan: PinPlan, levels: Mapping[Output, bool]) -> dict[Output, float]:
    """Current through each driven output: relay inputs sink, LEDs source."""
    currents: dict[Output, float] = {}
    for pins in plan.doors.values():
        if relay_energized(levels, pins):
            currents[pins.relay] = parts.RELAY_INPUT_MA
        if levels[pins.green]:
            currents[pins.green] = led_ma("green")
        if levels[pins.red]:
            currents[pins.red] = led_ma("red")
    return currents


def rails(plan: PinPlan, levels: Mapping[Output, bool], diode: DiodeMode) -> Rails:
    closed = sum(1 for pins in plan.doors.values() if relay_energized(levels, pins))
    shorted = supply_shorted(diode, closed > 0)
    currents = output_currents(plan, levels)
    relays = {pins.relay for pins in plan.doors.values()}
    gpio = [ma for pin, ma in currents.items() if isinstance(pin, Gpio)]
    expander_pins = [ma for pin, ma in currents.items() if isinstance(pin, ExpanderPin)]
    chips: dict[int, float] = {}
    expander_leds = 0.0
    for pin, ma in currents.items():
        if isinstance(pin, ExpanderPin):
            chips[pin.chip] = chips.get(pin.chip, 0.0) + ma
            if pin not in relays:
                expander_leds += ma
    doors = len(plan.doors)
    return Rails(
        amps_12v=0.0 if shorted else parts.LOCK_AMPS * closed,
        amps_5v=parts.PI_OWN_AMPS
        + parts.RELAY_COIL_MA / 1000 * closed
        + parts.CAMERA_AMPS * min(doors, parts.USB_PORTS),
        ma_3v3=parts.READER_MA * doors
        + parts.RELAY_INPUT_MA * closed
        + parts.MCP_SUPPLY_MA * plan.expanders
        + expander_leds,
        gpio_total_ma=sum(gpio),
        gpio_max_pin_ma=max(gpio, default=0.0),
        expander_max_pin_ma=max(expander_pins, default=0.0),
        expander_max_chip_ma=max(chips.values(), default=0.0),
    )


def worst_levels(plan: PinPlan, levels: Mapping[Output, bool]) -> dict[Output, bool]:
    """Emergency with every lock on: every relay in, every green LED lit."""
    worst = dict(levels)
    for pins in plan.doors.values():
        worst[pins.relay] = False
        worst[pins.green] = True
        worst[pins.red] = False
    return worst


def compute(plan: PinPlan, levels: Mapping[Output, bool], diode: DiodeMode) -> ElectricalReport:
    closed = {d: relay_energized(levels, pins) for d, pins in plan.doors.items()}
    shorted = supply_shorted(diode, any(closed.values()))
    now = rails(plan, levels, diode)
    worst = rails(plan, worst_levels(plan, levels), DiodeMode.CORRECT)
    lock_amps = {d: parts.LOCK_AMPS if on and not shorted else 0.0 for d, on in closed.items()}
    found = [
        _gpio_pins(plan),
        _gpio_current(now, worst),
        _supply_12v(now, worst, shorted),
        _supply_5v(now, worst),
        _rail_3v3(now, worst),
    ]
    if plan.expanders:
        found.append(_expander_current(now, worst))
    found += [_diodes(diode), _cameras(len(plan.doors)), _polling(len(plan.doors)), _wiring_note()]
    return ElectricalReport(now, worst, shorted, lock_amps, output_currents(plan, levels), found)


def supply_size(amps: float) -> float:
    for size in parts.STANDARD_12V_AMPS:
        if size >= amps:
            return size
    raise ValueError(f"no standard 12 V supply for {amps:.1f} A")


def _status(bad: bool) -> Status:
    return Status.FLAGGED if bad else Status.OK


def _gpio_pins(plan: PinPlan) -> Check:
    text = f"{len(plan.used_gpios())} used, {len(plan.free_gpios())} free"
    special = plan.special_pins_used()
    if special:
        pins = ", ".join(map(str, special))
        reason = f"Doors use the UART/I2C pins (GPIO {pins}): serial console off, I2C pull-ups"
        return Check("GPIO pins", Status.FLAGGED, text, text, reason, "Use the I/O expander wiring")
    return Check("GPIO pins", Status.OK, text, text, "Enough plain GPIO pins", "")


def _gpio_current(now: Rails, worst: Rails) -> Check:
    bad = (
        worst.gpio_max_pin_ma > parts.GPIO_PIN_LIMIT_MA
        or worst.gpio_total_ma > parts.GPIO_TOTAL_LIMIT_MA
    )
    pin_limit, total_limit = parts.GPIO_PIN_LIMIT_MA, parts.GPIO_TOTAL_LIMIT_MA
    reason = f"Limits {pin_limit:.0f} mA a pin, {total_limit:.0f} mA in total"
    return Check(
        "GPIO current",
        _status(bad),
        f"{now.gpio_total_ma:.1f} mA",
        f"{worst.gpio_total_ma:.1f} mA",
        reason,
        "Move the loads to I/O expanders" if bad else "",
    )


def _supply_12v(now: Rails, worst: Rails, shorted: bool) -> Check:
    worst_text = f"{worst.amps_12v:.1f} A"
    if shorted:
        return Check(
            "12 V supply",
            Status.FLAGGED,
            "short circuit",
            worst_text,
            "The backwards diode shorts the adapter when a relay closes",
            "Turn each diode round: stripe to +12 V",
        )
    bad = worst.amps_12v > parts.ADAPTER_12V_AMPS
    return Check(
        "12 V supply",
        _status(bad),
        f"{now.amps_12v:.1f} A",
        worst_text,
        f"Adapter limit {parts.ADAPTER_12V_AMPS:.1f} A; worst case is every lock on",
        f"Use a 12 V supply of at least {supply_size(worst.amps_12v):g} A" if bad else "",
    )


def _supply_5v(now: Rails, worst: Rails) -> Check:
    bad = worst.amps_5v > parts.PI_SUPPLY_AMPS
    return Check(
        "5 V supply",
        _status(bad),
        f"{now.amps_5v:.2f} A",
        f"{worst.amps_5v:.2f} A",
        f"Pi supply {parts.PI_SUPPLY_AMPS:.1f} A: Pi, relay coils, cameras on the Pi's USB",
        "Power the relay boards' JD-VCC from a separate 5 V supply" if bad else "",
    )


def _rail_3v3(now: Rails, worst: Rails) -> Check:
    bad = worst.ma_3v3 > parts.RAIL_3V3_LIMIT_MA
    return Check(
        "3.3 V rail",
        _status(bad),
        f"{now.ma_3v3:.1f} mA",
        f"{worst.ma_3v3:.1f} mA",
        f"Assumed limit {parts.RAIL_3V3_LIMIT_MA:.0f} mA (eLinux figure, disputed)",
        "Power the readers from a separate 3.3 V regulator" if bad else "",
    )


def _expander_current(now: Rails, worst: Rails) -> Check:
    bad = (
        worst.expander_max_pin_ma > parts.MCP_PIN_LIMIT_MA
        or worst.expander_max_chip_ma > parts.MCP_CHIP_LIMIT_MA
    )
    return Check(
        "Expander current",
        _status(bad),
        f"{now.expander_max_chip_ma:.1f} mA a chip",
        f"{worst.expander_max_chip_ma:.1f} mA a chip",
        f"Limits {parts.MCP_PIN_LIMIT_MA:.0f} mA a pin, {parts.MCP_CHIP_LIMIT_MA:.0f} mA a chip",
        "Spread the doors over more expanders" if bad else "",
    )


def _diodes(mode: DiodeMode) -> Check:
    if mode is DiodeMode.CORRECT:
        reason = f"1N4007 rated {parts.DIODE_RATING_AMPS:.0f} A, lock {parts.LOCK_AMPS:.1f} A"
        return Check("Flyback diodes", Status.OK, "correct", "correct", reason, "")
    if mode is DiodeMode.MISSING:
        return Check(
            "Flyback diodes",
            Status.FLAGGED,
            "missing",
            "missing",
            "The relay contact arcs at every release",
            "Fit a 1N4007 across each lock, stripe to +12 V",
        )
    return Check(
        "Flyback diodes",
        Status.FLAGGED,
        "backwards",
        "backwards",
        "Shorts the 12 V adapter when a relay closes",
        "Turn each diode round: stripe to +12 V",
    )


def _cameras(doors: int) -> Check:
    bad = doors > parts.USB_PORTS
    return Check(
        "USB cameras",
        _status(bad),
        f"{doors} cameras",
        f"{doors} cameras",
        f"The Pi 4 has {parts.USB_PORTS} USB ports; photos are taken one camera at a time",
        "Add a powered USB hub" if bad else "",
    )


def _polling(doors: int) -> Check:
    ms = doors * parts.POLL_MS_PER_READER
    text = f"{ms:.0f} ms a round"
    bad = ms > parts.POLL_ROUND_LIMIT_MS
    return Check(
        "Card polling",
        _status(bad),
        text,
        text,
        f"{parts.POLL_MS_PER_READER:.0f} ms a reader (assumed); a 0.5 s tap must be seen",
        "Split the doors over more systems" if bad else "",
    )


def _wiring_note() -> Check:
    return Check(
        "Reader wiring",
        Status.NOTE,
        "",
        "",
        "RC522 readers on SPI work only within about 1 m of the Pi",
        "A real hotel needs a controller at each door",
    )


def release_stop_seconds() -> float:
    """Time for the lock current to die out through a correctly fitted diode."""
    r, inductance = parts.LOCK_OHMS, parts.LOCK_HENRY
    return (inductance / r) * math.log(1 + parts.LOCK_AMPS * r / parts.DIODE_DROP_VOLTS)


def release_current(t: float) -> float:
    """Lock current t seconds after the relay opens, with the diode fitted correctly."""
    if t >= release_stop_seconds():
        return 0.0
    r, vf = parts.LOCK_OHMS, parts.DIODE_DROP_VOLTS
    return (parts.LOCK_AMPS + vf / r) * math.exp(-t * r / parts.LOCK_HENRY) - vf / r


def release(mode: DiodeMode) -> Release:
    if mode is DiodeMode.CORRECT:
        stop = release_stop_seconds()
        volts = parts.LOCK_VOLTS + parts.DIODE_DROP_VOLTS
        return Release(
            mode,
            stop,
            volts,
            f"The diode carries the lock current until it dies out in {stop * 1000:.1f} ms. "
            f"The opening contact sees only {volts:.1f} V.",
        )
    if mode is DiodeMode.MISSING:
        return Release(
            mode,
            None,
            None,
            "No path for the lock current: the voltage rises until the contact arcs "
            f"(air breaks down near {parts.ARC_VOLTS:.0f} V). It pits the contact and "
            "puts noise into the Pi wiring.",
        )
    return Release(
        mode,
        None,
        None,
        "The diode conducts as soon as the relay closes: a short across the 12 V adapter. "
        "The lock never gets 12 V, so the door stays shut while the Pi thinks it is open.",
    )
