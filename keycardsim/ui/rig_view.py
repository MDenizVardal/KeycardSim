"""Zoomable view of the drawn rig. Takes card drops anywhere on a door and clicks on the button."""

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import (
    QColor,
    QDragEnterEvent,
    QDragLeaveEvent,
    QDragMoveEvent,
    QDropEvent,
    QPainter,
    QResizeEvent,
    QShowEvent,
    QWheelEvent,
)
from PySide6.QtWidgets import QGraphicsScene, QGraphicsView

from keycardsim.model.rig import Rig, RigState
from keycardsim.ui.card_tray import UID_MIME
from keycardsim.ui.drawing import DOOR_KEY, Drawing

ZOOM_STEP = 1.15


class RigView(QGraphicsView):
    def __init__(self) -> None:
        super().__init__()
        self.setScene(QGraphicsScene(self))
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setBackgroundBrush(QColor("#ffffff"))
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setAcceptDrops(True)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self._shown = False
        self._user_zoomed = False
        self._rig: Rig | None = None
        self._drawing: Drawing | None = None

    def set_rig(self, rig: Rig) -> None:
        self._rig = rig
        scene = self.scene()
        scene.clear()
        state = rig.state()
        self._user_zoomed = False
        self._drawing = Drawing(scene, state, rig.click_button)
        self._drawing.show(state)
        scene.setSceneRect(scene.itemsBoundingRect().adjusted(-20, -20, 20, 20))
        self.fit()

    def show_state(self, state: RigState) -> None:
        self.drawing().show(state)

    def drawing(self) -> Drawing:
        if self._drawing is None:
            raise RuntimeError("set_rig() first")
        return self._drawing

    def fit(self) -> None:
        self.resetTransform()
        self.fitInView(self.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)

    def door_at(self, pos: QPoint) -> int | None:
        for item in self.items(pos):
            current = item
            while current is not None:
                door = current.data(DOOR_KEY)
                if door is not None:
                    return int(door)
                current = current.parentItem()
        return None

    def reader_point(self, door_id: int) -> QPoint:
        rect = self.drawing().units[door_id].reader.sceneBoundingRect()
        return self.mapFromScene(rect.center())

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        if not self._shown:
            self._shown = True
            self.fit()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if self._shown and not self._user_zoomed:
            self.fit()

    def wheelEvent(self, event: QWheelEvent) -> None:
        self._user_zoomed = True
        factor = ZOOM_STEP if event.angleDelta().y() > 0 else 1 / ZOOM_STEP
        self.scale(factor, factor)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasFormat(UID_MIME):
            event.acceptProposedAction()

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:
        """Accept only over a door, so the cursor shows where a card can go."""
        door_id = self.door_at(event.position().toPoint())
        self.drawing().highlight(door_id)
        if door_id is not None and event.mimeData().hasFormat(UID_MIME):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:
        self.drawing().highlight(None)

    def dropEvent(self, event: QDropEvent) -> None:
        self.drawing().highlight(None)
        door_id = self.door_at(event.position().toPoint())
        if door_id is None or self._rig is None or not event.mimeData().hasFormat(UID_MIME):
            event.ignore()
            return
        uid = bytes(event.mimeData().data(UID_MIME).data()).decode("ascii")
        self._rig.tap(uid, door_id)
        event.acceptProposedAction()
