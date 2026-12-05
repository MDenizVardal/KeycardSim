"""Alerts for denied attempts with the photo, and the emergency trigger and reset."""

from datetime import datetime

from api_client import ApiClient
from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

ID_ROLE = Qt.ItemDataRole.UserRole
HAS_PHOTO_ROLE = Qt.ItemDataRole.UserRole + 1


def alert_text(event: dict) -> str:
    time = datetime.fromtimestamp(event["ts"]).strftime("%H:%M:%S")
    return f"{time}  Door {event['door_id']}  {event['reason']}  {event['card_uid']}"


class SecurityPage(QWidget):
    def __init__(self, api: ApiClient):
        super().__init__()
        self._api = api

        self.emergency_state = QLabel()
        trigger = QPushButton("Trigger emergency")
        trigger.clicked.connect(lambda: self._confirm_emergency(True))
        reset = QPushButton("Reset emergency")
        reset.clicked.connect(lambda: self._confirm_emergency(False))
        emergency = QGroupBox("Emergency")
        row = QHBoxLayout(emergency)
        row.addWidget(self.emergency_state)
        row.addStretch()
        row.addWidget(trigger)
        row.addWidget(reset)

        self.alerts = QListWidget()
        self.alerts.currentItemChanged.connect(lambda item, _: self._show_photo(item))
        self.photo = QLabel("Select an alert to see the photo")
        self.photo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.photo.setMinimumSize(320, 240)
        alerts = QGroupBox("Denied attempts")
        split = QHBoxLayout(alerts)
        split.addWidget(self.alerts, 1)
        split.addWidget(self.photo, 1)

        layout = QVBoxLayout(self)
        layout.addWidget(emergency)
        layout.addWidget(alerts)
        self.show_emergency(False)

    def refresh(self) -> None:
        self.show_emergency(self._api.health()["emergency"])
        self.alerts.clear()
        for event in self._api.events(limit=200):
            if event["decision"] == "deny":
                self.alerts.addItem(self._item(event))
        if self.alerts.count():
            self.alerts.setCurrentRow(0)

    def handle(self, message: dict) -> None:
        if message["type"] == "access_event" and message["event"]["decision"] == "deny":
            self.alerts.insertItem(0, self._item(message["event"]))
            self.alerts.setCurrentRow(0)  # the newest alert is shown; its photo follows
        elif message["type"] == "snapshot_ready":
            for row in range(self.alerts.count()):
                item = self.alerts.item(row)
                if item.data(ID_ROLE) == message["event_id"]:
                    item.setData(HAS_PHOTO_ROLE, True)
                    if item is self.alerts.currentItem():
                        self._show_photo(item)
        elif message["type"] == "emergency_state":
            self.show_emergency(message["active"])

    def show_emergency(self, active: bool) -> None:
        self.emergency_state.setText("ACTIVE: any card opens any door" if active else "Off")

    def _item(self, event: dict) -> QListWidgetItem:
        item = QListWidgetItem(alert_text(event))
        item.setData(ID_ROLE, event["id"])
        item.setData(HAS_PHOTO_ROLE, event["has_snapshot"])
        return item

    def _show_photo(self, item: QListWidgetItem | None) -> None:
        if item is None:
            return
        if not item.data(HAS_PHOTO_ROLE):
            self.photo.setText("No photo for this attempt (yet)")
            return
        pixmap = QPixmap()
        pixmap.loadFromData(self._api.snapshot(item.data(ID_ROLE)))
        self.photo.setPixmap(pixmap.scaled(self.photo.size(), Qt.AspectRatioMode.KeepAspectRatio))

    def _confirm_emergency(self, active: bool) -> None:
        question = (
            "Unlock both doors now? Any card will open any door until you reset."
            if active
            else "Reset the emergency and lock both doors?"
        )
        answer = QMessageBox.question(self, "Emergency", question)
        if answer == QMessageBox.StandardButton.Yes:
            self._api.set_emergency(active)
