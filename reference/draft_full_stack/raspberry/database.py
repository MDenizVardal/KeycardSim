"""SQLite tables and queries. Timestamps are Unix seconds (UTC)."""

import time
from pathlib import Path

from sqlalchemy.engine import Engine
from sqlmodel import Field, Session, SQLModel, col, create_engine, select

DOOR_IDS = (1, 2)


class InvalidCard(Exception):
    pass


class CardNotFound(Exception):
    pass


class Door(SQLModel, table=True):
    id: int = Field(primary_key=True)
    name: str


class Card(SQLModel, table=True):
    uid: str = Field(primary_key=True)
    label: str
    role: str  # guest or admin
    door_id: int | None = Field(default=None, foreign_key="door.id")  # empty for admin
    active: bool = True


class AccessEvent(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    ts: float
    door_id: int
    card_uid: str | None = None
    decision: str  # unlock or deny
    reason: str  # granted, admin, emergency, manual, unknown_card, revoked, wrong_door
    snapshot_path: str | None = None


class SystemEvent(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    ts: float
    kind: str  # startup, emergency_on, emergency_off, manual_unlock
    actor: str


def open_database(path: Path) -> Engine:
    engine = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    with session(engine) as s:
        if not s.exec(select(Door)).first():
            s.add_all(Door(id=i, name=f"Door {i}") for i in DOOR_IDS)
            s.commit()
    return engine


def session(engine: Engine) -> Session:
    return Session(engine, expire_on_commit=False)


def list_doors(s: Session) -> list[Door]:
    return list(s.exec(select(Door).order_by(col(Door.id))))


# ---- cards ----


def check_card(role: str, door_id: int | None) -> None:
    if role == "guest" and door_id not in DOOR_IDS:
        raise InvalidCard("a guest card needs door_id 1 or 2")
    if role == "admin" and door_id is not None:
        raise InvalidCard("an admin card has no door_id")


def get_card(s: Session, uid: str) -> Card | None:
    return s.get(Card, uid)


def list_cards(s: Session) -> list[Card]:
    return list(s.exec(select(Card).order_by(Card.label)))


def add_card(s: Session, uid: str, label: str, role: str, door_id: int | None) -> Card:
    if s.get(Card, uid):
        raise InvalidCard(f"card {uid} is already registered")
    check_card(role, door_id)
    card = Card(uid=uid, label=label, role=role, door_id=door_id)
    s.add(card)
    s.commit()
    return card


def update_card(s: Session, uid: str, changes: dict) -> Card:
    card = s.get(Card, uid)
    if card is None:
        raise CardNotFound(f"card {uid} not found")
    for field, value in changes.items():
        setattr(card, field, value)
    check_card(card.role, card.door_id)
    s.add(card)
    s.commit()
    return card


# ---- events ----


def add_access_event(
    s: Session, door_id: int, card_uid: str | None, decision: str, reason: str
) -> AccessEvent:
    event = AccessEvent(
        ts=time.time(), door_id=door_id, card_uid=card_uid, decision=decision, reason=reason
    )
    s.add(event)
    s.commit()
    return event


def set_snapshot(s: Session, event_id: int, path: str) -> None:
    event = s.get(AccessEvent, event_id)
    assert event is not None
    event.snapshot_path = path
    s.add(event)
    s.commit()


def get_event(s: Session, event_id: int) -> AccessEvent | None:
    return s.get(AccessEvent, event_id)


def list_events(s: Session, before: int | None, limit: int) -> list[AccessEvent]:
    query = select(AccessEvent).order_by(col(AccessEvent.id).desc()).limit(limit)
    if before is not None:
        query = query.where(col(AccessEvent.id) < before)
    return list(s.exec(query))


def add_system_event(s: Session, kind: str, actor: str) -> None:
    s.add(SystemEvent(ts=time.time(), kind=kind, actor=actor))
    s.commit()


def delete_old_snapshots(s: Session, days: float) -> int:
    cutoff = time.time() - days * 86400
    old = s.exec(
        select(AccessEvent).where(
            col(AccessEvent.snapshot_path).is_not(None), AccessEvent.ts < cutoff
        )
    )
    count = 0
    for event in old:
        assert event.snapshot_path is not None
        Path(event.snapshot_path).unlink(missing_ok=True)
        event.snapshot_path = None
        s.add(event)
        count += 1
    s.commit()
    return count
