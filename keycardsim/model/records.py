"""Plain records shared by the store, the rules and the Pi program."""

from dataclasses import dataclass
from enum import StrEnum


class Role(StrEnum):
    GUEST = "guest"
    ADMIN = "admin"


class Decision(StrEnum):
    UNLOCK = "unlock"
    DENY = "deny"


class Reason(StrEnum):
    EMERGENCY = "emergency"
    UNKNOWN_CARD = "unknown_card"
    REVOKED = "revoked"
    ADMIN = "admin"
    GRANTED = "granted"
    WRONG_DOOR = "wrong_door"


@dataclass(frozen=True)
class Door:
    id: int
    name: str


@dataclass(frozen=True)
class Card:
    uid: str
    label: str
    role: Role
    door_id: int | None
    active: bool


@dataclass(frozen=True)
class Frame:
    """One camera photo, kept as data; the UI draws it."""

    door_name: str
    time: float
    uid: str


@dataclass(frozen=True)
class Verdict:
    decision: Decision
    reason: Reason
    photo: bool


@dataclass(frozen=True)
class LogEntry:
    id: int
    time: float
    door_id: int
    uid: str
    decision: Decision
    reason: Reason
    frame: Frame | None


@dataclass(frozen=True)
class EmergencyEvent:
    time: float
    active: bool
    actor: str
