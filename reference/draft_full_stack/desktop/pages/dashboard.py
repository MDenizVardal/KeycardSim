"""Both doors: their state and a manual unlock button."""

from api_client import ApiClient
from PySide6.QtWidgets import QGroupBox, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

MANUAL_UNLOCK_SECONDS = 3.0


class DoorBox(QGroupBox):
    def __init__(self, api: ApiClient, door_id: int):
        super().__init__(f"Door {door_id}")
        self._api = api
        self._door_id = door_id
        self.state = QLabel()
        self.state.setObjectName("doorState")
        unlock = QPushButton(f"Unlock for {MANUAL_UNLOCK_SECONDS:.0f} s")
        unlock.clicked.connect(lambda: self._api.unlock(self._door_id, MANUAL_UNLOCK_SECONDS))
        layout = QVBoxLayout(self)
        layout.addWidget(self.state)
        layout.addWidget(unlock)
        self.show_state(False)

    def show_state(self, unlocked: bool) -> None:
        self.state.setText("UNLOCKED" if unlocked else "Locked")
        self.state.setProperty("unlocked", unlocked)
        self.state.style().polish(self.state)


class DashboardPage(QWidget):
    def __init__(self, api: ApiClient):
        super().__init__()
        self._api = api
        self.doors = {1: DoorBox(api, 1), 2: DoorBox(api, 2)}
        layout = QHBoxLayout(self)
        for box in self.doors.values():
            layout.addWidget(box)

    def refresh(self) -> None:
        for door in self._api.doors():
            self.doors[door["id"]].setTitle(door["name"])
            self.doors[door["id"]].show_state(door["unlocked"])

    def handle(self, message: dict) -> None:
        if message["type"] == "door_state":
            self.doors[message["door_id"]].show_state(message["unlocked"])
