"""Backend and frontend together: the Pi server on fake hardware, the desktop app talking to it."""

import socket
import threading

import access
import httpx
import pytest
import uvicorn
from api_client import ApiClient, EventStream
from main import build
from window import MainWindow

KEY = "test-key"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Server:
    def __init__(self, data_dir, port: int):
        config = uvicorn.Config(build("fake", data_dir, KEY), port=port, log_level="warning")
        self._server = uvicorn.Server(config)
        self._thread = threading.Thread(target=self._server.run, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._server.should_exit = True
        self._thread.join(5)


@pytest.fixture
def url():
    return f"http://127.0.0.1:{free_port()}"


@pytest.fixture
def server(tmp_path, url, monkeypatch):
    monkeypatch.setattr(access, "UNLOCK_SECONDS", 1.0)
    monkeypatch.setattr(access, "IGNORE_SAME_CARD_SECONDS", 0.2)
    s = Server(tmp_path, int(url.rsplit(":", 1)[1]))
    s.start()
    yield s
    s.stop()


@pytest.fixture
def window(qtbot, url):
    stream = EventStream(url, KEY)
    w = MainWindow(ApiClient(url, KEY), stream)
    qtbot.addWidget(w)
    stream.start()
    return w


def connected(w: MainWindow) -> bool:
    return w.connection.text().startswith("● Connected")


def scan(url: str, door_id: int, uid: str) -> None:
    httpx.post(f"{url}/dev/scan", json={"door_id": door_id, "uid": uid}, headers={"X-API-Key": KEY})


def test_full_flow(server, window, url, qtbot, tmp_path):
    qtbot.waitUntil(lambda: connected(window), timeout=5000)

    # a new card is denied as unknown; its UID lands in the cards form, with a photo alert
    scan(url, 2, "04a1b2c3")
    qtbot.waitUntil(lambda: window.cards.uid.text() == "04A1B2C3")
    qtbot.waitUntil(
        lambda: window.security.photo.pixmap() and not window.security.photo.pixmap().isNull()
    )
    assert window.security.alerts.count() == 1

    # register it for door 1 from the form
    window.cards.label.setText("Room 101")
    window.cards._register()
    assert window.cards.table.rowCount() == 1

    # door 1 opens and the dashboard follows the relay, then shows it locked again
    scan(url, 1, "04A1B2C3")
    qtbot.waitUntil(lambda: window.dashboard.doors[1].state.text() == "UNLOCKED")
    qtbot.waitUntil(lambda: window.dashboard.doors[1].state.text() == "Locked", timeout=3000)

    # the entry log has both events, newest first, and filters by decision
    qtbot.waitUntil(lambda: window.logs.table.rowCount() == 2)
    assert window.logs.table.item(0, 4).text() == "granted"
    window.logs.decision.setCurrentText("deny")
    assert window.logs.table.rowCount() == 1
    csv_path = tmp_path / "log.csv"
    window.logs.write_csv(str(csv_path))
    assert csv_path.read_text().splitlines()[1].endswith("deny,unknown_card")

    # emergency from the app shows the banner; reset hides it
    window._api.set_emergency(True)
    qtbot.waitUntil(lambda: not window.banner.isHidden())
    window._api.set_emergency(False)
    qtbot.waitUntil(lambda: window.banner.isHidden())

    # deactivate the card from the cards page; the next scan is denied as revoked
    window.cards.table.selectRow(0)
    window.cards._change({"active": False})
    assert window.cards.table.item(0, 4).text() == "no"
    scan(url, 1, "04A1B2C3")
    qtbot.waitUntil(lambda: window.logs.table.rowCount() == 2)  # still filtered to deny
    assert window.logs.table.item(0, 4).text() == "revoked"


def test_app_started_before_the_pi_connects_when_it_comes_up(tmp_path, url, qtbot, window):
    qtbot.wait(1500)
    assert not connected(window)
    s = Server(tmp_path, int(url.rsplit(":", 1)[1]))
    s.start()
    try:
        qtbot.waitUntil(lambda: connected(window), timeout=8000)
    finally:
        s.stop()
