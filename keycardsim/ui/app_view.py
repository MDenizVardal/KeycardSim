"""The built-in hotel app: emergency, doors, cards and the access log with PDF export."""

from collections.abc import Callable, Sequence
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from keycardsim.model.records import Decision, Role
from keycardsim.model.report import ReportFilters, ReportRow, format_time
from keycardsim.model.rig import Rig, RigState
from keycardsim.ui.frame_image import draw_frame
from keycardsim.ui.pdf_export import export_pdf

TIME_RANGES: list[tuple[str, float | None]] = [
    ("Whole session", None),
    ("Last 5 minutes", 300.0),
    ("Last 15 minutes", 900.0),
    ("Last hour", 3600.0),
]
EDIT_ON_DOUBLE_CLICK = (
    QAbstractItemView.EditTrigger.DoubleClicked | QAbstractItemView.EditTrigger.EditKeyPressed
)


def _table(headers: list[str]) -> QTableWidget:
    table = QTableWidget(0, len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.verticalHeader().setVisible(False)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.horizontalHeader().setStretchLastSection(True)
    return table


def _item(text: str, key: object = None, editable: bool = False) -> QTableWidgetItem:
    item = QTableWidgetItem(text)
    if key is not None:
        item.setData(Qt.ItemDataRole.UserRole, key)
    if not editable:
        item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
    return item


def _error_label() -> QLabel:
    label = QLabel()
    label.setStyleSheet("color: #dc2626;")
    label.setWordWrap(True)
    return label


def _refill(combo: QComboBox, items: Sequence[tuple[str, object]]) -> None:
    """Replace a combo's items, keeping the chosen one when it still exists."""
    chosen = combo.currentData()
    combo.blockSignals(True)
    combo.clear()
    for text, data in items:
        combo.addItem(text, data)
    combo.setCurrentIndex(max(combo.findData(chosen), 0))
    combo.blockSignals(False)


class AppView(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self._rig: Rig | None = None
        self._state: RigState | None = None
        self._filling = False
        self._keys: dict[str, object] = {}
        self._rows: list[ReportRow] = []
        self.banner = QLabel("EMERGENCY ACTIVE: every door opens on any card")
        self.banner.setStyleSheet(
            "background: #b3261e; color: white; font-weight: 700; padding: 6px;"
        )
        self.banner.hide()
        self.emergency_button = QPushButton("Turn emergency on")
        self.emergency_button.clicked.connect(self._toggle_emergency)
        self.tabs = QTabWidget()
        self.tabs.addTab(self._doors_tab(), "Doors")
        self.tabs.addTab(self._cards_tab(), "Cards")
        self.tabs.addTab(self._log_tab(), "Log")
        title = QLabel("Hotel app")
        title.setStyleSheet("font-weight: 700; font-size: 14px;")
        top = QHBoxLayout()
        top.addWidget(title)
        top.addStretch()
        top.addWidget(self.emergency_button)
        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(self.banner)
        layout.addWidget(self.tabs)

    def set_rig(self, rig: Rig) -> None:
        self._rig = rig
        self._keys.clear()
        self.show_state(rig.state())

    def show_state(self, state: RigState) -> None:
        self._state = state
        self.banner.setVisible(state.emergency)
        label = "Turn emergency off" if state.emergency else "Turn emergency on"
        self.emergency_button.setText(label)
        self._show_door_choices(state)
        self._show_doors(state)
        self._show_cards(state)
        self._show_log(state)

    def filters(self, now: float) -> ReportFilters:
        door = self.filter_door.currentData()
        decision = self.filter_decision.currentData()
        seconds = self.filter_time.currentData()
        return ReportFilters(
            door_id=None if door is None else int(door),
            decision=None if decision is None else Decision(decision),
            since=None if seconds is None else now - float(seconds),
        )

    def export_to(self, path: Path) -> None:
        state = self._need_state()
        report = self._need_rig().report(self.filters(state.time), datetime.now())
        export_pdf(report, path)
        self.log_status.setText(f"Saved {path.name}")

    # --- tabs -----------------------------------------------------------------------------

    def _doors_tab(self) -> QWidget:
        self.doors_table = _table(["Name", "Lock", "Last activity"])
        self.doors_table.setEditTriggers(EDIT_ON_DOUBLE_CLICK)
        self.doors_table.itemChanged.connect(self._door_renamed)
        self.doors_error = _error_label()
        page = QWidget()
        box = QVBoxLayout(page)
        box.addWidget(QLabel("Double-click a name to rename the door."))
        box.addWidget(self.doors_table)
        box.addWidget(self.doors_error)
        return page

    def _cards_tab(self) -> QWidget:
        self.cards_table = _table(["UID", "Label", "Role", "Door", "Status"])
        self.cards_table.setEditTriggers(EDIT_ON_DOUBLE_CLICK)
        self.cards_table.itemChanged.connect(self._card_renamed)
        self.uid_edit = QLineEdit()
        self.uid_edit.setPlaceholderText("UID, 8 hex digits")
        self.label_edit = QLineEdit()
        self.label_edit.setPlaceholderText("Label")
        self.role_combo = QComboBox()
        for role in Role:
            self.role_combo.addItem(role.value.capitalize(), role)
        self.door_combo = QComboBox()
        self.add_button = QPushButton("Add card")
        self.add_button.clicked.connect(self._add_card)
        self.revoke_button = QPushButton("Revoke selected")
        self.revoke_button.clicked.connect(self._revoke)
        self.move_combo = QComboBox()
        self.move_button = QPushButton("Move selected to door")
        self.move_button.clicked.connect(self._move)
        self.cards_error = _error_label()
        add_row = QHBoxLayout()
        for widget in (self.uid_edit, self.label_edit, self.role_combo, self.door_combo):
            add_row.addWidget(widget)
        add_row.addWidget(self.add_button)
        edit_row = QHBoxLayout()
        edit_row.addWidget(self.revoke_button)
        edit_row.addStretch()
        edit_row.addWidget(self.move_combo)
        edit_row.addWidget(self.move_button)
        page = QWidget()
        box = QVBoxLayout(page)
        box.addLayout(add_row)
        box.addLayout(edit_row)
        box.addWidget(self.cards_table)
        box.addWidget(self.cards_error)
        return page

    def _log_tab(self) -> QWidget:
        self.filter_door = QComboBox()
        self.filter_decision = QComboBox()
        self.filter_decision.addItem("All decisions", None)
        self.filter_decision.addItem("Unlock", Decision.UNLOCK)
        self.filter_decision.addItem("Deny", Decision.DENY)
        self.filter_time = QComboBox()
        for text, seconds in TIME_RANGES:
            self.filter_time.addItem(text, seconds)
        for combo in (self.filter_door, self.filter_decision, self.filter_time):
            combo.currentIndexChanged.connect(self._filters_changed)
        self.export_button = QPushButton("Export PDF…")
        self.export_button.clicked.connect(self._export)
        self.log_table = _table(["Time", "Door", "Card", "Decision", "Reason", "Photo"])
        self.log_table.currentCellChanged.connect(self._show_photo)
        self.photo = QLabel("Select a denied entry with a photo to see it.")
        self.photo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.photo.setMinimumHeight(130)
        self.log_status = QLabel()
        filters = QHBoxLayout()
        for widget in (self.filter_door, self.filter_decision, self.filter_time):
            filters.addWidget(widget)
        filters.addStretch()
        filters.addWidget(self.export_button)
        page = QWidget()
        box = QVBoxLayout(page)
        box.addLayout(filters)
        box.addWidget(self.log_table, 1)
        box.addWidget(self.photo)
        box.addWidget(self.log_status)
        return page

    # --- showing state ----------------------------------------------------------------------

    def _changed(self, name: str, key: object) -> bool:
        if name in self._keys and self._keys[name] == key:
            return False
        self._keys[name] = key
        return True

    def _show_door_choices(self, state: RigState) -> None:
        names = [(door.name, door.id) for door in state.doors]
        if not self._changed("names", tuple(names)):
            return
        _refill(self.door_combo, names)
        _refill(self.move_combo, names)
        _refill(self.filter_door, [("All doors", None), *names])

    def _show_doors(self, state: RigState) -> None:
        last: dict[int, str] = {}
        for entry in state.log:
            when = format_time(state.started_at, entry.time)[11:]
            last[entry.door_id] = f"{when} · {entry.uid} · {entry.reason.value}"
        rows = [
            (d.id, d.name, "open" if d.lock_open else "locked", last.get(d.id, "none yet"))
            for d in state.doors
        ]
        if not self._changed("doors", tuple(rows)):
            return
        self._filling = True
        self.doors_table.setRowCount(len(rows))
        for row, (door_id, name, lock, activity) in enumerate(rows):
            self.doors_table.setItem(row, 0, _item(name, door_id, editable=True))
            self.doors_table.setItem(row, 1, _item(lock))
            self.doors_table.setItem(row, 2, _item(activity))
        self._filling = False

    def _show_cards(self, state: RigState) -> None:
        names = {door.id: door.name for door in state.doors}
        if not self._changed("cards", (tuple(state.cards), tuple(names.items()))):
            return
        self._filling = True
        self.cards_table.setRowCount(len(state.cards))
        for row, card in enumerate(state.cards):
            door = "all doors" if card.door_id is None else names[card.door_id]
            cells = [
                _item(card.uid, card.uid),
                _item(card.label, card.uid, editable=True),
                _item(card.role.value),
                _item(door),
                _item("active" if card.active else "revoked"),
            ]
            for column, item in enumerate(cells):
                self.cards_table.setItem(row, column, item)
        self._filling = False

    def _show_log(self, state: RigState) -> None:
        key = (
            len(state.log),
            self.filter_door.currentIndex(),
            self.filter_decision.currentIndex(),
            self.filter_time.currentIndex(),
            tuple(door.name for door in state.doors),
            tuple(state.cards),
        )
        if not self._changed("log", key):
            return
        self._rows = self._need_rig().report(self.filters(state.time), datetime.now()).rows
        self.log_table.setRowCount(len(self._rows))
        for row, entry in enumerate(self._rows):
            cells = [
                entry.time[11:],
                entry.door,
                entry.card,
                entry.decision.value,
                entry.reason.value,
                "photo" if entry.frame is not None else "",
            ]
            for column, text in enumerate(cells):
                self.log_table.setItem(row, column, _item(text))
        self.log_status.setText(f"{len(self._rows)} entries")
        row = self.log_table.currentRow()
        if row >= 0:
            self._show_photo(row, 0, -1, -1)

    # --- actions ----------------------------------------------------------------------------

    def _attempt(self, errors: QLabel, action: Callable[[], object]) -> bool:
        try:
            action()
        except ValueError as exc:
            errors.setText(str(exc))
            return False
        errors.clear()
        return True

    def _toggle_emergency(self) -> None:
        self._need_rig().set_emergency(not self._need_rig().state().emergency)
        self._refresh()

    def _add_card(self) -> None:
        rig = self._need_rig()
        role = Role(self.role_combo.currentData())
        door_id = None if role is Role.ADMIN else int(self.door_combo.currentData())
        uid, label = self.uid_edit.text(), self.label_edit.text()
        if self._attempt(self.cards_error, lambda: rig.add_card(uid, label, role, door_id)):
            self.uid_edit.clear()
            self.label_edit.clear()
        self._refresh()

    def _revoke(self) -> None:
        rig, uid = self._need_rig(), self._selected_uid()
        if uid is None:
            self.cards_error.setText("Select a card first.")
            return
        self._attempt(self.cards_error, lambda: rig.revoke_card(uid))
        self._refresh()

    def _move(self) -> None:
        rig, uid = self._need_rig(), self._selected_uid()
        if uid is None:
            self.cards_error.setText("Select a card first.")
            return
        door_id = int(self.move_combo.currentData())
        self._attempt(self.cards_error, lambda: rig.assign_card(uid, door_id))
        self._refresh()

    def _selected_uid(self) -> str | None:
        row = self.cards_table.currentRow()
        if row < 0:
            return None
        item = self.cards_table.item(row, 0)
        if item is None:
            raise RuntimeError("cards table row has no UID item")
        return str(item.data(Qt.ItemDataRole.UserRole))

    def _door_renamed(self, item: QTableWidgetItem) -> None:
        if self._filling or item.column() != 0:
            return
        rig, name = self._need_rig(), item.text()
        door_id = int(item.data(Qt.ItemDataRole.UserRole))
        self._attempt(self.doors_error, lambda: rig.rename_door(door_id, name))
        self._keys.pop("doors", None)
        self._keys.pop("names", None)

    def _card_renamed(self, item: QTableWidgetItem) -> None:
        if self._filling or item.column() != 1:
            return
        rig, uid, label = self._need_rig(), str(item.data(Qt.ItemDataRole.UserRole)), item.text()
        self._attempt(self.cards_error, lambda: rig.rename_card(uid, label))
        self._keys.pop("cards", None)

    def _filters_changed(self, _index: int) -> None:
        self._keys.pop("log", None)
        if self._state is not None:
            self._show_log(self._state)

    def _show_photo(self, row: int, _column: int, _old_row: int, _old_column: int) -> None:
        entry = self._rows[row] if 0 <= row < len(self._rows) else None
        if entry is None or entry.frame is None:
            self.photo.setText("No photo for this entry.")
            return
        self.photo.setPixmap(QPixmap.fromImage(draw_frame(entry.frame, entry.time)))

    def _export(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "Export access log", "access-log.pdf", "PDF files (*.pdf)"
        )
        if not path:
            return
        try:
            self.export_to(Path(path))
        except OSError as exc:
            self.log_status.setText(f"Could not save: {exc.strerror or exc}")

    def _refresh(self) -> None:
        self.show_state(self._need_rig().state())

    def _need_rig(self) -> Rig:
        if self._rig is None:
            raise RuntimeError("set_rig() first")
        return self._rig

    def _need_state(self) -> RigState:
        if self._state is None:
            raise RuntimeError("set_rig() first")
        return self._state
