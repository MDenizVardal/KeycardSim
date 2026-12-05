"""python -m keycardsim [--rooms N]: start the simulator."""

import argparse
import sys

from PySide6.QtWidgets import QApplication

from keycardsim.ui.main_window import MainWindow
from keycardsim.ui.theme import light_palette


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="keycardsim", description="Smart Hotel Key Card simulator"
    )
    parser.add_argument("--rooms", type=int, default=2, help="rooms to start with (default 2)")
    args = parser.parse_args(argv)
    if args.rooms < 1:
        parser.error("--rooms must be at least 1")
    return args


def main() -> int:
    args = parse_args(sys.argv[1:])
    app = QApplication(sys.argv[:1])
    app.setStyle("Fusion")
    app.setPalette(light_palette())
    window = MainWindow(args.rooms)
    window.showMaximized()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
