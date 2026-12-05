"""Routes of the rig's wires and buses (spec §4).

Horizontal runs lie in the gutters between unit rows, vertical runs in the trunk area left of
the grid. A wire enters a unit only with its last segment, through the unit's top or bottom edge.
"""

from collections.abc import Callable
from dataclasses import dataclass, field

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QPainterPath

from keycardsim.model.pins import (
    BUTTON_GPIO,
    I2C_GPIOS,
    PHYSICAL,
    SPI_GPIOS,
    ExpanderPin,
    Gpio,
    Output,
    PinPlan,
)

UNIT_W, UNIT_H, UNIT_GAP, ROW_GAP = 220.0, 190.0, 20.0, 68.0
GRID_X, GRID_Y = 480.0, 68.0
SUPPLY_Y = 580.0
TRUNK_X0, TRUNK_STEP, LANE_STEP, LABEL_STEP = 362.0, 4.0, 3.0, 14.0
BUTTON_X = 140.0

Signal = tuple[Output, bool]  # (pin, active when low)


@dataclass
class Route:
    kind: str  # spi, i2c, v12, v5, signal
    door: int | None  # None for trunks and for wires that belong to no door
    path: QPainterPath
    signals: list[Signal] = field(default_factory=list)


def unit_origin(index: int, columns: int) -> QPointF:
    col, row = index % columns, index // columns
    return QPointF(GRID_X + col * (UNIT_W + UNIT_GAP), GRID_Y + row * (UNIT_H + ROW_GAP))


def polyline(points: list[QPointF]) -> QPainterPath:
    path = QPainterPath(points[0])
    for point in points[1:]:
        path.lineTo(point)
    return path


class Router:
    def __init__(
        self,
        plan: PinPlan,
        origins: dict[int, QPointF],
        pin_point: Callable[[int], QPointF],
        chips: list[QRectF],
    ) -> None:
        self._plan, self._origins, self._pin, self._chips = plan, origins, pin_point, chips
        self.routes: list[Route] = []
        self.labels: list[tuple[str, QPointF]] = []
        self._trunk_x = TRUNK_X0
        self._lanes: dict[tuple[float, object], int] = {}
        self._lane_count: dict[float, int] = {}
        x_spi, x_5v, x_12v = self._trunk(), self._trunk(), self._trunk()
        self._spi(x_spi)
        self._v5(x_5v)
        self._v12(x_12v)
        self._i2c()
        self._signals()
        self._button()

    def _trunk(self) -> float:
        x = self._trunk_x
        self._trunk_x += TRUNK_STEP
        return x

    def _lane(self, row_top: float, key: object) -> float:
        """Own y in the gutter above a row; the same key gets the same lane."""
        if (row_top, key) not in self._lanes:
            self._lanes[(row_top, key)] = self._lane_count.get(row_top, 0)
            self._lane_count[row_top] = self._lane_count.get(row_top, 0) + 1
        return row_top - 5 - LANE_STEP * self._lanes[(row_top, key)]

    def _exit(self, physical: int) -> list[QPointF]:
        """Leave a header pin downwards into the gap between pin rows."""
        centre = self._pin(physical)
        gap = centre.y() + (9 if physical % 2 else 11)
        return [centre, QPointF(centre.x(), gap)]

    def _trunk_route(
        self, kind: str, x: float, start: list[QPointF], ys: list[float], level: int, text: str
    ) -> None:
        gap = start[-1].y()
        top = min(ys) - LABEL_STEP * level
        path = polyline([*start, QPointF(x, gap)])
        path.moveTo(x, min(top, gap))
        path.lineTo(x, max(*ys, gap))
        self.routes.append(Route(kind, None, path))
        self.labels.append((text, QPointF(x + 2, top - 13)))

    def _spi(self, x: float) -> None:
        ys = []
        for door, o in self._origins.items():
            y = self._lane(o.y(), "spi")
            ys.append(y)
            points = [(x, y), (o.x() + 100, y), (o.x() + 100, o.y() + 58), (o.x() + 96, o.y() + 58)]
            self.routes.append(Route("spi", door, polyline([QPointF(*p) for p in points])))
        start = self._exit(PHYSICAL[SPI_GPIOS["SCK"]])
        self._trunk_route("spi", x, start, ys, 2, "SPI")

    def _v5(self, x: float) -> None:
        ys = []
        for door, o in self._origins.items():
            y = self._lane(o.y(), "5v")
            ys.append(y)
            points = [QPointF(x, y), QPointF(o.x() + 128, y), QPointF(o.x() + 128, o.y() + 60)]
            self.routes.append(Route("v5", door, polyline(points)))
        self._trunk_route("v5", x, self._exit(2), ys, 1, "5 V")

    def _v12(self, x: float) -> None:
        supply = SUPPLY_Y + 20
        ys = [supply]
        for door, o in self._origins.items():
            y = o.y() + UNIT_H + 6
            ys.append(y)
            points = [QPointF(x, y), QPointF(o.x() + 214, y), QPointF(o.x() + 214, o.y() + 145)]
            self.routes.append(Route("v12", door, polyline(points)))
        path = polyline([QPointF(230, supply), QPointF(x, supply)])
        path.moveTo(x, min(ys))
        path.lineTo(x, max(ys))
        self.routes.append(Route("v12", None, path))
        self.labels.append(("12 V", QPointF(238, supply - 16)))

    def _i2c(self) -> None:
        for chip in self._chips:
            for offset, physical in enumerate((PHYSICAL[I2C_GPIOS[0]], PHYSICAL[I2C_GPIOS[1]])):
                lane_x, y = 238.0 + offset * 4, chip.y() + 20 + offset * 8
                points = [*self._exit(physical)]
                gap = points[-1].y()
                points += [QPointF(lane_x, gap), QPointF(lane_x, y), QPointF(chip.x(), y)]
                self.routes.append(Route("i2c", None, polyline(points)))
        if self._chips:
            self.labels.append(("I2C", QPointF(self._chips[0].x(), self._chips[0].y() - 16)))

    def _gutter_wire(
        self, start: list[QPointF], key: object, o: QPointF, enter: tuple[float, float]
    ) -> list[QPointF]:
        """Out to a trunk lane, along the gutter above the unit's row, down into the unit."""
        trunk, lane = self._trunk(), self._lane(o.y(), key)
        gap = start[-1].y()
        return [
            *start,
            QPointF(trunk, gap),
            QPointF(trunk, lane),
            QPointF(o.x() + enter[0], lane),
            QPointF(o.x() + enter[0], o.y() + enter[1]),
        ]

    def _signals(self) -> None:
        for door, pins in self._plan.doors.items():
            o = self._origins[door]
            if isinstance(pins.relay, Gpio):
                targets = [
                    (pins.relay, True, (204.0, 60.0)),
                    (pins.green, False, (116.0, 34.0)),
                    (pins.red, False, (140.0, 34.0)),
                ]
                for pin, active_low, enter in targets:
                    assert isinstance(pin, Gpio)
                    points = self._gutter_wire(self._exit(PHYSICAL[pin.n]), (door, pin), o, enter)
                    self.routes.append(Route("signal", door, polyline(points), [(pin, active_low)]))
            else:
                assert isinstance(pins.cs, ExpanderPin)
                chip = self._chips[pins.relay.chip]
                start = QPointF(chip.right(), chip.y() + 8 + 14 * (pins.cs.n // 4))
                points = self._gutter_wire([start], door, o, (160.0, 12.0))
                signals: list[Signal] = [(pins.relay, True), (pins.green, False), (pins.red, False)]
                self.routes.append(Route("signal", door, polyline(points), signals))

    def _button(self) -> None:
        start = self._exit(PHYSICAL[BUTTON_GPIO])
        gap = start[-1].y()
        points = [*start, QPointF(BUTTON_X, gap), QPointF(BUTTON_X, 500), QPointF(120, 500)]
        self.routes.append(Route("signal", None, polyline(points), [(Gpio(BUTTON_GPIO), True)]))
