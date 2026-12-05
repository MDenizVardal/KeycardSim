"""The main window: connection indicator, emergency banner and the four pages."""

from api_client import ApiClient, EventStream
from pages.access_logs import AccessLogsPage
from pages.cards import CardsPage
from pages.dashboard import DashboardPage
from pages.security import SecurityPage
from PySide6.QtWidgets import QHBoxLayout, QLabel, QMainWindow, QTabWidget, QVBoxLayout, QWidget

STYLE = """
QLabel#banner { background: #c62828; color: white; font-weight: bold; padding: 10px; }
QLabel#connection[online="true"] { color: #2e7d32; font-weight: bold; }
QLabel#connection[online="false"] { color: #c62828; font-weight: bold; }
QLabel#doorState { font-size: 28px; padding: 16px; }
QLabel#doorState[unlocked="true"] { color: #2e7d32; font-weight: bold; }
"""


class MainWindow(QMainWindow):
    def __init__(self, api: ApiClient, stream: EventStream):
        super().__init__()
        self._api = api
        stream.setParent(self)  # the stream lives and dies with the window
        self.setWindowTitle("Smart Hotel Key Card: Security Desk")
        self.resize(1000, 650)
        self.setStyleSheet(STYLE)

        self.connection = QLabel()
        self.connection.setObjectName("connection")
        self.banner = QLabel(
            "EMERGENCY ACTIVE: any card opens any door. Reset it on the Security tab."
        )
        self.banner.setObjectName("banner")
        self.banner.hide()

        self.dashboard = DashboardPage(api)
        self.cards = CardsPage(api)
        self.logs = AccessLogsPage(api)
        self.security = SecurityPage(api)
        self.pages = [self.dashboard, self.cards, self.logs, self.security]
        self.tabs = QTabWidget()
        self.tabs.addTab(self.dashboard, "Dashboard")
        self.tabs.addTab(self.cards, "Cards")
        self.tabs.addTab(self.logs, "Access log")
        self.tabs.addTab(self.security, "Security")

        top = QHBoxLayout()
        top.addStretch()
        top.addWidget(self.connection)
        central = QWidget()
        layout = QVBoxLayout(central)
        layout.addLayout(top)
        layout.addWidget(self.banner)
        layout.addWidget(self.tabs)
        self.setCentralWidget(central)

        stream.message.connect(self._on_message)
        stream.connected.connect(self._on_connected)
        stream.disconnected.connect(self._on_disconnected)
        self._show_connection(False)

    def _on_connected(self) -> None:
        self._show_connection(True)
        self.banner.setVisible(self._api.health()["emergency"])
        for page in self.pages:
            page.refresh()  # also backfills whatever happened while disconnected

    def _on_disconnected(self) -> None:
        self._show_connection(False)

    def _on_message(self, message: dict) -> None:
        if message["type"] == "emergency_state":
            self.banner.setVisible(message["active"])
        for page in self.pages:
            page.handle(message)

    def _show_connection(self, online: bool) -> None:
        self.connection.setText("● Connected to the Pi" if online else "● Not connected, retrying")
        self.connection.setProperty("online", online)
        self.connection.style().polish(self.connection)
