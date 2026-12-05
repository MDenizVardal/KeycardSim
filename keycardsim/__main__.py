"""python -m keycardsim [--rooms N]: start the simulator."""

import argparse
import sys

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

from keycardsim.ui.main_window import MainWindow

PALETTE = {
    QPalette.ColorRole.Window: "#161b22",
    QPalette.ColorRole.WindowText: "#e8ecf2",
    QPalette.ColorRole.Base: "#0f1318",
    QPalette.ColorRole.AlternateBase: "#1b2029",
    QPalette.ColorRole.Text: "#e8ecf2",
    QPalette.ColorRole.Button: "#232a35",
    QPalette.ColorRole.ButtonText: "#e8ecf2",
    QPalette.ColorRole.Highlight: "#1e4fa3",
    QPalette.ColorRole.HighlightedText: "#ffffff",
    QPalette.ColorRole.ToolTipBase: "#232a35",
    QPalette.ColorRole.ToolTipText: "#e8ecf2",
    QPalette.ColorRole.PlaceholderText: "#7d8696",
}


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="keycardsim", description="Smart Hotel Key Card simulator"
    )
    parser.add_argument("--rooms", type=int, default=2, help="rooms to start with (default 2)")
    args = parser.parse_args(argv)
    if args.rooms < 1:
        parser.error("--rooms must be at least 1")
    return args


def dark_palette() -> QPalette:
    palette = QPalette()
    for role, color in PALETTE.items():
        palette.setColor(role, QColor(color))
    return palette


def main() -> int:
    args = parse_args(sys.argv[1:])
    app = QApplication(sys.argv[:1])
    app.setStyle("Fusion")
    app.setPalette(dark_palette())
    window = MainWindow(args.rooms)
    window.resize(1600, 950)
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
