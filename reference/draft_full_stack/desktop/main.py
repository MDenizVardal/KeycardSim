"""Starts the security desk app: python main.py

Environment:
  SMARTDOOR_URL       the Pi server, for example http://<pi-address>:8000
  SMARTDOOR_API_KEY   the same key the Pi uses
"""

import os
import sys
import traceback
from types import TracebackType

from api_client import ApiClient, EventStream
from PySide6.QtWidgets import QApplication, QMessageBox
from window import MainWindow


def show_error(kind: type[BaseException], error: BaseException, tb: TracebackType | None) -> None:
    """Every failed action ends here: printed in full, shown to the user in one line."""
    traceback.print_exception(kind, error, tb)
    QMessageBox.critical(None, "Error", str(error) or kind.__name__)


def main() -> None:
    missing = [name for name in ("SMARTDOOR_URL", "SMARTDOOR_API_KEY") if not os.environ.get(name)]
    if missing:
        raise SystemExit(f"Set {' and '.join(missing)} first (see README.md).")
    url, key = os.environ["SMARTDOOR_URL"], os.environ["SMARTDOOR_API_KEY"]

    app = QApplication(sys.argv)
    sys.excepthook = show_error
    stream = EventStream(url, key)
    window = MainWindow(ApiClient(url, key), stream)
    window.show()
    stream.start()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
