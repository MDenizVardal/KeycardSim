"""The API contract: request, response and WebSocket payload shapes.

REST lives under /api/v1 with the key in the X-API-Key header. The WebSocket at /ws sends
JSON objects discriminated on "type":
  access_event     {"type", "event": AccessEventOut}
  door_state       {"type", "door_id", "unlocked"}
  emergency_state  {"type", "active"}
  snapshot_ready   {"type", "event_id"}
  heartbeat        {"type", "ts"}
A change here needs all four team members to agree.
"""

import re
from typing import Annotated, Literal

from database import AccessEvent
from pydantic import AfterValidator, BaseModel, ConfigDict, Field


def _uid(value: str) -> str:
    value = value.upper()
    if not re.fullmatch(r"[0-9A-F]{8}", value):
        raise ValueError("uid must be 8 hex characters (a 4-byte card UID)")
    return value


Uid = Annotated[str, AfterValidator(_uid)]
Role = Literal["guest", "admin"]
DoorId = Annotated[int, Field(ge=1, le=2)]


class HealthOut(BaseModel):
    status: Literal["ok"]
    hardware: Literal["real", "fake"]
    emergency: bool


class DoorOut(BaseModel):
    id: int
    name: str
    unlocked: bool


class UnlockIn(BaseModel):
    seconds: float = Field(default=3.0, gt=0, le=10)


class CardIn(BaseModel):
    uid: Uid
    label: str = Field(min_length=1)
    role: Role
    door_id: DoorId | None = None


class CardPatch(BaseModel):
    role: Role | None = None
    door_id: DoorId | None = None
    active: bool | None = None


class CardOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    uid: str
    label: str
    role: Role
    door_id: int | None
    active: bool


class AccessEventOut(BaseModel):
    id: int
    ts: float
    door_id: int
    card_uid: str | None
    decision: Literal["unlock", "deny"]
    reason: str
    has_snapshot: bool

    @classmethod
    def from_row(cls, row: AccessEvent) -> "AccessEventOut":
        assert row.id is not None
        return cls(
            id=row.id,
            ts=row.ts,
            door_id=row.door_id,
            card_uid=row.card_uid,
            decision=row.decision,  # type: ignore[arg-type]
            reason=row.reason,
            has_snapshot=row.snapshot_path is not None,
        )


class EmergencyIn(BaseModel):
    active: bool


class ScanIn(BaseModel):
    """Fake hardware only: pretend a card was held on a reader."""

    door_id: DoorId
    uid: Uid
