"""The whole Pi server on fake hardware: REST, WebSocket, rules, relays (mock GPIO pins)."""

import time

import access
import database
import pytest
import server
from fastapi.testclient import TestClient
from main import build
from starlette.websockets import WebSocketDisconnect

KEY = {"X-API-Key": "test-key"}
GUEST = "04A1B2C3"
ADMIN = "04AAAAAA"
STRANGER = "04FFFFFF"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(access, "UNLOCK_SECONDS", 0.3)
    monkeypatch.setattr(access, "IGNORE_SAME_CARD_SECONDS", 0.5)
    monkeypatch.setattr(access, "DENY_LED_SECONDS", 0.3)
    monkeypatch.setattr(access, "EMERGENCY_SECONDS", 0.6)
    with TestClient(build("fake", tmp_path, "test-key"), headers=KEY) as c:
        c.post(
            "/api/v1/cards",
            json={"uid": GUEST, "label": "Guest 101", "role": "guest", "door_id": 1},
        )
        c.post("/api/v1/cards", json={"uid": ADMIN, "label": "Manager", "role": "admin"})
        yield c


def scan(c, door_id, uid):
    assert c.post("/dev/scan", json={"door_id": door_id, "uid": uid}).status_code == 200


def events(c):
    return c.get("/api/v1/events").json()


def relay_is_on(c, door_id):
    # Active-low relay board: a mock pin that is low means the relay is energized.
    return c.app.state.services.doors._relays[door_id].pin.state == 0


def test_key_is_required(client):
    assert client.get("/api/v1/health").json() == {
        "status": "ok",
        "hardware": "fake",
        "emergency": False,
    }
    assert client.get("/api/v1/health", headers={"X-API-Key": "wrong"}).status_code == 401
    del client.headers["X-API-Key"]
    assert client.get("/api/v1/health").status_code == 401
    assert client.post("/dev/scan", json={"door_id": 1, "uid": GUEST}).status_code == 401


def test_relays_are_off_at_start(client):
    assert not relay_is_on(client, 1) and not relay_is_on(client, 2)


def test_guest_at_own_door(client):
    scan(client, 1, GUEST)
    assert relay_is_on(client, 1) and not relay_is_on(client, 2)
    assert [(e["decision"], e["reason"], e["door_id"]) for e in events(client)] == [
        ("unlock", "granted", 1)
    ]
    time.sleep(0.45)
    assert not relay_is_on(client, 1)


def test_guest_at_other_door_is_denied_with_photo(client):
    scan(client, 2, GUEST)
    assert not relay_is_on(client, 2)
    (event,) = events(client)
    assert (event["decision"], event["reason"], event["has_snapshot"]) == (
        "deny",
        "wrong_door",
        True,
    )
    photo = client.get(f"/api/v1/events/{event['id']}/snapshot")
    assert photo.status_code == 200 and photo.headers["content-type"] == "image/jpeg"
    assert photo.content[:2] == b"\xff\xd8"


def test_unknown_card_is_denied_with_photo(client):
    scan(client, 1, STRANGER)
    (event,) = events(client)
    assert (event["reason"], event["has_snapshot"], event["card_uid"]) == (
        "unknown_card",
        True,
        STRANGER,
    )


def test_admin_opens_both_doors(client):
    scan(client, 1, ADMIN)
    scan(client, 2, ADMIN)
    assert relay_is_on(client, 1) and relay_is_on(client, 2)
    assert {e["reason"] for e in events(client)} == {"admin"}


def test_revoked_card(client):
    assert client.patch(f"/api/v1/cards/{GUEST}", json={"active": False}).json()["active"] is False
    scan(client, 1, GUEST)
    assert events(client)[0]["reason"] == "revoked"
    assert not relay_is_on(client, 1)


def test_held_card_makes_one_event(client):
    for _ in range(8):
        scan(client, 1, GUEST)
        time.sleep(0.1)  # 0.8 s on the reader, longer than the 0.5 s repeat window
    assert len(events(client)) == 1
    time.sleep(0.6)  # card taken away, then presented again
    scan(client, 1, GUEST)
    assert len(events(client)) == 2


def test_two_readers_at_once(client):
    scan(client, 1, GUEST)
    scan(client, 2, ADMIN)
    assert {(e["door_id"], e["reason"]) for e in events(client)} == {(1, "granted"), (2, "admin")}


def test_manual_unlock(client):
    assert client.post("/api/v1/doors/2/unlock", json={"seconds": 0.3}).status_code == 200
    assert relay_is_on(client, 2)
    assert events(client)[0]["reason"] == "manual"
    assert client.post("/api/v1/doors/2/unlock", json={"seconds": 11}).status_code == 422
    assert client.post("/api/v1/doors/3/unlock", json={}).status_code == 422


def test_emergency(client):
    client.post("/api/v1/emergency", json={"active": True})
    assert relay_is_on(client, 1) and relay_is_on(client, 2)
    assert client.get("/api/v1/health").json()["emergency"] is True
    time.sleep(0.8)  # the emergency window ends, the locks de-energize, emergency stays on
    assert not relay_is_on(client, 1)
    scan(client, 1, STRANGER)  # any scan unlocks until reset
    assert relay_is_on(client, 1) and events(client)[0]["reason"] == "emergency"
    client.post("/api/v1/emergency", json={"active": False})
    assert not relay_is_on(client, 1)
    scan(client, 2, STRANGER)
    assert events(client)[0]["reason"] == "unknown_card"


def test_emergency_button(client):
    pin = client.app.state.services.doors._button.pin
    pin.drive_low()  # pressed
    time.sleep(0.2)
    assert client.get("/api/v1/health").json()["emergency"] is True
    assert relay_is_on(client, 1) and relay_is_on(client, 2)


def test_cards_api(client):
    assert (
        client.post("/api/v1/cards", json={"uid": GUEST, "label": "x", "role": "admin"}).status_code
        == 422
    )
    assert (
        client.post("/api/v1/cards", json={"uid": "zz", "label": "x", "role": "admin"}).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/cards", json={"uid": "04bbbbbb", "label": "x", "role": "guest"}
        ).status_code
        == 422
    )
    assert client.patch("/api/v1/cards/04000000", json={"active": False}).status_code == 404
    moved = client.patch(f"/api/v1/cards/{GUEST}", json={"door_id": 2}).json()
    assert moved["door_id"] == 2
    assert {c["uid"] for c in client.get("/api/v1/cards").json()} == {GUEST, ADMIN}


def test_events_are_paged_newest_first(client):
    for i in range(5):
        client.post("/api/v1/doors/1/unlock", json={"seconds": 0.1})
    page = client.get("/api/v1/events", params={"limit": 2}).json()
    assert [e["id"] for e in page] == [5, 4]
    older = client.get("/api/v1/events", params={"before": 4, "limit": 10}).json()
    assert [e["id"] for e in older] == [3, 2, 1]


def test_websocket_pushes_unlock(client):
    with client.websocket_connect("/ws") as ws:
        scan(client, 1, GUEST)
        assert [ws.receive_json()["type"] for _ in range(2)] == ["door_state", "access_event"]


def test_websocket_pushes_denial_then_photo(client):
    with client.websocket_connect("/ws") as ws:
        scan(client, 2, GUEST)
        first, second = ws.receive_json(), ws.receive_json()
    assert first["type"] == "access_event" and first["event"]["reason"] == "wrong_door"
    assert second == {"type": "snapshot_ready", "event_id": first["event"]["id"]}


def test_websocket_heartbeat(client, monkeypatch):
    monkeypatch.setattr(server, "HEARTBEAT_SECONDS", 0.1)
    with client.websocket_connect("/ws") as ws:
        assert ws.receive_json()["type"] == "heartbeat"


def test_websocket_rejects_bad_key(client):
    with (
        pytest.raises(WebSocketDisconnect),
        client.websocket_connect("/ws", headers={"X-API-Key": "wrong"}),
    ):
        pass


def test_old_snapshots_are_deleted(client):
    scan(client, 1, STRANGER)
    (event,) = events(client)
    sv = client.app.state.services
    with database.session(sv.engine) as s:
        row = database.get_event(s, event["id"])
        row.ts -= 8 * 86400
        s.add(row)
        s.commit()
        assert database.delete_old_snapshots(s, access.SNAPSHOT_KEEP_DAYS) == 1
    assert client.get(f"/api/v1/events/{event['id']}/snapshot").status_code == 404
