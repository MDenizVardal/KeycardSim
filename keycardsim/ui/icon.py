"""App icon drawn with Qt: a key card in front of a lock. Run as a module to write the .ico."""

import sys

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QIcon, QImage, QPainter, QPen, QPixmap


def icon_image(size: int = 256) -> QImage:
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    s = size / 256
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(QColor("#e8ecf2"), 18 * s))
    painter.drawArc(QRectF(78 * s, 24 * s, 100 * s, 110 * s), 0, 180 * 16)  # shackle
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#3ddc84"))
    painter.drawRoundedRect(QRectF(56 * s, 78 * s, 144 * s, 118 * s), 18 * s, 18 * s)
    painter.setBrush(QColor("#1e4fa3"))
    painter.drawRoundedRect(QRectF(20 * s, 132 * s, 156 * s, 100 * s), 14 * s, 14 * s)
    painter.setBrush(QColor("#ffd84d"))
    painter.drawRoundedRect(QRectF(40 * s, 162 * s, 40 * s, 30 * s), 5 * s, 5 * s)  # chip
    painter.end()
    return image


def make_icon() -> QIcon:
    return QIcon(QPixmap.fromImage(icon_image()))


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: python -m keycardsim.ui.icon <path.ico>")
        return 2
    _app = QGuiApplication(argv[:1])  # Qt painting needs an application object
    if not icon_image().save(argv[1], "ICO"):  # type: ignore[call-overload]  # stub wants bytes, runtime str
        print(f"could not write {argv[1]}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
