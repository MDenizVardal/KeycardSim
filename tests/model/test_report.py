from datetime import datetime, timedelta

from keycardsim.model.pins import Wiring
from keycardsim.model.records import Decision, Frame, Reason, Verdict
from keycardsim.model.report import (
    REPORT_TITLE,
    LogReport,
    ReportFilters,
    build_report,
    format_time,
)
from keycardsim.model.store import Store

START = datetime(2026, 12, 5, 10, 0, 0)


def filled_store() -> Store:
    store = Store(2)
    store.add_entry(1.0, 1, "3E640E07", Verdict(Decision.UNLOCK, Reason.GRANTED, False), None)
    store.add_entry(
        5.0,
        2,
        "DEADBEEF",
        Verdict(Decision.DENY, Reason.UNKNOWN_CARD, True),
        Frame("Room 102", 5.0, "DEADBEEF"),
    )
    store.add_entry(
        9.0,
        1,
        "5A641007",
        Verdict(Decision.DENY, Reason.WRONG_DOOR, True),
        Frame("Room 101", 9.0, "5A641007"),
    )
    store.add_emergency(12.0, True, "button")
    return store


def report(filters: ReportFilters | None = None) -> LogReport:
    generated = START + timedelta(minutes=1)
    return build_report(
        filled_store(), filters or ReportFilters(), START, generated, Wiring.DIRECT
    )


def test_format_time() -> None:
    assert format_time(START, 61.5) == "2026-12-05 10:01:01"


def test_header() -> None:
    r = report()
    assert r.title == REPORT_TITLE
    assert r.system == "2 doors, direct GPIO wiring"
    assert r.generated == "2026-12-05 10:01:00"
    assert r.filters == "all doors, all decisions, whole session"


def test_rows_are_newest_first_with_labels_and_photos() -> None:
    rows = report().rows
    assert [row.uid for row in rows] == ["5A641007", "DEADBEEF", "3E640E07"]
    assert rows[0].time == "2026-12-05 10:00:09"
    assert rows[0].door == "Room 101"
    assert rows[0].card == "Room 102"
    assert rows[1].card == "Unknown card"
    assert rows[1].frame is not None
    assert rows[2].frame is None


def test_summary() -> None:
    summary = report().summary
    assert summary.total == 3
    assert summary.unlocks == 1
    assert summary.denials == {Reason.UNKNOWN_CARD: 1, Reason.WRONG_DOOR: 1}
    assert summary.per_door == {"Room 101": 2, "Room 102": 1}
    assert summary.emergencies == ["2026-12-05 10:00:12 on (button)"]


def test_filters() -> None:
    assert len(report(ReportFilters(door_id=2)).rows) == 1
    assert len(report(ReportFilters(decision=Decision.DENY)).rows) == 2
    since = report(ReportFilters(since=4.0))
    assert len(since.rows) == 2
    assert since.summary.emergencies == ["2026-12-05 10:00:12 on (button)"]
    assert report(ReportFilters(door_id=2)).filters == "Room 102, all decisions, whole session"
