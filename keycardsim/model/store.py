"""Doors, cards and the access log, in memory. Rebuilt on Reset (spec §3.6)."""

import re
from dataclasses import replace

from keycardsim.model.records import (
    Card,
    Door,
    EmergencyEvent,
    Frame,
    LogEntry,
    Role,
    Verdict,
)

UNKNOWN_UID = "DEADBEEF"
_UID = re.compile(r"[0-9A-F]{8}")


def normalize_uid(uid: str) -> str:
    value = uid.strip().upper()
    if not _UID.fullmatch(value):
        raise ValueError(f"a card UID is 8 hex digits, got {uid!r}")
    return value


def default_door_name(door_id: int) -> str:
    return f"Room {100 + door_id}"


def starting_cards(doors: int) -> list[Card]:
    cards = [Card("3E640E07", "Room 101", Role.GUEST, 1, True)]
    if doors >= 2:
        cards.append(Card("5A641007", "Room 102", Role.GUEST, 2, True))
    for door_id in range(3, doors + 1):
        uid = f"A1{100 + door_id:06d}"
        cards.append(Card(uid, default_door_name(door_id), Role.GUEST, door_id, True))
    cards.append(Card("AD000001", "Admin", Role.ADMIN, None, True))
    cards.append(Card("0BAD0001", "Revoked guest", Role.GUEST, 1, False))
    return cards


def _name(text: str) -> str:
    value = text.strip()
    if not value:
        raise ValueError("a name must not be empty")
    return value


class Store:
    def __init__(self, doors: int) -> None:
        if doors < 1:
            raise ValueError(f"need at least 1 door, got {doors}")
        self._doors = {d: Door(d, default_door_name(d)) for d in range(1, doors + 1)}
        self._cards = {card.uid: card for card in starting_cards(doors)}
        self._log: list[LogEntry] = []
        self._emergencies: list[EmergencyEvent] = []

    def doors(self) -> list[Door]:
        return list(self._doors.values())

    def door(self, door_id: int) -> Door:
        if door_id not in self._doors:
            raise ValueError(f"unknown door {door_id}")
        return self._doors[door_id]

    def rename_door(self, door_id: int, name: str) -> None:
        self.door(door_id)
        self._doors[door_id] = Door(door_id, _name(name))

    def cards(self) -> list[Card]:
        return list(self._cards.values())

    def card(self, uid: str) -> Card | None:
        return self._cards.get(uid)

    def add_card(self, uid: str, label: str, role: Role, door_id: int | None) -> Card:
        uid = normalize_uid(uid)
        if uid == UNKNOWN_UID:
            raise ValueError(f"{UNKNOWN_UID} is reserved for the unknown test card")
        if uid in self._cards:
            raise ValueError(f"card {uid} already exists")
        card = Card(uid, _name(label), role, self._card_door(role, door_id), active=True)
        self._cards[uid] = card
        return card

    def revoke_card(self, uid: str) -> None:
        self._cards[uid] = replace(self._existing(uid), active=False)

    def assign_card(self, uid: str, door_id: int) -> None:
        card = self._existing(uid)
        self._cards[uid] = replace(card, door_id=self._card_door(card.role, door_id))

    def rename_card(self, uid: str, label: str) -> None:
        self._cards[uid] = replace(self._existing(uid), label=_name(label))

    def add_entry(
        self, time: float, door_id: int, uid: str, verdict: Verdict, frame: Frame | None
    ) -> LogEntry:
        entry = LogEntry(
            len(self._log) + 1, time, door_id, uid, verdict.decision, verdict.reason, frame
        )
        self._log.append(entry)
        return entry

    def log(self) -> list[LogEntry]:
        return list(self._log)

    def add_emergency(self, time: float, active: bool, actor: str) -> None:
        self._emergencies.append(EmergencyEvent(time, active, actor))

    def emergencies(self) -> list[EmergencyEvent]:
        return list(self._emergencies)

    def _existing(self, uid: str) -> Card:
        card = self._cards.get(uid)
        if card is None:
            raise ValueError(f"unknown card {uid}")
        return card

    def _card_door(self, role: Role, door_id: int | None) -> int | None:
        if role is Role.ADMIN:
            if door_id is not None:
                raise ValueError("an admin card opens every door: give it no door")
            return None
        if door_id is None:
            raise ValueError("a guest card needs a door")
        self.door(door_id)
        return door_id
