"""Scene items of the rig and how they change with RigState (spec §4)."""

from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QPainterPath, QPen
from PySide6.QtWidgets import (
    QAbstractGraphicsShapeItem,
    QGraphicsEllipseItem,
    QGraphicsItem,
    QGraphicsPathItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsSceneMouseEvent,
    QGraphicsSimpleTextItem,
)

from keycardsim.model.devices import DiodeMode
from keycardsim.model.pins import (
    EXPANDER_BASE_ADDRESS,
    HEADER,
    POWER_PINS,
    ExpanderPin,
    Gpio,
    Output,
    relay_boards,
    roles,
)
from keycardsim.model.rig import DoorState, RigState
from keycardsim.ui.wiring import SUPPLY_Y, UNIT_H, UNIT_W, Router, Signal, unit_origin

DOOR_KEY = 0  # QGraphicsItem.data() key on a door unit's frame: its door id (the drop target)
GRID_COLUMNS = 4
ARC_SECONDS = 0.4
PHOTO_FLASH_SECONDS = 0.5

INK, MUTED, LIGHT = "#1f2933", "#5f6b7a", "#e8ecf2"  # LIGHT: text on coloured parts
CARD, CARD_EDGE, SHORT_FILL, DROP_EDGE = "#f3f4f6", "#c7ccd4", "#fde2e2", "#2563eb"
BOARD, OUTLINE = "#1f6f43", "#0e1116"
PIN_ON, PIN_OFF = "#ffd84d", "#3a3f4b"
GREEN_ON, GREEN_OFF = "#3ddc84", "#bfe3cb"
RED_ON, RED_OFF = "#dc2626", "#f3c4c4"
CAMERA_ON, CAMERA_OFF = "#fbbf24", "#6b7280"
WIRE_ON, WIRE_OFF = "#d97706", "#9aa5b1"
SPI_COLOR, I2C_ON, I2C_OFF = "#2563eb", "#7c3aed", "#c4b5fd"
POWER_ON, POWER_OFF, SHORT = "#ea580c", "#f6c9a8", "#dc2626"
V5_ON, V5_OFF = "#dc2626", "#f3b4b4"
AMPS_TEXT = "#b45309"
RAIL_COLORS = {"3V3": "#ff9f43", "5V": "#ff4545", "GND": "#111111"}
BUTTON_UP, BUTTON_DOWN = "#b3261e", "#ff6b5e"
LOCK_OPEN, LOCK_SHUT = "#1f7a45", "#3a3f4b"
DIODE_NOTES = {
    DiodeMode.CORRECT: "",
    DiodeMode.MISSING: "no diode",
    DiodeMode.BACKWARDS: "reversed",
}



def _pen(color: str, width: float = 2.0) -> QPen:
    pen = QPen(QColor(color), width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    return pen


def _contact_path(closed: bool) -> QPainterPath:
    path = QPainterPath(QPointF(120, 92))
    path.lineTo(QPointF(150, 92) if closed else QPointF(146, 76))
    return path


def _diode_path(mode: DiodeMode) -> QPainterPath:
    """Triangle and stripe left of the lock; the stripe points to +12 V when correct."""
    path = QPainterPath()
    if mode is DiodeMode.MISSING:
        return path
    tip, base = (128.0, 150.0) if mode is DiodeMode.CORRECT else (150.0, 128.0)
    path.moveTo(84, base)
    path.lineTo(96, base)
    path.lineTo(90, tip)
    path.closeSubpath()
    path.moveTo(84, tip)
    path.lineTo(96, tip)
    return path


def _loop_path() -> QPainterPath:
    """12 V loop inside a door unit: relay contact to lock and back."""
    path = QPainterPath(QPointF(208, 80))
    path.lineTo(214, 80)
    path.lineTo(214, 145)
    path.lineTo(208, 145)
    path.moveTo(108, 145)
    path.lineTo(100, 145)
    path.lineTo(100, 92)
    path.lineTo(120, 92)
    return path


def reader_status(door: DoorState, reinit_fix: bool) -> str:
    if door.reader_deaf:
        hint = "" if reinit_fix else " (Reset to recover)"
        return f"disturbed: not reading{hint}"
    if door.reinit_recent:
        return "re-initialised"
    if door.reader_card is not None:
        return f"card {door.reader_card}"
    return "ready"


def _active(levels: dict[Output, bool], signal: Signal) -> bool:
    pin, active_low = signal
    return not levels[pin] if active_low else levels[pin]


class Lamp(QGraphicsEllipseItem):
    """A round light, LED or header pin: bright when lit."""

    def __init__(self, rect: QRectF, on: str, off: str, parent: QGraphicsItem | None) -> None:
        super().__init__(rect, parent)
        self._on, self._off = QBrush(QColor(on)), QBrush(QColor(off))
        self.lit = False
        self.setBrush(self._off)
        self.setPen(_pen(OUTLINE, 1))

    def set_lit(self, lit: bool) -> None:
        if lit != self.lit:
            self.lit = lit
            self.setBrush(self._on if lit else self._off)


class ButtonItem(QGraphicsEllipseItem):
    def __init__(self, rect: QRectF, on_click: Callable[[], None]) -> None:
        super().__init__(rect)
        self._on_click = on_click
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Emergency button on GPIO22 (pin 15): click to press")

    def mousePressEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        self._on_click()
        event.accept()


@dataclass
class Wire:
    item: QGraphicsPathItem
    signals: list[Signal]


@dataclass
class DoorUnit:
    title: QGraphicsSimpleTextItem
    reader: QGraphicsRectItem
    status: QGraphicsSimpleTextItem
    green: Lamp
    red: Lamp
    camera: Lamp
    contact: QGraphicsPathItem
    lock: QGraphicsRectItem
    lock_text: QGraphicsSimpleTextItem
    diode: QGraphicsPathItem
    diode_text: QGraphicsSimpleTextItem
    loop: QGraphicsPathItem
    arc: QGraphicsSimpleTextItem
    frame: QGraphicsRectItem
    highlighted: bool = False

    def set_highlighted(self, on: bool) -> None:
        """Outline the unit while a card is dragged over it."""
        if on != self.highlighted:
            self.highlighted = on
            self.frame.setPen(_pen(DROP_EDGE, 3) if on else _pen(CARD_EDGE, 1))


ROUTE_STYLE = {
    "spi": (SPI_COLOR, 3.0),
    "i2c": (I2C_OFF, 1.5),
    "v12": (POWER_OFF, 3.0),
    "v5": (V5_OFF, 3.0),
    "signal": (WIRE_OFF, 1.5),
}
ROUTE_TIPS = {
    "spi": "SPI bus: SCK GPIO11, MOSI GPIO10, MISO GPIO9 to every reader",
    "i2c": "I2C bus: SDA GPIO2, SCL GPIO3 to the MCP23017 chips",
    "v12": "12 V from the adapter to every relay COM",
    "v5": "5 V from the header to every relay board (JD-VCC)",
}


def pin_label(pin: Output) -> str:
    if isinstance(pin, Gpio):
        return f"GPIO{pin.n}"
    return f"MCP 0x{EXPANDER_BASE_ADDRESS + pin.chip:02X}.{pin.n}"


def level_text(state: RigState, pin: Output) -> str:
    level = state.levels.get(pin)
    text = "" if level is None else f" · {'HIGH' if level else 'LOW'}"
    ma = state.electrical.output_ma.get(pin)
    return text if ma is None else f"{text} · {ma:.1f} mA"


def relay_boards_text(doors: int) -> str:
    boards = relay_boards(doors)
    return f"Relay boards: {len(boards)} × {boards[0]}-channel"


def photo_times(state: RigState) -> dict[int, float]:
    """Latest photo of each door within the flash time; the log is oldest first."""
    times: dict[int, float] = {}
    for entry in reversed(state.log):
        if state.time - entry.time >= PHOTO_FLASH_SECONDS:
            break
        if entry.frame is not None:
            times.setdefault(entry.door_id, entry.time)
    return times


class Drawing:
    def __init__(
        self, scene: QGraphicsScene, state: RigState, on_button: Callable[[], None]
    ) -> None:
        self._scene = scene
        self._last: dict[tuple[int, str], object] = {}
        self.pins: dict[int, Lamp] = {}
        self._pin_text: dict[int, str] = {}
        self.expander_pins: dict[ExpanderPin, Lamp] = {}
        self._expander_text: dict[ExpanderPin, str] = {}
        self.units: dict[int, DoorUnit] = {}
        self._origins: dict[int, QPointF] = {}
        self.wire_items: list[tuple[QGraphicsPathItem, int | None]] = []
        self.signal_wires: list[Wire] = []
        self._buses: dict[str, list[QGraphicsPathItem]] = {kind: [] for kind in ROUTE_TIPS}
        self.bus_labels: list[QGraphicsSimpleTextItem] = []
        self._names = roles(state.plan)
        self._door_count = len(state.doors)
        self._build_pi(self._names)
        self.button = self._build_button(on_button)
        self._supply, self.supply_text = self._build_supply()
        chips = self._build_expanders(state.plan.expanders)
        columns = min(GRID_COLUMNS, len(state.doors))
        for index, door in enumerate(state.doors):
            origin = unit_origin(index, columns)
            self._origins[door.id] = origin
            self.units[door.id] = self._build_unit(door, origin)
        router = Router(state.plan, self._origins, self.pin_point, [chip.rect() for chip in chips])
        self._add_routes(router)
        self.hub = self._build_hub() if len(state.doors) > 4 else None

    def pin_point(self, physical: int) -> QPointF:
        return self.pins[physical].sceneBoundingRect().center()

    def highlight(self, door_id: int | None) -> None:
        for unit_id, unit in self.units.items():
            unit.set_highlighted(unit_id == door_id)

    def _changed(self, item: object, key: str, value: object) -> bool:
        """True when value differs from the last one stored for this item and key."""
        slot = (id(item), key)
        if self._last.get(slot) == value:
            return False
        self._last[slot] = value
        return True

    def _tip(self, item: QGraphicsItem, text: str) -> None:
        if self._changed(item, "tip", text):
            item.setToolTip(text)

    def _text(self, item: QGraphicsSimpleTextItem, text: str) -> None:
        if self._changed(item, "text", text):
            item.setText(text)

    def _line(self, item: QAbstractGraphicsShapeItem, color: str, width: float = 2.0) -> None:
        if self._changed(item, "pen", (color, width)):
            item.setPen(_pen(color, width))

    def _fill(self, item: QAbstractGraphicsShapeItem, color: str) -> None:
        if self._changed(item, "brush", color):
            item.setBrush(QColor(color))

    def show(self, state: RigState) -> None:
        self._show_pins(state)
        self._show_wires(state)
        for door in state.doors:
            self._show_door(self.units[door.id], door, state)
        flashes = photo_times(state)
        for door in state.doors:
            self.units[door.id].camera.set_lit(door.id in flashes)

    def _show_pins(self, state: RigState) -> None:
        for physical, gpio in HEADER.items():
            pin = Gpio(gpio)
            self.pins[physical].set_lit(bool(state.levels.get(pin)))
            self._tip(self.pins[physical], self._pin_text[physical] + level_text(state, pin))
        for out, lamp in self.expander_pins.items():
            lamp.set_lit(bool(state.levels.get(out)))
            self._tip(lamp, self._expander_text[out] + level_text(state, out))

    def _show_wires(self, state: RigState) -> None:
        for wire in self.signal_wires:
            on = any(_active(state.levels, signal) for signal in wire.signals)
            self._line(wire.item, WIRE_ON if on else WIRE_OFF, 1.5)
            lines = [
                f"{self._names.get(pin, str(pin))} · {pin_label(pin)}{level_text(state, pin)}"
                for pin, _ in wire.signals
            ]
            self._tip(wire.item, "\n".join(lines))
        for item in self._buses["i2c"]:
            self._line(item, I2C_ON if state.i2c_active else I2C_OFF, 1.5)
        self._fill(self.button, BUTTON_DOWN if state.button_pressed else BUTTON_UP)
        powered = any(door.lock_open for door in state.doors)
        color = SHORT if state.shorted else POWER_ON if powered else POWER_OFF
        for item in self._buses["v12"]:
            self._line(item, color, 3)
        energized = any(door.relay_closed for door in state.doors)
        for item in self._buses["v5"]:
            self._line(item, V5_ON if energized else V5_OFF, 3)
        self._fill(self._supply, SHORT_FILL if state.shorted else CARD)
        amps = state.electrical.now.amps_12v
        self._text(self.supply_text, "SHORT CIRCUIT" if state.shorted else f"{amps:.1f} A of 1.5 A")

    def _show_door(self, unit: DoorUnit, door: DoorState, state: RigState) -> None:
        self._text(unit.title, door.name)
        unit.green.set_lit(door.green)
        unit.red.set_lit(door.red)
        self._text(unit.status, reader_status(door, state.reinit_fix))
        if self._changed(unit.contact, "path", door.relay_closed):
            unit.contact.setPath(_contact_path(door.relay_closed))
        self._fill(unit.lock, LOCK_OPEN if door.lock_open else LOCK_SHUT)
        self._text(unit.lock_text, "OPEN" if door.lock_open else "LOCKED")
        if self._changed(unit.diode, "path", state.diode):
            unit.diode.setPath(_diode_path(state.diode))
        self._text(unit.diode_text, DIODE_NOTES[state.diode])
        if state.shorted and door.relay_closed:
            self._line(unit.loop, SHORT, 3)
        elif door.lock_open:
            pen = QPen(QColor(POWER_ON), 3, Qt.PenStyle.DashLine)
            pen.setDashOffset(-state.time * 20)  # moving dashes: current flowing
            unit.loop.setPen(pen)
            self._last.pop((id(unit.loop), "pen"), None)
        elif self._changed(unit.loop, "pen", "none"):
            unit.loop.setPen(QPen(Qt.PenStyle.NoPen))
        released = door.released_at
        arc = (
            state.diode is DiodeMode.MISSING
            and released is not None
            and state.time - released < ARC_SECONDS
        )
        if self._changed(unit.arc, "visible", arc):
            unit.arc.setVisible(arc)

    def _label(
        self,
        text: str,
        x: float,
        y: float,
        parent: QGraphicsItem | None = None,
        size: float = 9.0,
        color: str = INK,
    ) -> QGraphicsSimpleTextItem:
        item = QGraphicsSimpleTextItem(text, parent)
        font = item.font()
        font.setPointSizeF(size)
        item.setFont(font)
        item.setBrush(QColor(color))
        item.setPos(x, y)
        if parent is None:
            self._scene.addItem(item)
        return item

    def _add_routes(self, router: Router) -> None:
        for route in router.routes:
            color, width = ROUTE_STYLE[route.kind]
            item = self._scene.addPath(route.path, _pen(color, width))
            self.wire_items.append((item, route.door))
            if route.kind == "signal":
                self.signal_wires.append(Wire(item, route.signals))
            else:
                item.setToolTip(ROUTE_TIPS[route.kind])
                self._buses[route.kind].append(item)
        for text, at in router.labels:
            self.bus_labels.append(self._label(text, at.x(), at.y(), None, 8, MUTED))

    def _build_pi(self, names: dict[Output, str]) -> None:
        board = self._scene.addRect(QRectF(0, 0, 230, 440), _pen(OUTLINE, 1), QColor(BOARD))
        self._label("Raspberry Pi 4", 12, 10, board, 11, LIGHT)
        self._label("40-pin header", 12, 30, board, 8, "#bfe6cf")
        for physical in range(1, 41):
            x = 150 + ((physical - 1) % 2) * 22
            y = 26 + ((physical - 1) // 2) * 20
            rect = QRectF(x, y, 14, 14)
            if physical in POWER_PINS:
                rail = POWER_PINS[physical]
                lamp = Lamp(rect, RAIL_COLORS[rail], RAIL_COLORS[rail], board)
                lamp.set_lit(True)
                lamp.setToolTip(f"Pin {physical} · {rail}")
            else:
                gpio = HEADER[physical]
                lamp = Lamp(rect, PIN_ON, PIN_OFF, board)
                role = names.get(Gpio(gpio), "free")
                self._pin_text[physical] = f"Pin {physical} · GPIO{gpio} · {role}"
            self.pins[physical] = lamp

    def _build_button(self, on_button: Callable[[], None]) -> ButtonItem:
        button = ButtonItem(QRectF(60, 470, 60, 60), on_button)
        button.setBrush(QColor(BUTTON_UP))
        button.setPen(_pen(INK, 2))
        self._scene.addItem(button)
        self._label("EMERGENCY", 52, 536, None, 9)
        return button

    def _build_supply(self) -> tuple[QGraphicsRectItem, QGraphicsSimpleTextItem]:
        supply = self._scene.addRect(
            QRectF(0, SUPPLY_Y, 230, 80), _pen(OUTLINE, 1), QColor(CARD)
        )
        supply.setToolTip("12 V adapter, 1.5 A: + to every relay COM, - to every lock")
        self._label("12 V adapter (1.5 A)", 12, SUPPLY_Y + 10, supply, 10)
        text = self._label("0.0 A of 1.5 A", 12, SUPPLY_Y + 40, supply, 10, AMPS_TEXT)
        self.relay_label = self._label(
            relay_boards_text(self._door_count), 0, SUPPLY_Y + 88, None, 9, MUTED
        )
        self.relay_label.setToolTip("JD-VCC from 5 V; inputs active low")
        return supply, text

    def _build_expanders(self, count: int) -> list[QGraphicsRectItem]:
        chips = []
        for index in range(count):
            y = 20 + index * 84
            address = EXPANDER_BASE_ADDRESS + index
            chip = self._scene.addRect(
                QRectF(250, y, 100, 66), _pen(OUTLINE, 1), QColor("#3b2f5c")
            )
            chip.setZValue(1)  # wires from the header pass behind it
            chip.setToolTip(f"MCP23017 at 0x{address:02X}: 16 outputs, 4 doors")
            self._label(f"MCP23017 0x{address:02X}", 258, y + 4, chip, 8, LIGHT)
            for n in range(16):
                lamp = Lamp(QRectF(256 + (n % 8) * 11, y + 24 + (n // 8) * 16, 9, 9),
                            PIN_ON, PIN_OFF, chip)  # fmt: skip
                out = ExpanderPin(index, n)
                bank = f"{'GPA' if n < 8 else 'GPB'}{n % 8}"
                role = self._names.get(out, "free")
                self._expander_text[out] = f"MCP23017 0x{address:02X} {bank} · {role}"
                self.expander_pins[out] = lamp
            chips.append(chip)
        return chips

    def _build_hub(self) -> QGraphicsRectItem:
        hub = self._scene.addRect(QRectF(250, 470, 100, 44), _pen(OUTLINE, 1), QColor("#2b2f3a"))
        hub.setToolTip("Powered USB hub: the Pi 4 has 4 USB ports, one camera per door")
        self._label("USB hub\n(powered)", 262, 476, hub, 8, LIGHT)
        return hub

    def _build_unit(self, door: DoorState, origin: QPointF) -> DoorUnit:
        frame = QGraphicsRectItem(0, 0, UNIT_W, UNIT_H)
        frame.setPos(origin)
        frame.setPen(_pen(CARD_EDGE, 1))
        frame.setBrush(QColor(CARD))
        frame.setData(DOOR_KEY, door.id)
        frame.setToolTip(f"Door {door.id}: drag a card from the tray onto this door to tap it")
        self._scene.addItem(frame)
        title = self._label(door.name, 8, 6, frame, 10)
        reader = QGraphicsRectItem(8, 30, 88, 56, frame)
        reader.setBrush(QColor("#1e4fa3"))
        reader.setPen(_pen(OUTLINE, 1))
        reader.setToolTip(f"RC522 reader of door {door.id}: drop a card on this door")
        self._label("RC522", 30, 50, reader, 9, LIGHT)
        status = self._label("ready", 8, 92, frame, 8, MUTED)
        green = Lamp(QRectF(108, 34, 16, 16), GREEN_ON, GREEN_OFF, frame)
        green.setToolTip("green LED, 220 ohm resistor")
        red = Lamp(QRectF(132, 34, 16, 16), RED_ON, RED_OFF, frame)
        red.setToolTip("red LED, 220 ohm resistor")
        camera = Lamp(QRectF(176, 30, 24, 24), CAMERA_ON, CAMERA_OFF, frame)
        camera.setToolTip(f"USB camera of door {door.id}: flashes when it takes a photo")
        self._label("CAM", 153, 37, frame, 7, MUTED)
        relay = QGraphicsRectItem(108, 60, 100, 40, frame)
        relay.setBrush(QColor("#2a3a5c"))
        relay.setPen(_pen(OUTLINE, 1))
        relay.setToolTip("relay channel: COM, NO; input active low")
        self._label("relay", 160, 64, relay, 8, LIGHT)
        contact = QGraphicsPathItem(_contact_path(False), frame)
        contact.setPen(_pen(LIGHT, 2))  # drawn on the dark relay box
        lock = QGraphicsRectItem(108, 120, 100, 50, frame)
        lock.setPen(_pen(OUTLINE, 1))
        lock.setToolTip("12 V lock, 0.8 A, power to open")
        lock_text = self._label("LOCKED", 128, 136, lock, 10, LIGHT)
        diode = QGraphicsPathItem(_diode_path(DiodeMode.CORRECT), frame)
        diode.setPen(_pen(INK, 1.5))
        diode.setBrush(QColor(INK))
        diode.setToolTip("1N4007 flyback diode across the lock")
        diode_text = self._label("", 60, 172, frame, 8, RED_ON)
        loop = QGraphicsPathItem(_loop_path(), frame)
        loop.setPen(QPen(Qt.PenStyle.NoPen))
        arc = self._label("arc!", 152, 102, frame, 9, SHORT)
        arc.setVisible(False)
        return DoorUnit(
            title, reader, status, green, red, camera, contact, lock, lock_text, diode,
            diode_text, loop, arc, frame,
        )  # fmt: skip
