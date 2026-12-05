"""Scene items of the rig and how they change with RigState (spec §4)."""

from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QPainterPath, QPen
from PySide6.QtWidgets import (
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
    BUTTON_GPIO,
    EXPANDER_BASE_ADDRESS,
    HEADER,
    PHYSICAL,
    POWER_PINS,
    SPI_GPIOS,
    Gpio,
    Output,
    roles,
)
from keycardsim.model.rig import DoorState, RigState

READER_KEY = 0  # QGraphicsItem.data() key that holds a reader's door id
UNIT_W, UNIT_H, UNIT_GAP = 220.0, 190.0, 20.0
GRID_X, GRID_COLUMNS = 440.0, 4
LANE_X, LANE_SPAN = 370.0, 48.0
SPI_X, POWER_X = GRID_X - 10.0, GRID_X - 18.0
SUPPLY_Y = 580.0
ARC_SECONDS = 0.4
PHOTO_FLASH_SECONDS = 0.5

INK, MUTED, PANEL, BOARD, OUTLINE = "#e8ecf2", "#9aa4b5", "#1b2029", "#1f6f43", "#0e1116"
PIN_ON, PIN_OFF = "#ffd84d", "#3a3f4b"
GREEN_ON, GREEN_OFF = "#3ddc84", "#16331d"
RED_ON, RED_OFF = "#ff4545", "#3a1717"
WIRE_ON, WIRE_OFF = "#ffd84d", "#596273"
SPI_COLOR, I2C_ON, I2C_OFF = "#4d8dff", "#e0c3ff", "#7b5cc4"
POWER_ON, POWER_OFF, SHORT = "#ff8c1a", "#7a2e2e", "#ff2d2d"
RAIL_COLORS = {"3V3": "#ff9f43", "5V": "#ff4545", "GND": "#111111"}
BUTTON_UP, BUTTON_DOWN = "#b3261e", "#ff6b5e"
LOCK_OPEN, LOCK_SHUT = "#1f7a45", "#3a3f4b"
DIODE_NOTES = {
    DiodeMode.CORRECT: "",
    DiodeMode.MISSING: "no diode",
    DiodeMode.BACKWARDS: "reversed",
}

Signal = tuple[Output, bool]  # (pin, active when low)


def _pen(color: str, width: float = 2.0) -> QPen:
    pen = QPen(QColor(color), width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    return pen


def _route(start: QPointF, lane_x: float, end: QPointF) -> QPainterPath:
    path = QPainterPath(start)
    path.lineTo(lane_x, start.y())
    path.lineTo(lane_x, end.y())
    path.lineTo(end)
    return path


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


def reader_status(door: DoorState) -> str:
    if door.reader_deaf:
        return "disturbed: not reading"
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


class Drawing:
    def __init__(
        self, scene: QGraphicsScene, state: RigState, on_button: Callable[[], None]
    ) -> None:
        self._scene = scene
        self.pins: dict[int, Lamp] = {}
        self._pin_text: dict[int, str] = {}
        self.units: dict[int, DoorUnit] = {}
        self._origins: dict[int, QPointF] = {}
        self._wires: list[Wire] = []
        self._i2c: list[QGraphicsPathItem] = []
        self._names = roles(state.plan)
        self._build_pi(self._names)
        self.button = self._build_button(on_button)
        self._supply, self._supply_text = self._build_supply()
        chips = self._build_expanders(state.plan.expanders)
        columns = min(GRID_COLUMNS, len(state.doors))
        for index, door in enumerate(state.doors):
            col, row = index % columns, index // columns
            origin = QPointF(GRID_X + col * (UNIT_W + UNIT_GAP), row * (UNIT_H + UNIT_GAP))
            self._origins[door.id] = origin
            self.units[door.id] = self._build_unit(door, origin)
        self._power = self._build_buses()
        self._build_signal_wires(state, chips)
        self.hub = self._build_hub() if len(state.doors) > 4 else None

    def pin_point(self, physical: int) -> QPointF:
        return self.pins[physical].sceneBoundingRect().center()

    def show(self, state: RigState) -> None:
        for physical, gpio in HEADER.items():
            level = state.levels.get(Gpio(gpio))
            self.pins[physical].set_lit(bool(level))
            suffix = "" if level is None else f" · {'HIGH' if level else 'LOW'}"
            ma = state.electrical.output_ma.get(Gpio(gpio))
            if ma is not None:
                suffix += f" · {ma:.1f} mA"
            self.pins[physical].setToolTip(self._pin_text[physical] + suffix)
        for wire in self._wires:
            on = any(_active(state.levels, signal) for signal in wire.signals)
            wire.item.setPen(_pen(WIRE_ON if on else WIRE_OFF, 1.5))
        for item in self._i2c:
            item.setPen(_pen(I2C_ON if state.i2c_active else I2C_OFF, 1.5))
        self.button.setBrush(QColor(BUTTON_DOWN if state.button_pressed else BUTTON_UP))
        powered = any(door.lock_open for door in state.doors)
        color = SHORT if state.shorted else POWER_ON if powered else POWER_OFF
        self._power.setPen(_pen(color, 3))
        self._supply.setBrush(QColor("#5c1414" if state.shorted else PANEL))
        amps = state.electrical.now.amps_12v
        self._supply_text.setText("SHORT CIRCUIT" if state.shorted else f"{amps:.1f} A of 1.5 A")
        photos: dict[int, float] = {}
        for entry in state.log:
            if entry.frame is not None:
                photos[entry.door_id] = entry.time
        for door in state.doors:
            self._show_door(self.units[door.id], door, state)
            taken = photos.get(door.id)
            flash = taken is not None and state.time - taken < PHOTO_FLASH_SECONDS
            self.units[door.id].camera.set_lit(flash)

    def _show_door(self, unit: DoorUnit, door: DoorState, state: RigState) -> None:
        unit.title.setText(door.name)
        unit.green.set_lit(door.green)
        unit.red.set_lit(door.red)
        unit.status.setText(reader_status(door))
        unit.contact.setPath(_contact_path(door.relay_closed))
        unit.lock.setBrush(QColor(LOCK_OPEN if door.lock_open else LOCK_SHUT))
        unit.lock_text.setText("OPEN" if door.lock_open else "LOCKED")
        unit.diode.setPath(_diode_path(state.diode))
        unit.diode_text.setText(DIODE_NOTES[state.diode])
        if state.shorted and door.relay_closed:
            unit.loop.setPen(_pen(SHORT, 3))
        elif door.lock_open:
            pen = QPen(QColor(POWER_ON), 3, Qt.PenStyle.DashLine)
            pen.setDashOffset(-state.time * 20)  # moving dashes: current flowing
            unit.loop.setPen(pen)
        else:
            unit.loop.setPen(QPen(Qt.PenStyle.NoPen))
        released = door.released_at
        unit.arc.setVisible(
            state.diode is DiodeMode.MISSING
            and released is not None
            and state.time - released < ARC_SECONDS
        )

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

    def _add_wire(self, path: QPainterPath, signals: list[Signal]) -> None:
        item = self._scene.addPath(path, _pen(WIRE_OFF, 1.5))
        item.setToolTip(" / ".join(self._names.get(pin, str(pin)) for pin, _ in signals))
        self._wires.append(Wire(item, signals))

    def _build_pi(self, names: dict[Output, str]) -> None:
        board = self._scene.addRect(QRectF(0, 0, 230, 440), _pen(OUTLINE, 1), QColor(BOARD))
        self._label("Raspberry Pi 4", 12, 10, board, 11)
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
                lamp.setToolTip(self._pin_text[physical])
            self.pins[physical] = lamp

    def _build_button(self, on_button: Callable[[], None]) -> ButtonItem:
        button = ButtonItem(QRectF(60, 470, 60, 60), on_button)
        button.setBrush(QColor(BUTTON_UP))
        button.setPen(_pen(INK, 2))
        self._scene.addItem(button)
        self._label("EMERGENCY", 52, 536, None, 9)
        start = self.pin_point(PHYSICAL[BUTTON_GPIO])
        path = QPainterPath(start)
        path.lineTo(135, start.y())
        path.lineTo(135, 500)
        path.lineTo(120, 500)
        self._add_wire(path, [(Gpio(BUTTON_GPIO), True)])
        return button

    def _build_supply(self) -> tuple[QGraphicsRectItem, QGraphicsSimpleTextItem]:
        supply = self._scene.addRect(
            QRectF(0, SUPPLY_Y, 230, 80), _pen(OUTLINE, 1), QColor(PANEL)
        )
        supply.setToolTip("12 V adapter, 1.5 A: + to every relay COM, - to every lock")
        self._label("12 V adapter (1.5 A)", 12, SUPPLY_Y + 10, supply, 10)
        text = self._label("0.0 A of 1.5 A", 12, SUPPLY_Y + 40, supply, 10, POWER_ON)
        return supply, text

    def _build_expanders(self, count: int) -> list[QGraphicsRectItem]:
        chips = []
        for index in range(count):
            y = 20 + index * 84
            address = EXPANDER_BASE_ADDRESS + index
            chip = self._scene.addRect(
                QRectF(250, y, 100, 66), _pen(OUTLINE, 1), QColor("#3b2f5c")
            )
            chip.setToolTip(f"MCP23017 at 0x{address:02X}: 16 outputs, 4 doors")
            self._label(f"MCP23017\n0x{address:02X}", 258, y + 12, chip, 9)
            for offset, physical in enumerate((PHYSICAL[2], PHYSICAL[3])):  # SDA, SCL
                end = QPointF(250, y + 20 + offset * 8)
                path = _route(self.pin_point(physical), 238 + offset * 4, end)
                self._i2c.append(self._scene.addPath(path, _pen(I2C_OFF, 1.5)))
            chips.append(chip)
        return chips

    def _build_hub(self) -> QGraphicsRectItem:
        hub = self._scene.addRect(QRectF(250, 470, 100, 44), _pen(OUTLINE, 1), QColor("#2b2f3a"))
        hub.setToolTip("Powered USB hub: the Pi 4 has 4 USB ports, one camera per door")
        self._label("USB hub\n(powered)", 262, 476, hub, 8)
        return hub

    def _build_unit(self, door: DoorState, origin: QPointF) -> DoorUnit:
        frame = QGraphicsRectItem(0, 0, UNIT_W, UNIT_H)
        frame.setPos(origin)
        frame.setPen(_pen("#2c3340", 1))
        frame.setBrush(QColor(PANEL))
        self._scene.addItem(frame)
        title = self._label(door.name, 8, 6, frame, 10)
        reader = QGraphicsRectItem(8, 30, 88, 56, frame)
        reader.setBrush(QColor("#1e4fa3"))
        reader.setPen(_pen(OUTLINE, 1))
        reader.setData(READER_KEY, door.id)
        reader.setToolTip(f"RC522 reader of door {door.id}: drop a card here")
        self._label("RC522", 30, 50, reader, 9)
        status = self._label("ready", 8, 92, frame, 8, MUTED)
        green = Lamp(QRectF(108, 34, 16, 16), GREEN_ON, GREEN_OFF, frame)
        green.setToolTip("green LED, 220 ohm resistor")
        red = Lamp(QRectF(132, 34, 16, 16), RED_ON, RED_OFF, frame)
        red.setToolTip("red LED, 220 ohm resistor")
        camera = Lamp(QRectF(176, 30, 24, 24), INK, "#2b2f3a", frame)
        camera.setToolTip(f"USB camera of door {door.id}: flashes when it takes a photo")
        self._label("CAM", 153, 37, frame, 7, MUTED)
        relay = QGraphicsRectItem(108, 60, 100, 40, frame)
        relay.setBrush(QColor("#2a3a5c"))
        relay.setPen(_pen(OUTLINE, 1))
        relay.setToolTip("relay channel: COM, NO; input active low")
        self._label("relay", 160, 64, relay, 8)
        contact = QGraphicsPathItem(_contact_path(False), frame)
        contact.setPen(_pen(INK, 2))
        lock = QGraphicsRectItem(108, 120, 100, 50, frame)
        lock.setPen(_pen(OUTLINE, 1))
        lock.setToolTip("12 V lock, 0.8 A, power to open")
        lock_text = self._label("LOCKED", 128, 136, lock, 10)
        diode = QGraphicsPathItem(_diode_path(DiodeMode.CORRECT), frame)
        diode.setPen(_pen(INK, 1.5))
        diode.setBrush(QColor(INK))
        diode.setToolTip("1N4007 flyback diode across the lock")
        diode_text = self._label("", 60, 172, frame, 8, RED_ON)
        loop = QGraphicsPathItem(_loop_path(), frame)
        loop.setPen(QPen(Qt.PenStyle.NoPen))
        arc = self._label("arc!", 152, 102, frame, 9, PIN_ON)
        arc.setVisible(False)
        return DoorUnit(
            title, reader, status, green, red, camera, contact, lock, lock_text, diode,
            diode_text, loop, arc,
        )  # fmt: skip

    def _build_buses(self) -> QGraphicsPathItem:
        origins = list(self._origins.values())
        sck = self.pin_point(PHYSICAL[SPI_GPIOS["SCK"]])
        spi = QPainterPath(sck)
        spi.lineTo(SPI_X, sck.y())
        spi.lineTo(SPI_X, max(o.y() for o in origins) + 58)
        for origin in origins:
            spi.moveTo(SPI_X, origin.y() + 58)
            spi.lineTo(origin.x() + 8, origin.y() + 58)
        bus = self._scene.addPath(spi, _pen(SPI_COLOR, 3))
        bus.setToolTip("SPI bus: SCK GPIO11, MOSI GPIO10, MISO GPIO9 to every reader")
        lowest = max(max(o.y() for o in origins) + 182, SUPPLY_Y + 20)
        power = QPainterPath(QPointF(230, SUPPLY_Y + 20))
        power.lineTo(POWER_X, SUPPLY_Y + 20)
        power.moveTo(POWER_X, 0)
        power.lineTo(POWER_X, lowest)
        for origin in origins:
            power.moveTo(POWER_X, origin.y() + 182)
            power.lineTo(origin.x() + 214, origin.y() + 182)
            power.lineTo(origin.x() + 214, origin.y() + 145)
        item = self._scene.addPath(power, _pen(POWER_OFF, 3))
        item.setToolTip("12 V from the adapter to every relay COM")
        return item

    def _build_signal_wires(self, state: RigState, chips: list[QGraphicsRectItem]) -> None:
        gpio_doors = [d for d in state.doors if isinstance(state.plan.doors[d.id].relay, Gpio)]
        total = 3 * len(gpio_doors) + (len(state.doors) - len(gpio_doors))
        spacing = min(3.0, LANE_SPAN / max(total, 1))
        lane = 0
        for door in state.doors:
            pins = state.plan.doors[door.id]
            o = self._origins[door.id]
            if isinstance(pins.relay, Gpio):
                targets: list[tuple[Output, bool, QPointF]] = [
                    (pins.relay, True, QPointF(o.x() + 108, o.y() + 80)),
                    (pins.green, False, QPointF(o.x() + 116, o.y() + 42)),
                    (pins.red, False, QPointF(o.x() + 140, o.y() + 42)),
                ]
                for pin, active_low, end in targets:
                    assert isinstance(pin, Gpio)
                    start = self.pin_point(PHYSICAL[pin.n])
                    self._add_wire(_route(start, LANE_X + spacing * lane, end), [(pin, active_low)])
                    lane += 1
            else:
                chip = chips[pins.relay.chip].rect()
                start = QPointF(chip.right(), chip.center().y())
                end = QPointF(o.x(), o.y() + 110)
                signals: list[Signal] = [
                    (pins.relay, True),
                    (pins.green, False),
                    (pins.red, False),
                ]
                self._add_wire(_route(start, LANE_X + spacing * lane, end), signals)
                lane += 1
