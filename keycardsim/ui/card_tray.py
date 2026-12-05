"""Cards to drag onto a door. Mirrors the app's card list, plus the unknown card."""

from collections.abc import Sequence

from PySide6.QtCore import QByteArray, QMimeData, Qt
from PySide6.QtWidgets import QAbstractItemView, QListWidget, QListWidgetItem

from keycardsim.model.records import Card
from keycardsim.model.store import UNKNOWN_UID

UID_MIME = "application/x-keycard-uid"


class CardTray(QListWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setDragEnabled(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragOnly)
        self.setToolTip("Drag a card onto a door to tap it on its reader")
        self._cards: list[Card] | None = None

    def set_cards(self, cards: list[Card]) -> None:
        if cards == self._cards:
            return
        self._cards = list(cards)
        self.clear()
        for card in cards:
            suffix = "" if card.active else " (revoked)"
            self._add(f"{card.label}{suffix} · {card.uid}", card.uid)
        self._add(f"Unknown card · {UNKNOWN_UID}", UNKNOWN_UID)

    def uids(self) -> list[str]:
        return [str(self.item(i).data(Qt.ItemDataRole.UserRole)) for i in range(self.count())]

    def mimeTypes(self) -> list[str]:
        return [UID_MIME]

    def mimeData(self, items: Sequence[QListWidgetItem]) -> QMimeData:
        mime = QMimeData()
        uid = str(items[0].data(Qt.ItemDataRole.UserRole))
        mime.setData(UID_MIME, QByteArray(uid.encode("ascii")))
        return mime

    def _add(self, text: str, uid: str) -> None:
        item = QListWidgetItem(text)
        item.setData(Qt.ItemDataRole.UserRole, uid)
        self.addItem(item)
