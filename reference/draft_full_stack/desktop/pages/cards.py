"""Register cards, assign a door, deactivate.

To learn a new card's UID, hold it on any reader: it is denied as unknown and its UID
appears in the form here.
"""

from api_client import ApiClient
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

COLUMNS = ["UID", "Label", "Role", "Door", "Active"]


class CardsPage(QWidget):
    def __init__(self, api: ApiClient):
        super().__init__()
        self._api = api

        self.uid = QLineEdit(
            placeholderText="Hold a new card on a reader, or type 8 hex characters"
        )
        self.label = QLineEdit(placeholderText="For example: Room 101, Anna")
        self.role = QComboBox()
        self.role.addItems(["guest", "admin"])
        self.door = QComboBox()
        self.door.addItems(["1", "2"])
        self.role.currentTextChanged.connect(lambda role: self.door.setEnabled(role == "guest"))
        register = QPushButton("Register card")
        register.clicked.connect(self._register)
        form = QFormLayout()
        form.addRow("Card UID", self.uid)
        form.addRow("Label", self.label)
        form.addRow("Role", self.role)
        form.addRow("Door", self.door)
        form.addRow("", register)

        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setStretchLastSection(True)

        self.move_to = QComboBox()
        self.move_to.addItems(["1", "2"])
        move = QPushButton("Move guest to door")
        move.clicked.connect(lambda: self._change({"door_id": int(self.move_to.currentText())}))
        deactivate = QPushButton("Deactivate")
        deactivate.clicked.connect(lambda: self._change({"active": False}))
        activate = QPushButton("Reactivate")
        activate.clicked.connect(lambda: self._change({"active": True}))
        actions = QHBoxLayout()
        actions.addWidget(QLabel("Selected card:"))
        actions.addWidget(self.move_to)
        actions.addWidget(move)
        actions.addStretch()
        actions.addWidget(deactivate)
        actions.addWidget(activate)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.table)
        layout.addLayout(actions)

    def refresh(self) -> None:
        cards = self._api.cards()
        self.table.setRowCount(len(cards))
        for row, card in enumerate(cards):
            values = [
                card["uid"],
                card["label"],
                card["role"],
                "any" if card["door_id"] is None else str(card["door_id"]),
                "yes" if card["active"] else "no",
            ]
            for column, value in enumerate(values):
                self.table.setItem(row, column, QTableWidgetItem(value))

    def handle(self, message: dict) -> None:
        if message["type"] == "access_event" and message["event"]["reason"] == "unknown_card":
            self.uid.setText(message["event"]["card_uid"])

    def _register(self) -> None:
        role = self.role.currentText()
        door_id = int(self.door.currentText()) if role == "guest" else None
        self._api.add_card(self.uid.text().strip(), self.label.text().strip(), role, door_id)
        self.uid.clear()
        self.label.clear()
        self.refresh()

    def _change(self, changes: dict) -> None:
        row = self.table.currentRow()
        if row < 0:
            raise ValueError("Select a card in the table first.")
        self._api.update_card(self.table.item(row, 0).text(), changes)
        self.refresh()
