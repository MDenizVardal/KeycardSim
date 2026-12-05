from keycardsim.model.records import Card, Decision, Reason, Role, Verdict
from keycardsim.model.rules import decide

GUEST_101 = Card("3E640E07", "Room 101", Role.GUEST, 1, True)
ADMIN = Card("AD000001", "Admin", Role.ADMIN, None, True)
REVOKED = Card("0BAD0001", "Revoked guest", Role.GUEST, 1, False)
REVOKED_ADMIN = Card("AD000002", "Old admin", Role.ADMIN, None, False)


def test_emergency_unlocks_even_an_unknown_card() -> None:
    assert decide(None, 1, emergency=True) == Verdict(Decision.UNLOCK, Reason.EMERGENCY, False)


def test_unknown_card_is_denied_with_a_photo() -> None:
    assert decide(None, 1, emergency=False) == Verdict(Decision.DENY, Reason.UNKNOWN_CARD, True)


def test_revoked_card_is_denied_without_a_photo() -> None:
    assert decide(REVOKED, 1, emergency=False) == Verdict(Decision.DENY, Reason.REVOKED, False)


def test_revoked_rule_comes_before_admin() -> None:
    assert decide(REVOKED_ADMIN, 1, emergency=False).reason is Reason.REVOKED


def test_admin_card_unlocks_any_door() -> None:
    assert decide(ADMIN, 7, emergency=False) == Verdict(Decision.UNLOCK, Reason.ADMIN, False)


def test_guest_card_unlocks_its_own_door() -> None:
    assert decide(GUEST_101, 1, emergency=False) == Verdict(Decision.UNLOCK, Reason.GRANTED, False)


def test_guest_card_on_another_door_is_wrong_door_with_a_photo() -> None:
    assert decide(GUEST_101, 2, emergency=False) == Verdict(
        Decision.DENY, Reason.WRONG_DOOR, True
    )
