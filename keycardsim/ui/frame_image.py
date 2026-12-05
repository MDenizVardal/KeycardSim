"""Draws a camera Frame as a picture: a person at a door with a timestamp overlay."""

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen

from keycardsim.model.records import Frame


def draw_frame(frame: Frame, time_text: str, width: int = 320, height: int = 240) -> QImage:
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(QColor("#1d2330"))
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    door = QRectF(width * 0.35, height * 0.18, width * 0.3, height * 0.82)
    painter.fillRect(door, QColor("#3a4254"))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#8a93a6"))
    head = width * 0.12
    painter.drawEllipse(QRectF(width * 0.44, height * 0.32, head, head))
    body = QRectF(width * 0.40, height * 0.32 + head * 1.1, width * 0.2, height * 0.45)
    painter.drawRoundedRect(body, 12, 12)
    painter.setPen(QColor("#f5f7fa"))
    painter.setFont(QFont("Consolas", max(7, height // 22)))
    top = QRectF(8, 6, width - 16, 20)
    painter.drawText(top, Qt.AlignmentFlag.AlignLeft, f"CAM  {frame.door_name}")
    painter.drawText(top, Qt.AlignmentFlag.AlignRight, time_text)
    bottom = QRectF(8, height - 26, width - 16, 20)
    painter.drawText(bottom, Qt.AlignmentFlag.AlignLeft, f"Card {frame.uid}")
    painter.setPen(QPen(QColor("#ff4545"), 2))
    painter.setBrush(QColor("#ff4545"))
    painter.drawEllipse(QRectF(width - 20, 32, 8, 8))
    painter.end()
    return image
