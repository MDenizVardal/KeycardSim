import pytest

from keycardsim.model.records import Decision, Frame, Reason, Role, Verdict
from keycardsim.model.store import Store, normalize_uid, starting_cards


def test_doors_are_named_room_one_hundred_and_n() -> None:
    assert [door.name for door in Store(3).doors()] == ["Room 101", "Room 102", "Room 103"]


def test_starting_cards_for_one_door() -> None:
    assert [(c.uid, c.label, c.door_id, c.active) for c in starting_cards(1)] == [
        ("3E640E07", "Room 101", 1, True),
        ("AD000001", "Admin", None, True),
        ("0BAD0001", "Revoked guest", 1, False),
    ]


def test_starting_cards_give_every_door_a_guest_card() -> None:
    uids = [card.uid for card in starting_cards(20)]
    assert uids[:3] == ["3E640E07", "5A641007", "A1000103"]
    assert "A1000120" in uids
    assert len(uids) == 22


def test_normalize_uid() -> None:
    assert normalize_uid(" c0ffee01 ") == "C0FFEE01"
    with pytest.raises(ValueError):
        normalize_uid("XYZ")


def test_add_card() -> None:
    store = Store(2)
    card = store.add_card("c0ffee01", "Spare 101", Role.GUEST, 1)
    assert store.card("C0FFEE01") == card
    assert card.active


@pytest.mark.parametrize(
    ("uid", "label", "role", "door_id"),
    [
        ("3E640E07", "Duplicate", Role.GUEST, 1),
        ("C0FFEE01", "  ", Role.GUEST, 1),
        ("C0FFEE01", "Admin 2", Role.ADMIN, 1),
        ("C0FFEE01", "No door", Role.GUEST, None),
        ("C0FFEE01", "Door 9", Role.GUEST, 9),
    ],
)
def test_bad_cards_raise(uid: str, label: str, role: Role, door_id: int | None) -> None:
    with pytest.raises(ValueError):
        Store(2).add_card(uid, label, role, door_id)


def test_revoke_assign_and_rename_card() -> None:
    store = Store(2)
    store.revoke_card("3E640E07")
    store.assign_card("5A641007", 1)
    store.rename_card("5A641007", "Moved guest")
    assert store.card("3E640E07") is not None and not store.card("3E640E07").active
    moved = store.card("5A641007")
    assert moved is not None and moved.door_id == 1 and moved.label == "Moved guest"
    with pytest.raises(ValueError):
        store.revoke_card("C0FFEE01")


def test_rename_door() -> None:
    store = Store(2)
    store.rename_door(2, "Suite")
    assert store.door(2).name == "Suite"
    with pytest.raises(ValueError):
        store.rename_door(2, "")
    with pytest.raises(ValueError):
        store.door(3)


def test_log_entries_get_increasing_ids() -> None:
    store = Store(1)
    verdict = Verdict(Decision.DENY, Reason.UNKNOWN_CARD, True)
    first = store.add_entry(1.0, 1, "DEADBEEF", verdict, Frame("Room 101", 1.0, "DEADBEEF"))
    second = store.add_entry(2.0, 1, "DEADBEEF", verdict, None)
    assert (first.id, second.id) == (1, 2)
    assert store.log() == [first, second]


def test_emergency_events_are_kept() -> None:
    store = Store(1)
    store.add_emergency(3.0, True, "button")
    assert [(e.time, e.active, e.actor) for e in store.emergencies()] == [(3.0, True, "button")]


def test_the_unknown_test_card_uid_is_reserved() -> None:
    with pytest.raises(ValueError, match="reserved"):
        Store(2).add_card("deadbeef", "Imposter", Role.GUEST, 1)
