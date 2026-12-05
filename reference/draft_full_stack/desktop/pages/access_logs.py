"""The entry log: every decision, filtered by door, card and decision, exported to CSV."""

import csv
from datetime import datetime

from api_client import ApiClient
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
    QVBoxLayout,
    QWidget,
)

COLUMNS = ["Time", "Door", "Card", "Decision", "Reason"]
PAGE_SIZE = 200


def row_values(event: dict) -> list[str]:
    return [
        datetime.fromtimestamp(event["ts"]).strftime("%Y-%m-%d %H:%M:%S"),
        str(event["door_id"]),
        event["card_uid"] or "(app)",
        event["decision"],
        event["reason"],
    ]


class AccessLogsPage(QWidget):
    def __init__(self, api: ApiClient):
        super().__init__()
        self._api = api
        self.events: dict[
            int, dict
        ] = {}  # by id, so a backfill after a reconnect adds no duplicates

        self.door = QComboBox()
        self.door.addItems(["All doors", "1", "2"])
        self.decision = QComboBox()
        self.decision.addItems(["All decisions", "unlock", "deny"])
        self.card = QLineEdit(placeholderText="Card UID contains")
        for combo in (self.door, self.decision):
            combo.currentTextChanged.connect(self._show)
        self.card.textChanged.connect(self._show)
        older = QPushButton("Load older")
        older.clicked.connect(self._load_older)
        export = QPushButton("Export CSV")
        export.clicked.connect(self._export)
        filters = QHBoxLayout()
        filters.addWidget(QLabel("Filter:"))
        filters.addWidget(self.door)
        filters.addWidget(self.decision)
        filters.addWidget(self.card)
        filters.addStretch()
        filters.addWidget(older)
        filters.addWidget(export)

        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setStretchLastSection(True)

        layout = QVBoxLayout(self)
        layout.addLayout(filters)
        layout.addWidget(self.table)

    def refresh(self) -> None:
        self._add(self._api.events(limit=PAGE_SIZE))

    def handle(self, message: dict) -> None:
        if message["type"] == "access_event":
            self._add([message["event"]])

    def visible_events(self) -> list[dict]:
        door, decision, card = (
            self.door.currentText(),
            self.decision.currentText(),
            self.card.text(),
        )
        return [
            e
            for e in sorted(self.events.values(), key=lambda e: e["id"], reverse=True)
            if (door == "All doors" or str(e["door_id"]) == door)
            and (decision == "All decisions" or e["decision"] == decision)
            and card.upper() in (e["card_uid"] or "")
        ]

    def _add(self, events: list[dict]) -> None:
        for event in events:
            self.events[event["id"]] = event
        self._show()

    def _show(self) -> None:
        events = self.visible_events()
        self.table.setRowCount(len(events))
        for row, event in enumerate(events):
            for column, value in enumerate(row_values(event)):
                self.table.setItem(row, column, QTableWidgetItem(value))

    def _load_older(self) -> None:
        oldest = min(self.events) if self.events else None
        self._add(self._api.events(before=oldest, limit=PAGE_SIZE))

    def _export(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "Export entry log", "entry_log.csv", "CSV (*.csv)"
        )
        if path:
            self.write_csv(path)

    def write_csv(self, path: str) -> None:
        with open(path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(COLUMNS)
            writer.writerows(row_values(e) for e in self.visible_events())
