"""Unit tests for decide(): every branch and the order of the rules."""

import pytest
from access import decide
from database import Card


def card(role: str = "guest", door_id: int | None = 1, active: bool = True) -> Card:
    return Card(uid="04A1B2C3", label="test", role=role, door_id=door_id, active=active)


@pytest.mark.parametrize(
    ("card_in", "door_id", "emergency", "unlock", "reason", "snapshot"),
    [
        (card(), 1, True, True, "emergency", False),
        (None, 1, True, True, "emergency", False),  # emergency beats unknown card
        (None, 1, False, False, "unknown_card", True),
        (card(active=False), 1, False, False, "revoked", False),
        (
            card("admin", None, active=False),
            1,
            False,
            False,
            "revoked",
            False,
        ),  # revoked beats admin
        (card("admin", None), 1, False, True, "admin", False),
        (card("admin", None), 2, False, True, "admin", False),
        (card(door_id=1), 1, False, True, "granted", False),
        (card(door_id=1), 2, False, False, "wrong_door", True),
    ],
)
def test_decide(card_in, door_id, emergency, unlock, reason, snapshot):
    d = decide(card_in, door_id, emergency)
    assert (d.unlock, d.reason, d.snapshot) == (unlock, reason, snapshot)
