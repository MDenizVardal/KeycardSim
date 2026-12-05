"""Talks to the Pi: ApiClient for REST commands, EventStream for live WebSocket events."""

import json
import time
from typing import Any

import httpx
from PySide6.QtCore import QObject, QTimer, QUrl, Signal
from PySide6.QtNetwork import QAbstractSocket, QNetworkRequest
from PySide6.QtWebSockets import QWebSocket

TIMEOUT_SECONDS = 3.0
MAX_RETRY_SECONDS = 15
STALE_SECONDS = 15.0  # the Pi sends a heartbeat every 5 s


class ApiError(Exception):
    pass


class ApiClient:
    def __init__(self, base_url: str, api_key: str):
        self._http = httpx.Client(
            base_url=base_url.rstrip("/") + "/api/v1",
            headers={"X-API-Key": api_key},
            timeout=TIMEOUT_SECONDS,
        )

    def _send(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        response = self._http.request(method, path, **kwargs)
        if response.is_error:
            raise ApiError(f"{method} {path} failed ({response.status_code}): {response.text}")
        return response

    def health(self) -> dict:
        return self._send("GET", "/health").json()

    def doors(self) -> list[dict]:
        return self._send("GET", "/doors").json()

    def unlock(self, door_id: int, seconds: float) -> None:
        self._send("POST", f"/doors/{door_id}/unlock", json={"seconds": seconds})

    def cards(self) -> list[dict]:
        return self._send("GET", "/cards").json()

    def add_card(self, uid: str, label: str, role: str, door_id: int | None) -> dict:
        body = {"uid": uid, "label": label, "role": role, "door_id": door_id}
        return self._send("POST", "/cards", json=body).json()

    def update_card(self, uid: str, changes: dict) -> dict:
        return self._send("PATCH", f"/cards/{uid}", json=changes).json()

    def events(self, before: int | None = None, limit: int = 200) -> list[dict]:
        params: dict[str, int] = {"limit": limit}
        if before is not None:
            params["before"] = before
        return self._send("GET", "/events", params=params).json()

    def snapshot(self, event_id: int) -> bytes:
        return self._send("GET", f"/events/{event_id}/snapshot").content

    def set_emergency(self, active: bool) -> None:
        self._send("POST", "/emergency", json={"active": active})


class EventStream(QObject):
    """One WebSocket to the Pi. Reconnects with backoff; `connected` tells pages to backfill."""

    message = Signal(dict)
    connected = Signal()
    disconnected = Signal()

    def __init__(self, base_url: str, api_key: str):
        super().__init__()
        self._url = QUrl(base_url.rstrip("/").replace("http", "ws", 1) + "/ws")
        self._api_key = api_key
        self._delay = 1
        self._last_message = 0.0
        self._ws = QWebSocket()
        self._ws.connected.connect(self._on_connected)
        self._ws.stateChanged.connect(self._on_state)
        self._ws.textMessageReceived.connect(self._on_text)
        self._retry = QTimer(self, singleShot=True)
        self._retry.timeout.connect(self._open)
        self._watchdog = QTimer(self, interval=5000)
        self._watchdog.timeout.connect(self._check_alive)

    def start(self) -> None:
        self._open()

    def _open(self) -> None:
        request = QNetworkRequest(self._url)
        request.setRawHeader(b"X-API-Key", self._api_key.encode())
        self._ws.open(request)

    def _on_connected(self) -> None:
        self._delay = 1
        self._last_message = time.monotonic()
        self._watchdog.start()
        self.connected.emit()

    def _on_state(self, state: QAbstractSocket.SocketState) -> None:
        if state != QAbstractSocket.SocketState.UnconnectedState:
            return
        self._watchdog.stop()
        self.disconnected.emit()
        self._retry.start(self._delay * 1000)
        self._delay = min(self._delay * 2, MAX_RETRY_SECONDS)

    def _on_text(self, text: str) -> None:
        self._last_message = time.monotonic()
        self.message.emit(json.loads(text))

    def _check_alive(self) -> None:
        if time.monotonic() - self._last_message > STALE_SECONDS:
            self._ws.abort()  # half-open connection: drop it so the retry starts
