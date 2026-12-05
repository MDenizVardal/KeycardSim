"""Main window: top bar, drawn rig with card tray, hotel app and electrical panel."""

from PySide6.QtCore import QElapsedTimer, Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QSpinBox,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from keycardsim.model.limits import plan_systems, systems_notice
from keycardsim.model.pins import MAX_DIRECT_DOORS, WIRING_LABELS, Wiring, effective_wiring
from keycardsim.model.report import format_time
from keycardsim.model.rig import Rig
from keycardsim.ui.app_view import AppView
from keycardsim.ui.card_tray import CardTray
from keycardsim.ui.electrical_view import ElectricalView
from keycardsim.ui.icon import make_icon
from keycardsim.ui.rig_view import RigView

TITLE = "Smart Hotel Key Card Simulator"
TICK_MS = 50
MAX_TICK_SECONDS = 0.5  # after a stall (window dragged), do not jump far ahead
MAX_ROOMS = 9999


class MainWindow(QMainWindow):
    def __init__(self, rooms: int = 2, live: bool = True) -> None:
        super().__init__()
        self.setWindowTitle(TITLE)
        self.setWindowIcon(make_icon())
        self.rooms = QSpinBox()
        self.rooms.setRange(1, MAX_ROOMS)
        self.rooms.setKeyboardTracking(False)
        self.rooms.setValue(rooms)
        self.wiring = QComboBox()
        for wiring in Wiring:
            self.wiring.addItem(WIRING_LABELS[wiring], wiring)
        self.interference = QCheckBox("Reader interference")
        self.reinit_fix = QCheckBox("Re-init fix")
        self.reinit_fix.setChecked(True)
        self.reset_button = QPushButton("Reset")
        self.clock_label = QLabel()
        self.notice = QLabel()
        self.notice.setStyleSheet("color: #b45309; font-weight: 700;")
        self.rig_view = RigView()
        self.tray = CardTray()
        self.app_view = AppView()
        self.electrical_view = ElectricalView()
        self.setCentralWidget(self._layout())
        self.rig: Rig
        self.rebuild()
        self.rooms.valueChanged.connect(self.rebuild)
        self.wiring.currentIndexChanged.connect(self.rebuild)
        self.reset_button.clicked.connect(self.rebuild)
        self.interference.toggled.connect(self._interference_changed)
        self.reinit_fix.toggled.connect(self._reinit_fix_changed)
        self._elapsed = QElapsedTimer()
        self._timer = QTimer(self)
        self._timer.setInterval(TICK_MS)
        self._timer.timeout.connect(self._on_timer)
        if live:
            self._elapsed.start()
            self._timer.start()

    def rebuild(self) -> None:
        systems = plan_systems(self.rooms.value())
        doors = systems[0]
        self.notice.setText(systems_notice(systems))
        self.notice.setVisible(len(systems) > 1)
        if doors > MAX_DIRECT_DOORS:
            self.wiring.blockSignals(True)
            self.wiring.setCurrentIndex(self.wiring.findData(Wiring.EXPANDER))
            self.wiring.blockSignals(False)
        self.wiring.setEnabled(3 <= doors <= MAX_DIRECT_DOORS)
        self.rig = Rig(doors, effective_wiring(doors, Wiring(self.wiring.currentData())))
        self.rig.set_interference(self.interference.isChecked())
        self.rig.set_reinit_fix(self.reinit_fix.isChecked())
        self.rig_view.set_rig(self.rig)
        self.app_view.set_rig(self.rig)
        self.electrical_view.set_rig(self.rig)
        self.refresh()

    def tick(self, seconds: float) -> None:
        self.rig.advance(seconds)
        self.refresh()

    def refresh(self) -> None:
        state = self.rig.state()
        self.rig_view.show_state(state)
        self.tray.set_cards(state.cards)
        self.app_view.show_state(state)
        self.electrical_view.show_state(state)
        self.clock_label.setText(f"Simulated {format_time(state.started_at, state.time)[11:]}")

    def _layout(self) -> QWidget:
        top = QHBoxLayout()
        for widget in (
            QLabel("Rooms"),
            self.rooms,
            QLabel("Wiring"),
            self.wiring,
            self.interference,
            self.reinit_fix,
            self.reset_button,
        ):
            top.addWidget(widget)
        top.addStretch()
        top.addWidget(self.clock_label)
        left = QWidget()
        left_box = QVBoxLayout(left)
        left_box.setContentsMargins(0, 0, 0, 0)
        left_box.addWidget(self.rig_view, 1)
        left_box.addWidget(QLabel("Card tray: drag a card onto a reader"))
        self.tray.setMaximumHeight(130)
        left_box.addWidget(self.tray)
        right = QSplitter(Qt.Orientation.Vertical)
        right.addWidget(self.app_view)
        right.addWidget(self.electrical_view)
        main = QSplitter(Qt.Orientation.Horizontal)
        main.addWidget(left)
        main.addWidget(right)
        main.setStretchFactor(0, 3)
        main.setStretchFactor(1, 2)
        central = QWidget()
        box = QVBoxLayout(central)
        box.addLayout(top)
        box.addWidget(self.notice)
        box.addWidget(main, 1)
        return central

    def _interference_changed(self, on: bool) -> None:
        self.rig.set_interference(on)

    def _reinit_fix_changed(self, on: bool) -> None:
        self.rig.set_reinit_fix(on)

    def _on_timer(self) -> None:
        self.tick(min(self._elapsed.restart() / 1000, MAX_TICK_SECONDS))
