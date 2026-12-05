import pytest

from keycardsim.model.limits import MAX_DOORS, plan_systems, systems_notice


def test_max_doors_is_twenty() -> None:
    assert MAX_DOORS == 20


@pytest.mark.parametrize(
    ("rooms", "systems"),
    [(1, [1]), (20, [20]), (21, [20, 1]), (45, [20, 20, 5]), (60, [20, 20, 20])],
)
def test_plan_systems_splits_rooms_into_systems_of_twenty(rooms: int, systems: list[int]) -> None:
    assert plan_systems(rooms) == systems


def test_plan_systems_needs_a_room() -> None:
    with pytest.raises(ValueError):
        plan_systems(0)


def test_one_system_needs_no_notice() -> None:
    assert systems_notice([7]) == ""


def test_notice_names_the_split() -> None:
    assert systems_notice([20, 20, 5]) == (
        "45 rooms need 3 systems: 20 + 20 + 5. Simulating system 1 (20 doors)."
    )
