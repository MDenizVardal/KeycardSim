"""Electrical panel: power bars, diode selector with the release-current chart, limit checks."""

from collections.abc import Callable

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPaintEvent, QPen
from PySide6.QtWidgets import (
    QButtonGroup,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QRadioButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from keycardsim.model import parts
from keycardsim.model.devices import DiodeMode
from keycardsim.model.electrical import (
    Check,
    Status,
    release,
    release_current,
    release_stop_seconds,
)
from keycardsim.model.rig import Rig, RigState

DIODE_LABELS = {
    DiodeMode.CORRECT: "Correct (stripe to +12 V)",
    DiodeMode.MISSING: "Missing",
    DiodeMode.BACKWARDS: "Backwards",
}
STATUS_COLORS = {Status.OK: "#15803d", Status.FLAGGED: "#dc2626", Status.NOTE: "#5f6b7a"}
# Bar fills are lighter tints so the dark bar text stays readable.
BAR_COLORS = {Status.OK: "#86efac", Status.FLAGGED: "#fca5a5", Status.NOTE: "#cbd5e1"}
CHART_MS = 12.0
CHART_TEXT = {
    DiodeMode.MISSING: "Arcs over: the current stops in microseconds",
    DiodeMode.BACKWARDS: "Short circuit: no lock current at all",
}


class ReleaseChart(QWidget):
    """Lock current after the relay opens, with the diode fitted correctly."""

    def __init__(self) -> None:
        super().__init__()
        self.mode = DiodeMode.CORRECT
        self.setMinimumHeight(150)

    def set_mode(self, mode: DiodeMode) -> None:
        self.mode = mode
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#ffffff"))
        area = QRectF(self.rect()).adjusted(44, 12, -12, -28)
        painter.setPen(QPen(QColor("#9aa5b1"), 1))
        painter.drawRect(area)
        painter.setPen(QColor("#1f2933"))
        painter.drawText(QPointF(4, area.top() + 10), f"{parts.LOCK_AMPS:.1f} A")
        painter.drawText(QPointF(4, area.bottom()), "0 A")
        painter.drawText(QPointF(area.left(), area.bottom() + 18), "0 ms")
        painter.drawText(QPointF(area.right() - 40, area.bottom() + 18), f"{CHART_MS:.0f} ms")
        if self.mode is not DiodeMode.CORRECT:
            painter.setPen(QColor("#dc2626"))
            painter.drawText(area, Qt.AlignmentFlag.AlignCenter, CHART_TEXT[self.mode])
            painter.end()
            return
        path = QPainterPath()
        for step in range(101):
            t = CHART_MS / 1000 * step / 100
            x = area.left() + area.width() * step / 100
            y = area.bottom() - area.height() * release_current(t) / parts.LOCK_AMPS
            if step == 0:
                path.moveTo(x, y)
            else:
                path.lineTo(x, y)
        painter.setPen(QPen(QColor("#ff8c1a"), 2))
        painter.drawPath(path)
        stop_ms = release_stop_seconds() * 1000
        stop_x = area.left() + area.width() * stop_ms / CHART_MS
        painter.setPen(QPen(QColor("#9aa5b1"), 1, Qt.PenStyle.DashLine))
        painter.drawLine(QPointF(stop_x, area.top()), QPointF(stop_x, area.bottom()))
        painter.setPen(QColor("#1f2933"))
        painter.drawText(QPointF(stop_x + 4, area.top() + 24), f"{stop_ms:.1f} ms")
        painter.end()


class ElectricalView(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self._rig: Rig | None = None
        self._checks_key: tuple[Check, ...] | None = None
        self._styles: dict[str, str] = {}
        self.bars: dict[str, QProgressBar] = {}
        for name in ("12 V", "5 V", "3.3 V"):
            bar = QProgressBar()
            bar.setRange(0, 1000)
            bar.setTextVisible(True)
            self.bars[name] = bar
        self.radios: dict[DiodeMode, QRadioButton] = {}
        group = QButtonGroup(self)
        diode_row = QHBoxLayout()
        diode_row.addWidget(QLabel("Flyback diodes:"))
        for mode in DiodeMode:
            radio = QRadioButton(DIODE_LABELS[mode])
            group.addButton(radio)
            radio.toggled.connect(self._diode_slot(mode))
            diode_row.addWidget(radio)
            self.radios[mode] = radio
        diode_row.addStretch()
        self.chart = ReleaseChart()
        self.explanation = QLabel()
        self.explanation.setWordWrap(True)
        self.checks_table = QTableWidget(0, 5)
        self.checks_table.setHorizontalHeaderLabels(
            ["Check", "Status", "Now", "Worst case", "Why / what to do"]
        )
        self.checks_table.verticalHeader().setVisible(False)
        self.checks_table.setWordWrap(True)
        self.checks_table.horizontalHeader().setStretchLastSection(True)
        title = QLabel("Electrical")
        title.setStyleSheet("font-weight: 700; font-size: 14px;")
        layout = QVBoxLayout(self)
        layout.addWidget(title)
        for bar in self.bars.values():
            layout.addWidget(bar)
        layout.addLayout(diode_row)
        layout.addWidget(self.chart)
        layout.addWidget(self.explanation)
        layout.addWidget(self.checks_table, 1)

    def set_rig(self, rig: Rig) -> None:
        self._rig = rig
        self._checks_key = None
        state = rig.state()
        self.radios[state.diode].setChecked(True)
        self.chart.set_mode(state.diode)
        self.explanation.setText(release(state.diode).summary)
        self.show_state(state)

    def show_state(self, state: RigState) -> None:
        report = state.electrical
        found = {check.name: check for check in report.checks}
        now, worst = report.now, report.worst
        self._set_bar(
            "12 V", now.amps_12v, worst.amps_12v, parts.ADAPTER_12V_AMPS, "A",
            found["12 V supply"], shorted=state.shorted,
        )  # fmt: skip
        self._set_bar(
            "5 V", now.amps_5v, worst.amps_5v, parts.PI_SUPPLY_AMPS, "A", found["5 V supply"]
        )
        self._set_bar(
            "3.3 V", now.ma_3v3, worst.ma_3v3, parts.RAIL_3V3_LIMIT_MA, "mA",
            found["3.3 V rail"],
        )  # fmt: skip
        key = tuple(report.checks)
        if key != self._checks_key:
            self._checks_key = key
            self._fill_checks(report.checks)

    def _set_bar(
        self,
        name: str,
        now: float,
        worst: float,
        limit: float,
        unit: str,
        check: Check,
        shorted: bool = False,
    ) -> None:
        bar = self.bars[name]
        bar.setValue(round(min(now / limit, 1.0) * 1000))
        now_text = "SHORT CIRCUIT" if shorted else f"{now:.2f} {unit} now"
        bar.setFormat(
            f"{name}: {now_text} · {worst:.2f} {unit} worst · limit {limit:g} {unit}"
        )
        style = f"QProgressBar::chunk {{ background: {BAR_COLORS[check.status]}; }}"
        if self._styles.get(name) != style:
            self._styles[name] = style
            bar.setStyleSheet(style)

    def _fill_checks(self, checks: list[Check]) -> None:
        self.checks_table.setRowCount(len(checks))
        for row, check in enumerate(checks):
            advice = check.reason
            if check.suggestion:
                advice = f"{check.reason}. {check.suggestion}."
            cells = [check.name, check.status.value, check.now, check.worst, advice]
            for column, text in enumerate(cells):
                item = QTableWidgetItem(text)
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                if column == 4:
                    item.setToolTip(advice)
                if column == 1:
                    item.setForeground(QColor(STATUS_COLORS[check.status]))
                self.checks_table.setItem(row, column, item)
        self.checks_table.resizeRowsToContents()

    def _diode_slot(self, mode: DiodeMode) -> Callable[[bool], None]:
        def chosen(checked: bool) -> None:
            if checked:
                self._choose_diode(mode)

        return chosen

    def _choose_diode(self, mode: DiodeMode) -> None:
        if self._rig is None:
            return  # set_rig() checks the radio before any rig action is needed
        self._rig.set_diode(mode)
        self.chart.set_mode(mode)
        self.explanation.setText(release(mode).summary)
        self.show_state(self._rig.state())
