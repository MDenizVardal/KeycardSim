"""The access rules and the controller that carries them out.

Every unlock decision, whether a card, the app or the emergency button triggered it, goes through
AccessController. It runs on the event loop thread only: reader and button threads hand over with
loop.call_soon_threadsafe.
"""

import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import database
from camera import Camera
from contract import AccessEventOut
from database import Card
from door_control import DoorControl
from sqlalchemy.engine import Engine

UNLOCK_SECONDS = 3.0
IGNORE_SAME_CARD_SECONDS = 2.0
DENY_LED_SECONDS = 2.0
EMERGENCY_SECONDS = 15.0
SNAPSHOT_KEEP_DAYS = 7

Publish = Callable[[dict], None]


@dataclass(frozen=True)
class Decision:
    unlock: bool
    reason: str
    snapshot: bool


def decide(card: Card | None, door_id: int, emergency: bool) -> Decision:
    """First match wins."""
    if emergency:
        return Decision(True, "emergency", False)
    if card is None:
        return Decision(False, "unknown_card", True)
    if not card.active:
        return Decision(False, "revoked", False)
    if card.role == "admin":
        return Decision(True, "admin", False)
    if card.door_id == door_id:
        return Decision(True, "granted", False)
    return Decision(False, "wrong_door", True)


class AccessController:
    def __init__(
        self,
        engine: Engine,
        doors: DoorControl,
        camera: Camera,
        publish: Publish,
        snapshot_dir: Path,
    ):
        self.emergency = False
        self._engine = engine
        self._doors = doors
        self._camera = camera
        self._publish = publish
        self._snapshot_dir = snapshot_dir
        self._last_seen: dict[tuple[int, str], float] = {}

    def on_scan(self, door_id: int, uid: str) -> None:
        now = time.monotonic()
        last = self._last_seen.get((door_id, uid))
        self._last_seen[(door_id, uid)] = now  # a card that stays on the reader keeps this fresh
        if last is not None and now - last < IGNORE_SAME_CARD_SECONDS:
            return
        with database.session(self._engine) as s:
            card = database.get_card(s, uid)
        decision = decide(card, door_id, self.emergency)
        if decision.unlock:
            self._doors.unlock(door_id, UNLOCK_SECONDS)
        else:
            self._doors.show_denied(door_id, DENY_LED_SECONDS)
        event = self._log(door_id, uid, decision.unlock, decision.reason)
        if decision.snapshot:
            self._take_snapshot(event)

    def manual_unlock(self, door_id: int, seconds: float, actor: str) -> None:
        self._doors.unlock(door_id, seconds)
        self._log(door_id, None, True, "manual")
        with database.session(self._engine) as s:
            database.add_system_event(s, "manual_unlock", actor)

    def set_emergency(self, active: bool, actor: str) -> None:
        self.emergency = active
        for door_id in database.DOOR_IDS:
            if active:
                self._doors.unlock(door_id, EMERGENCY_SECONDS)
            else:
                self._doors.lock(door_id)
        with database.session(self._engine) as s:
            database.add_system_event(s, "emergency_on" if active else "emergency_off", actor)
        self._publish({"type": "emergency_state", "active": active})

    def _log(
        self, door_id: int, uid: str | None, unlock: bool, reason: str
    ) -> database.AccessEvent:
        with database.session(self._engine) as s:
            event = database.add_access_event(
                s, door_id, uid, "unlock" if unlock else "deny", reason
            )
        self._publish(
            {"type": "access_event", "event": AccessEventOut.from_row(event).model_dump()}
        )
        return event

    def _take_snapshot(self, event: database.AccessEvent) -> None:
        assert event.id is not None
        path = self._snapshot_dir / f"{event.id}.jpg"
        path.write_bytes(self._camera.snapshot(event.door_id))
        with database.session(self._engine) as s:
            database.set_snapshot(s, event.id, str(path))
        self._publish({"type": "snapshot_ready", "event_id": event.id})
