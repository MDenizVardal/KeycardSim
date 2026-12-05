"""The access log as report data, for the Log tab and the PDF (spec §3.9)."""

from dataclasses import dataclass
from datetime import datetime, timedelta

from keycardsim.model.pins import Wiring
from keycardsim.model.records import Decision, Frame, LogEntry, Reason
from keycardsim.model.store import Store

REPORT_TITLE = "Access log: Smart Hotel Key Card (simulation)"
WIRING_PHRASES = {Wiring.DIRECT: "direct GPIO wiring", Wiring.EXPANDER: "I/O expander wiring"}


@dataclass(frozen=True)
class ReportFilters:
    door_id: int | None = None
    decision: Decision | None = None
    since: float | None = None  # simulated seconds; None is the whole session


@dataclass(frozen=True)
class ReportRow:
    time: str
    door: str
    card: str
    uid: str
    decision: Decision
    reason: Reason
    frame: Frame | None


@dataclass(frozen=True)
class Summary:
    total: int
    unlocks: int
    denials: dict[Reason, int]
    per_door: dict[str, int]
    emergencies: list[str]


@dataclass(frozen=True)
class LogReport:
    title: str
    system: str
    generated: str
    filters: str
    summary: Summary
    rows: list[ReportRow]


def format_time(started_at: datetime, seconds: float) -> str:
    return (started_at + timedelta(seconds=seconds)).strftime("%Y-%m-%d %H:%M:%S")


def build_report(
    store: Store,
    filters: ReportFilters,
    started_at: datetime,
    generated_at: datetime,
    wiring: Wiring,
) -> LogReport:
    names = {door.id: door.name for door in store.doors()}
    entries = [entry for entry in store.log() if _matches(entry, filters)]
    rows = [
        ReportRow(
            time=format_time(started_at, entry.time),
            door=names[entry.door_id],
            card=_card_label(store, entry.uid),
            uid=entry.uid,
            decision=entry.decision,
            reason=entry.reason,
            frame=entry.frame,
        )
        for entry in reversed(entries)
    ]
    plural = "s" if len(names) != 1 else ""
    return LogReport(
        title=REPORT_TITLE,
        system=f"{len(names)} door{plural}, {WIRING_PHRASES[wiring]}",
        generated=generated_at.strftime("%Y-%m-%d %H:%M:%S"),
        filters=_filters_text(filters, names, started_at),
        summary=_summary(store, entries, names, filters, started_at),
        rows=rows,
    )


def _matches(entry: LogEntry, filters: ReportFilters) -> bool:
    return (
        (filters.door_id is None or entry.door_id == filters.door_id)
        and (filters.decision is None or entry.decision is filters.decision)
        and (filters.since is None or entry.time >= filters.since)
    )


def _card_label(store: Store, uid: str) -> str:
    card = store.card(uid)
    return "Unknown card" if card is None else card.label


def _summary(
    store: Store,
    entries: list[LogEntry],
    names: dict[int, str],
    filters: ReportFilters,
    started_at: datetime,
) -> Summary:
    denials: dict[Reason, int] = {}
    per_door: dict[str, int] = {}
    for entry in entries:
        if entry.decision is Decision.DENY:
            denials[entry.reason] = denials.get(entry.reason, 0) + 1
        name = names[entry.door_id]
        per_door[name] = per_door.get(name, 0) + 1
    emergencies = [
        f"{format_time(started_at, event.time)} {'on' if event.active else 'off'} ({event.actor})"
        for event in store.emergencies()
        if filters.since is None or event.time >= filters.since
    ]
    unlocks = sum(1 for entry in entries if entry.decision is Decision.UNLOCK)
    ordered = {name: per_door[name] for name in names.values() if name in per_door}
    return Summary(len(entries), unlocks, denials, ordered, emergencies)


def _filters_text(filters: ReportFilters, names: dict[int, str], started_at: datetime) -> str:
    door = "all doors" if filters.door_id is None else names[filters.door_id]
    decision = "all decisions" if filters.decision is None else filters.decision.value
    if filters.since is None:
        since = "whole session"
    else:
        since = f"since {format_time(started_at, max(filters.since, 0.0))}"
    return f"{door}, {decision}, {since}"
