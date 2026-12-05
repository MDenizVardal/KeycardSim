"""Access rules. First match wins (spec §3.5)."""

from keycardsim.model.records import Card, Decision, Reason, Role, Verdict


def decide(card: Card | None, door_id: int, emergency: bool) -> Verdict:
    if emergency:
        return Verdict(Decision.UNLOCK, Reason.EMERGENCY, photo=False)
    if card is None:
        return Verdict(Decision.DENY, Reason.UNKNOWN_CARD, photo=True)
    if not card.active:
        return Verdict(Decision.DENY, Reason.REVOKED, photo=False)
    if card.role is Role.ADMIN:
        return Verdict(Decision.UNLOCK, Reason.ADMIN, photo=False)
    if card.door_id == door_id:
        return Verdict(Decision.UNLOCK, Reason.GRANTED, photo=False)
    return Verdict(Decision.DENY, Reason.WRONG_DOOR, photo=True)
