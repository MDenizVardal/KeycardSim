"""How many doors one Pi system takes, and how many systems a hotel needs (spec §3.2)."""

MAX_DOORS = 20


def plan_systems(rooms: int) -> list[int]:
    """Split a room count into systems of at most MAX_DOORS doors: 45 -> [20, 20, 5]."""
    if rooms < 1:
        raise ValueError(f"need at least 1 room, got {rooms}")
    full, rest = divmod(rooms, MAX_DOORS)
    return [MAX_DOORS] * full + ([rest] if rest else [])


def systems_notice(systems: list[int]) -> str:
    if len(systems) == 1:
        return ""
    sizes = " + ".join(str(size) for size in systems)
    return (
        f"{sum(systems)} rooms need {len(systems)} systems: {sizes}. "
        f"Simulating system 1 ({systems[0]} doors)."
    )
