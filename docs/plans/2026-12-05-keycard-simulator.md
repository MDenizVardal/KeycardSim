# Keycard Simulator Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A standalone PySide6 desktop program that simulates the Smart Hotel Key Card system: a Raspberry Pi 4 running its door program, the wired circuits for 1 to 20 doors, and a built-in hotel app with a PDF log report, shipped as `KeycardSim.exe`.

**Architecture:**
- `keycardsim/model/` is plain Python with no Qt: a simulated clock, the pin plan and pin levels, devices, the access rules, an in-memory store, the Pi program, the electrical model and the log report. `Rig` ties them together.
- `keycardsim/ui/` only draws `Rig.state()` and calls `Rig` actions.
- The spec is `docs/specs/2026-12-05-keycard-simulator-design.md`.

**Tech Stack:** Python 3.13, PySide6 (Qt 6), pytest and pytest-qt, ruff, mypy (strict), PyInstaller.

## Global Constraints

- Python `>=3.13,<3.14`; runtime dependency `PySide6>=6.8` only. Dev: `pytest>=8.3`, `pytest-qt>=4.4`, `ruff>=0.7`, `mypy>=1.13`, `pyinstaller>=6.11`.
- `keycardsim/model/` never imports PySide6.
- Fully standalone: import nothing from `C:\Users\Deniz\Desktop\SmartKeycard` and never change it. `reference/` is read-only.
- Simple beats complex: no fallback paths, one way to do each thing, fail fast (`ValueError` on a bad precondition), one job per function, no file over 500 lines.
- Tests never touch real hardware (there is none). UI tests run with `QT_QPA_PLATFORM=offscreen` (set in `tests/conftest.py`).
- Every command runs in laptop PowerShell from `PS C:\Users\Deniz\Desktop\KeycardSim>` using the project venv: `.venv\Scripts\python -m pytest`, `.venv\Scripts\python -m ruff check .`, `.venv\Scripts\python -m mypy`.
- Commits: plain messages, no `Co-Authored-By` or "Generated with" lines.
- Timing (spec §3.7):
  - Pi step 0.05 s; unlock pulse 3.0 s; same card on the same reader ignored within 2.0 s; red LED 2.0 s.
  - Emergency energizes locks for at most 15.0 s; button edge debounce 0.05 s; reader re-init 0.3 s after a relay change.
  - A tap is a card on the reader for 0.5 s; a button click is a 0.2 s press.
- Sizes: `MAX_DOORS = 20` per system; direct GPIO wiring only for up to 5 doors; one MCP23017 (0x20, 0x21, ...) per 4 doors from door 3.
- Door N is named `Room {100 + N}`. Guest card UIDs: door 1 `3E640E07`, door 2 `5A641007`, door d ≥ 3 `A1{100 + d:06d}`. Admin `AD000001`. Revoked guest `0BAD0001` (door 1). Unknown `DEADBEEF`.

---

### Task 1: Project scaffold and simulated clock

**Files:**
- Create: `pyproject.toml`, `keycardsim/__init__.py`, `keycardsim/model/__init__.py`, `keycardsim/ui/__init__.py`, `tests/conftest.py`, `keycardsim/model/clock.py`
- Modify: `.gitignore`
- Test: `tests/model/test_clock.py`

**Interfaces:**
- Produces: `Clock` with `now: float`, `call_later(delay: float, fn: Callable[[], None]) -> Timer`, `advance(seconds: float) -> None`; `Timer.cancel() -> None`.

- [ ] **Step 1: Write `pyproject.toml`**

```toml
[project]
name = "keycardsim"
version = "0.1.0"
description = "Smart Hotel Key Card simulator: Raspberry Pi 4, circuits and hotel app"
requires-python = ">=3.13,<3.14"
dependencies = ["PySide6>=6.8"]

[project.optional-dependencies]
dev = ["pytest>=8.3", "pytest-qt>=4.4", "ruff>=0.7", "mypy>=1.13", "pyinstaller>=6.11"]

[build-system]
requires = ["setuptools>=75"]
build-backend = "setuptools.build_meta"

[tool.setuptools.packages.find]
include = ["keycardsim*"]

[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "--import-mode=importlib"
qt_api = "pyside6"

[tool.ruff]
line-length = 100
target-version = "py313"
extend-exclude = ["reference"]

[tool.ruff.lint]
select = ["E", "F", "W", "I", "B", "UP", "SIM"]

[tool.mypy]
python_version = "3.13"
strict = true
files = ["keycardsim"]
```

- [ ] **Step 2: Create the empty packages and the test config**

`keycardsim/__init__.py`:
```python
"""Smart Hotel Key Card simulator."""
```
`keycardsim/model/__init__.py`:
```python
"""Simulation model: plain Python, no Qt."""
```
`keycardsim/ui/__init__.py`:
```python
"""PySide6 user interface."""
```
`tests/conftest.py`:
```python
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
```
Append to `.gitignore`:
```
assets/
*.spec
```

- [ ] **Step 3: Create the venv and install**

Run:
```
PS C:\Users\Deniz\Desktop\KeycardSim> python -m venv .venv
PS C:\Users\Deniz\Desktop\KeycardSim> .venv\Scripts\python -m pip install -e ".[dev]"
```
Expected: ends with `Successfully installed ... keycardsim-0.1.0 ... PySide6-...`.

- [ ] **Step 4: Write the failing clock tests**

`tests/model/test_clock.py`:
```python
import pytest

from keycardsim.model.clock import Clock


def test_advance_runs_due_callbacks_in_time_order() -> None:
    clock = Clock()
    calls: list[tuple[str, float]] = []
    clock.call_later(2.0, lambda: calls.append(("b", clock.now)))
    clock.call_later(1.0, lambda: calls.append(("a", clock.now)))
    clock.advance(3.0)
    assert calls == [("a", 1.0), ("b", 2.0)]
    assert clock.now == 3.0


def test_callbacks_after_the_window_wait() -> None:
    clock = Clock()
    calls: list[int] = []
    clock.call_later(5.0, lambda: calls.append(1))
    clock.advance(4.9)
    assert calls == []
    clock.advance(0.2)
    assert calls == [1]


def test_cancelled_timer_never_runs() -> None:
    clock = Clock()
    calls: list[int] = []
    timer = clock.call_later(1.0, lambda: calls.append(1))
    timer.cancel()
    clock.advance(2.0)
    assert calls == []


def test_a_callback_can_schedule_inside_the_same_advance() -> None:
    clock = Clock()
    calls: list[float] = []

    def tick() -> None:
        calls.append(clock.now)
        clock.call_later(1.0, tick)

    clock.call_later(1.0, tick)
    clock.advance(3.5)
    assert calls == [1.0, 2.0, 3.0]


def test_negative_delay_raises() -> None:
    with pytest.raises(ValueError):
        Clock().call_later(-0.1, lambda: None)


def test_negative_advance_raises() -> None:
    with pytest.raises(ValueError):
        Clock().advance(-1.0)
```

- [ ] **Step 5: Run the tests to see them fail**

Run: `.venv\Scripts\python -m pytest tests/model/test_clock.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'keycardsim.model.clock'`.

- [ ] **Step 6: Write the clock**

`keycardsim/model/clock.py`:
```python
"""Simulated time. The UI advances it with real elapsed time; tests advance it by hand."""

import heapq
import itertools
from collections.abc import Callable
from dataclasses import dataclass, field


@dataclass(order=True)
class _Entry:
    due: float
    seq: int
    fn: Callable[[], None] = field(compare=False)
    cancelled: bool = field(default=False, compare=False)


class Timer:
    def __init__(self, entry: _Entry) -> None:
        self._entry = entry

    def cancel(self) -> None:
        self._entry.cancelled = True


class Clock:
    def __init__(self) -> None:
        self.now = 0.0
        self._queue: list[_Entry] = []
        self._seq = itertools.count()

    def call_later(self, delay: float, fn: Callable[[], None]) -> Timer:
        if delay < 0:
            raise ValueError(f"negative delay {delay}")
        entry = _Entry(self.now + delay, next(self._seq), fn)
        heapq.heappush(self._queue, entry)
        return Timer(entry)

    def advance(self, seconds: float) -> None:
        """Run every callback due within the next `seconds`, in time order."""
        if seconds < 0:
            raise ValueError(f"negative advance {seconds}")
        end = self.now + seconds
        while self._queue and self._queue[0].due <= end:
            entry = heapq.heappop(self._queue)
            if entry.cancelled:
                continue
            self.now = entry.due
            entry.fn()
        self.now = end
```

- [ ] **Step 7: Run tests, lint and types**

Run: `.venv\Scripts\python -m pytest tests/model/test_clock.py -v; .venv\Scripts\python -m ruff check .; .venv\Scripts\python -m mypy`
Expected: 6 passed; `All checks passed!`; `Success: no issues found`.

- [ ] **Step 8: Commit**

```
git add pyproject.toml .gitignore keycardsim tests
git commit -m "Add project scaffold and simulated clock"
```

---

### Task 2: Records and access rules

**Files:**
- Create: `keycardsim/model/records.py`, `keycardsim/model/rules.py`
- Test: `tests/model/test_rules.py`

**Interfaces:**
- Produces (`records.py`):
  - Enums: `Role(GUEST, ADMIN)`, `Decision(UNLOCK, DENY)`, `Reason(EMERGENCY, UNKNOWN_CARD, REVOKED, ADMIN, GRANTED, WRONG_DOOR)`.
  - Frozen dataclasses:
    - `Door(id, name)`
    - `Card(uid, label, role, door_id: int | None, active)`
    - `Frame(door_name, time, uid)`
    - `Verdict(decision, reason, photo)`
    - `LogEntry(id, time, door_id, uid, decision, reason, frame: Frame | None)`
    - `EmergencyEvent(time, active, actor)`
- Produces (`rules.py`): `decide(card: Card | None, door_id: int, emergency: bool) -> Verdict`.

- [ ] **Step 1: Write the failing tests**

`tests/model/test_rules.py`:
```python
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
```

- [ ] **Step 2: Run the tests to see them fail**

Run: `.venv\Scripts\python -m pytest tests/model/test_rules.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'keycardsim.model.records'`.

- [ ] **Step 3: Write the records**

`keycardsim/model/records.py`:
```python
"""Plain records shared by the store, the rules and the Pi program."""

from dataclasses import dataclass
from enum import StrEnum


class Role(StrEnum):
    GUEST = "guest"
    ADMIN = "admin"


class Decision(StrEnum):
    UNLOCK = "unlock"
    DENY = "deny"


class Reason(StrEnum):
    EMERGENCY = "emergency"
    UNKNOWN_CARD = "unknown_card"
    REVOKED = "revoked"
    ADMIN = "admin"
    GRANTED = "granted"
    WRONG_DOOR = "wrong_door"


@dataclass(frozen=True)
class Door:
    id: int
    name: str


@dataclass(frozen=True)
class Card:
    uid: str
    label: str
    role: Role
    door_id: int | None
    active: bool


@dataclass(frozen=True)
class Frame:
    """One camera photo, kept as data; the UI draws it."""

    door_name: str
    time: float
    uid: str


@dataclass(frozen=True)
class Verdict:
    decision: Decision
    reason: Reason
    photo: bool


@dataclass(frozen=True)
class LogEntry:
    id: int
    time: float
    door_id: int
    uid: str
    decision: Decision
    reason: Reason
    frame: Frame | None


@dataclass(frozen=True)
class EmergencyEvent:
    time: float
    active: bool
    actor: str
```

- [ ] **Step 4: Write the rules**

`keycardsim/model/rules.py`:
```python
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
```

- [ ] **Step 5: Run tests, lint and types**

Run: `.venv\Scripts\python -m pytest tests/model/test_rules.py -v; .venv\Scripts\python -m ruff check .; .venv\Scripts\python -m mypy`
Expected: 7 passed; ruff and mypy clean.

- [ ] **Step 6: Commit**

```
git add keycardsim/model/records.py keycardsim/model/rules.py tests/model/test_rules.py
git commit -m "Add records and the six access rules"
```

---

### Task 3: System size and pin plan

**Files:**
- Create: `keycardsim/model/limits.py`, `keycardsim/model/pins.py`
- Test: `tests/model/test_limits.py`, `tests/model/test_pins.py`

**Interfaces:**
- Produces (`limits.py`): `MAX_DOORS = 20`; `plan_systems(rooms: int) -> list[int]`; `systems_notice(systems: list[int]) -> str`.
- Produces (`pins.py`):
  - Wiring: `Wiring(DIRECT, EXPANDER)`, `WIRING_LABELS: dict[Wiring, str]`, `effective_wiring(doors: int, chosen: Wiring) -> Wiring`.
  - Pin types: frozen `Gpio(n)`, frozen `ExpanderPin(chip, n)`, `Output = Gpio | ExpanderPin`, frozen `DoorPins(cs, rst: Gpio, relay, green, red)`.
  - Constants: `HEADER: dict[int, int]` (physical → GPIO), `PHYSICAL: dict[int, int]` (GPIO → physical), `POWER_PINS: dict[int, str]`, `SPI_GPIOS: dict[str, int]`, `BUTTON_GPIO = 22`, `I2C_GPIOS = (2, 3)`, `UART_GPIOS = (14, 15)`, `MAX_DIRECT_DOORS = 5`, `DOORS_PER_EXPANDER = 4`, `EXPANDER_BASE_ADDRESS = 0x20`.
  - Plan: frozen `PinPlan(doors: dict[int, DoorPins], wiring: Wiring, expanders: int)` with `outputs() -> list[Output]`, `used_gpios() -> set[int]`, `free_gpios() -> list[int]`, `special_pins_used() -> list[int]`. `build_pin_plan(doors: int, wiring: Wiring) -> PinPlan`. `roles(plan: PinPlan) -> dict[Output, str]`.
  - Levels: `PinLevels(plan)` with `get(pin: Output) -> bool`, `set_output(pin: Output, level: bool) -> None`, `set_input(pin: Output, level: bool) -> None`, `snapshot() -> dict[Output, bool]`.

- [ ] **Step 1: Write the failing limits tests**

`tests/model/test_limits.py`:
```python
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
```

- [ ] **Step 2: Write the failing pin tests**

`tests/model/test_pins.py`:
```python
import pytest

from keycardsim.model.pins import (
    BUTTON_GPIO,
    DoorPins,
    ExpanderPin,
    Gpio,
    PinLevels,
    Wiring,
    build_pin_plan,
    effective_wiring,
    roles,
)

DOOR_1 = DoorPins(Gpio(8), Gpio(25), Gpio(17), Gpio(5), Gpio(6))
DOOR_2 = DoorPins(Gpio(7), Gpio(24), Gpio(27), Gpio(12), Gpio(16))


def test_doors_one_and_two_are_the_built_rig_in_both_wirings() -> None:
    for wiring in Wiring:
        plan = build_pin_plan(2, wiring)
        assert plan.doors == {1: DOOR_1, 2: DOOR_2}
        assert plan.expanders == 0


def test_direct_extra_doors() -> None:
    plan = build_pin_plan(5, Wiring.DIRECT)
    assert plan.doors[3] == DoorPins(Gpio(4), Gpio(25), Gpio(23), Gpio(13), Gpio(19))
    assert plan.doors[4] == DoorPins(Gpio(18), Gpio(25), Gpio(26), Gpio(20), Gpio(21))
    assert plan.doors[5] == DoorPins(Gpio(14), Gpio(25), Gpio(15), Gpio(2), Gpio(3))


def test_two_doors_leave_twelve_free_gpios() -> None:
    assert build_pin_plan(2, Wiring.DIRECT).free_gpios() == [
        2, 3, 4, 13, 14, 15, 18, 19, 20, 21, 23, 26,
    ]


def test_four_direct_doors_use_every_plain_pin() -> None:
    plan = build_pin_plan(4, Wiring.DIRECT)
    assert plan.free_gpios() == [2, 3, 14, 15]
    assert plan.special_pins_used() == []


def test_five_direct_doors_use_the_uart_and_i2c_pins() -> None:
    plan = build_pin_plan(5, Wiring.DIRECT)
    assert plan.free_gpios() == []
    assert plan.special_pins_used() == [2, 3, 14, 15]


def test_direct_wiring_stops_at_five_doors() -> None:
    with pytest.raises(ValueError):
        build_pin_plan(6, Wiring.DIRECT)


@pytest.mark.parametrize("doors", [0, 21])
def test_door_count_outside_one_to_twenty_raises(doors: int) -> None:
    with pytest.raises(ValueError):
        build_pin_plan(doors, Wiring.EXPANDER)


def test_expander_doors_take_four_outputs_each() -> None:
    plan = build_pin_plan(20, Wiring.EXPANDER)
    assert plan.expanders == 5
    assert plan.doors[3] == DoorPins(
        ExpanderPin(0, 0), Gpio(25), ExpanderPin(0, 1), ExpanderPin(0, 2), ExpanderPin(0, 3)
    )
    assert plan.doors[6].red == ExpanderPin(0, 15)
    assert plan.doors[7].cs == ExpanderPin(1, 0)
    assert plan.doors[20] == DoorPins(
        ExpanderPin(4, 4), Gpio(25), ExpanderPin(4, 5), ExpanderPin(4, 6), ExpanderPin(4, 7)
    )


@pytest.mark.parametrize("doors", range(3, 21))
def test_expander_count_is_one_per_four_extra_doors(doors: int) -> None:
    assert build_pin_plan(doors, Wiring.EXPANDER).expanders == -(-(doors - 2) // 4)


def test_expander_wiring_reserves_the_i2c_pins() -> None:
    plan = build_pin_plan(3, Wiring.EXPANDER)
    assert {2, 3} <= plan.used_gpios()
    assert plan.special_pins_used() == []


@pytest.mark.parametrize(
    ("doors", "wiring"),
    [(d, Wiring.EXPANDER) for d in range(1, 21)] + [(d, Wiring.DIRECT) for d in range(1, 6)],
)
def test_no_pin_is_used_twice(doors: int, wiring: Wiring) -> None:
    plan = build_pin_plan(doors, wiring)
    own = [pin for p in plan.doors.values() for pin in (p.cs, p.relay, p.green, p.red)]
    assert len(own) == len(set(own))
    shared = {Gpio(n) for n in (9, 10, 11, BUTTON_GPIO)} | {p.rst for p in plan.doors.values()}
    if plan.expanders:
        shared |= {Gpio(2), Gpio(3)}
    assert not shared & set(own)


def test_effective_wiring_forces_expanders_above_five_doors() -> None:
    assert effective_wiring(5, Wiring.DIRECT) is Wiring.DIRECT
    assert effective_wiring(6, Wiring.DIRECT) is Wiring.EXPANDER


def test_roles_name_every_door_pin() -> None:
    names = roles(build_pin_plan(4, Wiring.DIRECT))
    assert names[Gpio(17)] == "door 1 relay IN (active low)"
    assert names[Gpio(25)] == "reader RST (doors 1, 3, 4)"
    assert names[Gpio(22)] == "emergency button (pull-up)"


def test_levels_start_in_the_boot_state() -> None:
    levels = PinLevels(build_pin_plan(2, Wiring.DIRECT))
    assert levels.get(Gpio(17)) is True  # relay off: active low
    assert levels.get(Gpio(5)) is False  # LEDs off
    assert levels.get(Gpio(8)) is True  # reader not selected
    assert levels.get(Gpio(BUTTON_GPIO)) is True  # pull-up


def test_outputs_and_inputs_keep_to_their_side() -> None:
    levels = PinLevels(build_pin_plan(2, Wiring.DIRECT))
    levels.set_output(Gpio(17), False)
    assert levels.get(Gpio(17)) is False
    levels.set_input(Gpio(BUTTON_GPIO), False)
    assert levels.get(Gpio(BUTTON_GPIO)) is False
    with pytest.raises(ValueError):
        levels.set_output(Gpio(BUTTON_GPIO), False)
    with pytest.raises(ValueError):
        levels.set_input(Gpio(17), True)
    with pytest.raises(ValueError):
        levels.get(Gpio(4))
```

- [ ] **Step 3: Run the tests to see them fail**

Run: `.venv\Scripts\python -m pytest tests/model/test_limits.py tests/model/test_pins.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'keycardsim.model.limits'`.

- [ ] **Step 4: Write `limits.py`**

`keycardsim/model/limits.py`:
```python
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
```

- [ ] **Step 5: Write `pins.py`**

`keycardsim/model/pins.py`:
```python
"""Pin plan for 1 to 20 doors (spec §3.3), and the level of every pin."""

from dataclasses import dataclass
from enum import StrEnum

from keycardsim.model.limits import MAX_DOORS


class Wiring(StrEnum):
    DIRECT = "direct"
    EXPANDER = "expander"


WIRING_LABELS = {Wiring.DIRECT: "Direct GPIO", Wiring.EXPANDER: "I/O expander"}


@dataclass(frozen=True)
class Gpio:
    n: int


@dataclass(frozen=True)
class ExpanderPin:
    chip: int
    n: int


Output = Gpio | ExpanderPin


@dataclass(frozen=True)
class DoorPins:
    cs: Output
    rst: Gpio
    relay: Output
    green: Output
    red: Output


# Standard 40-pin header: physical pin -> BCM GPIO (same as reference/netlist.py).
HEADER: dict[int, int] = {
    3: 2, 5: 3, 7: 4, 8: 14, 10: 15, 11: 17, 12: 18, 13: 27, 15: 22, 16: 23, 18: 24, 19: 10,
    21: 9, 22: 25, 23: 11, 24: 8, 26: 7, 27: 0, 28: 1, 29: 5, 31: 6, 32: 12, 33: 13, 35: 19,
    36: 16, 37: 26, 38: 20, 40: 21,
}  # fmt: skip
PHYSICAL: dict[int, int] = {gpio: physical for physical, gpio in HEADER.items()}
POWER_PINS: dict[int, str] = {
    1: "3V3", 17: "3V3", 2: "5V", 4: "5V",
    6: "GND", 9: "GND", 14: "GND", 20: "GND", 25: "GND", 30: "GND", 34: "GND", 39: "GND",
}  # fmt: skip

SPI_GPIOS = {"SCK": 11, "MOSI": 10, "MISO": 9}
BUTTON_GPIO = 22
I2C_GPIOS = (2, 3)  # SDA, SCL
UART_GPIOS = (14, 15)
ID_EEPROM_GPIOS = (0, 1)  # reserved for HAT EEPROMs: never used
MAX_DIRECT_DOORS = 5
DOORS_PER_EXPANDER = 4
EXPANDER_BASE_ADDRESS = 0x20
SHARED_RESET = Gpio(25)  # readers 3 and up share reader 1's reset line

BUILT_DOORS = {
    1: DoorPins(Gpio(8), Gpio(25), Gpio(17), Gpio(5), Gpio(6)),
    2: DoorPins(Gpio(7), Gpio(24), Gpio(27), Gpio(12), Gpio(16)),
}
DIRECT_DOORS = {
    3: DoorPins(Gpio(4), SHARED_RESET, Gpio(23), Gpio(13), Gpio(19)),
    4: DoorPins(Gpio(18), SHARED_RESET, Gpio(26), Gpio(20), Gpio(21)),
    5: DoorPins(Gpio(14), SHARED_RESET, Gpio(15), Gpio(2), Gpio(3)),
}


def expander_door(door_id: int) -> DoorPins:
    """Door 3 and up: CS, relay, green, red on 4 outputs of one MCP23017."""
    chip, slot = divmod(door_id - 3, DOORS_PER_EXPANDER)
    base = slot * 4
    return DoorPins(
        ExpanderPin(chip, base),
        SHARED_RESET,
        ExpanderPin(chip, base + 1),
        ExpanderPin(chip, base + 2),
        ExpanderPin(chip, base + 3),
    )


def effective_wiring(doors: int, chosen: Wiring) -> Wiring:
    return Wiring.EXPANDER if doors > MAX_DIRECT_DOORS else chosen


@dataclass(frozen=True)
class PinPlan:
    doors: dict[int, DoorPins]
    wiring: Wiring
    expanders: int

    def outputs(self) -> list[Output]:
        found: list[Output] = []
        for pins in self.doors.values():
            for pin in (pins.cs, pins.rst, pins.relay, pins.green, pins.red):
                if pin not in found:
                    found.append(pin)
        return found

    def used_gpios(self) -> set[int]:
        used = {pin.n for pin in self.outputs() if isinstance(pin, Gpio)}
        used |= set(SPI_GPIOS.values()) | {BUTTON_GPIO}
        if self.expanders:
            used |= set(I2C_GPIOS)
        return used

    def free_gpios(self) -> list[int]:
        return sorted(set(HEADER.values()) - self.used_gpios() - set(ID_EEPROM_GPIOS))

    def special_pins_used(self) -> list[int]:
        """UART or I2C pins taken by door functions (direct wiring at 5 doors)."""
        door_gpios = {pin.n for pin in self.outputs() if isinstance(pin, Gpio)}
        return sorted(door_gpios & (set(UART_GPIOS) | set(I2C_GPIOS)))


def build_pin_plan(doors: int, wiring: Wiring) -> PinPlan:
    if not 1 <= doors <= MAX_DOORS:
        raise ValueError(f"a system has 1 to {MAX_DOORS} doors, got {doors}")
    if wiring is Wiring.DIRECT and doors > MAX_DIRECT_DOORS:
        raise ValueError(f"direct GPIO wiring stops at {MAX_DIRECT_DOORS} doors, got {doors}")
    plan: dict[int, DoorPins] = {}
    for door_id in range(1, doors + 1):
        if door_id in BUILT_DOORS:
            plan[door_id] = BUILT_DOORS[door_id]
        elif wiring is Wiring.DIRECT:
            plan[door_id] = DIRECT_DOORS[door_id]
        else:
            plan[door_id] = expander_door(door_id)
    expanders = 0 if wiring is Wiring.DIRECT else -(-max(doors - 2, 0) // DOORS_PER_EXPANDER)
    return PinPlan(plan, wiring, expanders)


def roles(plan: PinPlan) -> dict[Output, str]:
    """What each used pin does, for tooltips."""
    names: dict[Output, str] = {}
    resets: dict[Gpio, list[int]] = {}
    for door_id, pins in plan.doors.items():
        names[pins.cs] = f"door {door_id} reader CS"
        names[pins.relay] = f"door {door_id} relay IN (active low)"
        names[pins.green] = f"door {door_id} green LED"
        names[pins.red] = f"door {door_id} red LED"
        resets.setdefault(pins.rst, []).append(door_id)
    for rst, door_ids in resets.items():
        plural = "s" if len(door_ids) > 1 else ""
        names[rst] = f"reader RST (door{plural} {', '.join(map(str, door_ids))})"
    for name, gpio in SPI_GPIOS.items():
        names[Gpio(gpio)] = f"SPI {name}"
    names[Gpio(BUTTON_GPIO)] = "emergency button (pull-up)"
    if plan.expanders:
        names[Gpio(I2C_GPIOS[0])] = "I2C SDA"
        names[Gpio(I2C_GPIOS[1])] = "I2C SCL"
    return names


class PinLevels:
    """Level of every output (GPIO and expander) and of the one input, GPIO22."""

    def __init__(self, plan: PinPlan) -> None:
        self._outputs: dict[Output, bool] = {}
        for pins in plan.doors.values():
            self._outputs[pins.cs] = True  # reader not selected
            self._outputs[pins.rst] = True  # reader running
            self._outputs[pins.relay] = True  # active low: relay off (config.txt boot state)
            self._outputs[pins.green] = False
            self._outputs[pins.red] = False
        self._inputs: dict[Output, bool] = {Gpio(BUTTON_GPIO): True}  # pull-up

    def get(self, pin: Output) -> bool:
        if pin in self._inputs:
            return self._inputs[pin]
        if pin not in self._outputs:
            raise ValueError(f"{pin} is not wired")
        return self._outputs[pin]

    def set_output(self, pin: Output, level: bool) -> None:
        if pin not in self._outputs:
            raise ValueError(f"{pin} is not an output")
        self._outputs[pin] = level

    def set_input(self, pin: Output, level: bool) -> None:
        if pin not in self._inputs:
            raise ValueError(f"{pin} is not an input")
        self._inputs[pin] = level

    def snapshot(self) -> dict[Output, bool]:
        return {**self._outputs, **self._inputs}
```

- [ ] **Step 6: Run tests, lint and types**

Run: `.venv\Scripts\python -m pytest tests/model -v; .venv\Scripts\python -m ruff check .; .venv\Scripts\python -m mypy`
Expected: all passed; ruff and mypy clean.

- [ ] **Step 7: Add the netlist cross-check**

`tests/model/test_netlist.py` (data copied from `reference/netlist.py`, `PI` list):
```python
from keycardsim.model.pins import BUTTON_GPIO, HEADER, SPI_GPIOS, Gpio, Wiring, build_pin_plan

# (physical pin, net) for every GPIO net in reference/netlist.py
NETLIST = [
    (11, "IN1"), (13, "IN2"), (15, "BTN"), (18, "RST2"), (19, "MOSI"), (21, "MISO"),
    (22, "RST1"), (23, "SCK"), (24, "SDA1"), (26, "SDA2"),
    (29, "LED1G"), (31, "LED1R"), (32, "LED2G"), (36, "LED2R"),
]  # fmt: skip


def test_doors_one_and_two_match_the_reference_netlist() -> None:
    plan = build_pin_plan(2, Wiring.DIRECT)
    d1, d2 = plan.doors[1], plan.doors[2]
    nets = {
        "IN1": d1.relay, "IN2": d2.relay, "RST1": d1.rst, "RST2": d2.rst,
        "SDA1": d1.cs, "SDA2": d2.cs, "LED1G": d1.green, "LED1R": d1.red,
        "LED2G": d2.green, "LED2R": d2.red, "BTN": Gpio(BUTTON_GPIO),
        "MOSI": Gpio(SPI_GPIOS["MOSI"]), "MISO": Gpio(SPI_GPIOS["MISO"]),
        "SCK": Gpio(SPI_GPIOS["SCK"]),
    }  # fmt: skip
    for physical, net in NETLIST:
        assert nets[net] == Gpio(HEADER[physical]), net
```
Run: `.venv\Scripts\python -m pytest tests/model/test_netlist.py -v`
Expected: 1 passed.

- [ ] **Step 8: Commit**

```
git add keycardsim/model/limits.py keycardsim/model/pins.py tests/model
git commit -m "Add system size limit and pin plan for 1 to 20 doors"
```

---

### Task 4: In-memory store

**Files:**
- Create: `keycardsim/model/store.py`
- Test: `tests/model/test_store.py`

**Interfaces:**
- Consumes: records from Task 2.
- Produces:
  - Constants and helpers: `UNKNOWN_UID = "DEADBEEF"`, `normalize_uid(uid: str) -> str`, `default_door_name(door_id: int) -> str`, `starting_cards(doors: int) -> list[Card]`.
  - `Store(doors: int)`:
    - doors: `doors() -> list[Door]`, `door(door_id) -> Door`, `rename_door(door_id, name)`
    - cards: `cards() -> list[Card]`, `card(uid) -> Card | None`, `add_card(uid, label, role, door_id) -> Card`, `revoke_card(uid)`, `assign_card(uid, door_id)`, `rename_card(uid, label)`
    - log: `add_entry(time, door_id, uid, verdict, frame) -> LogEntry`, `log() -> list[LogEntry]`
    - emergencies: `add_emergency(time, active, actor)`, `emergencies() -> list[EmergencyEvent]`
  - Every bad input raises `ValueError`.

- [ ] **Step 1: Write the failing tests**

`tests/model/test_store.py`:
```python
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
```

- [ ] **Step 2: Run the tests to see them fail**

Run: `.venv\Scripts\python -m pytest tests/model/test_store.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'keycardsim.model.store'`.

- [ ] **Step 3: Write the store**

`keycardsim/model/store.py`:
```python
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
```

- [ ] **Step 4: Run tests, lint and types**

Run: `.venv\Scripts\python -m pytest tests/model/test_store.py -v; .venv\Scripts\python -m ruff check .; .venv\Scripts\python -m mypy`
Expected: all passed; ruff and mypy clean.

- [ ] **Step 5: Commit**

```
git add keycardsim/model/store.py tests/model/test_store.py
git commit -m "Add in-memory store with starting cards"
```

---

### Task 5: Devices

**Files:**
- Create: `keycardsim/model/devices.py`
- Test: `tests/model/test_devices.py`

**Interfaces:**
- Consumes: `Clock` (Task 1); `Gpio`, `BUTTON_GPIO`, `DoorPins`, `Output`, `PinLevels` (Task 3); `Frame` (Task 2).
- Produces:
  - `DiodeMode(CORRECT, MISSING, BACKWARDS)`.
  - `Reader(clock)`: `place(uid, seconds)`, `card() -> str | None`, `read_uid() -> str | None`, `disturb()`, `reinit()`, and attributes `deaf: bool`, `disturbed_at: float | None`, `reinit_at: float | None`.
  - `Button(levels)`: `press()`, `release()`, property `pressed`.
  - `Camera()`: `capture(door_name, time, uid) -> Frame`, attribute `photos: int`.
  - `Mcp23017(address)`: `record_write(now)`, attributes `writes: int`, `last_write: float | None`.
  - `relay_energized(levels: Mapping[Output, bool], pins: DoorPins) -> bool`; `supply_shorted(diode: DiodeMode, any_relay_closed: bool) -> bool`.

- [ ] **Step 1: Write the failing tests**

`tests/model/test_devices.py`:
```python
from keycardsim.model.clock import Clock
from keycardsim.model.devices import (
    Button,
    Camera,
    DiodeMode,
    Mcp23017,
    Reader,
    relay_energized,
    supply_shorted,
)
from keycardsim.model.pins import PinLevels, Wiring, build_pin_plan
from keycardsim.model.records import Frame


def test_reader_reads_a_card_while_it_is_on_the_reader() -> None:
    clock = Clock()
    reader = Reader(clock)
    assert reader.read_uid() is None
    reader.place("3E640E07", 0.5)
    clock.advance(0.4)
    assert reader.read_uid() == "3E640E07"
    clock.advance(0.2)
    assert reader.read_uid() is None


def test_disturbed_reader_is_deaf_until_reinit() -> None:
    clock = Clock()
    reader = Reader(clock)
    reader.place("3E640E07", 5.0)
    clock.advance(1.0)
    reader.disturb()
    assert reader.read_uid() is None
    assert reader.card() == "3E640E07"
    assert reader.disturbed_at == 1.0
    clock.advance(0.3)
    reader.reinit()
    assert reader.read_uid() == "3E640E07"
    assert reader.reinit_at == 1.3


def test_button_pulls_gpio22_low_while_pressed() -> None:
    button = Button(PinLevels(build_pin_plan(1, Wiring.DIRECT)))
    assert not button.pressed
    button.press()
    assert button.pressed
    button.release()
    assert not button.pressed


def test_camera_returns_a_frame_and_counts_photos() -> None:
    camera = Camera()
    assert camera.capture("Room 101", 2.5, "DEADBEEF") == Frame("Room 101", 2.5, "DEADBEEF")
    assert camera.photos == 1


def test_expander_counts_writes() -> None:
    chip = Mcp23017(0x20)
    chip.record_write(1.5)
    chip.record_write(2.0)
    assert (chip.writes, chip.last_write) == (2, 2.0)


def test_relay_is_energized_while_its_input_is_low() -> None:
    plan = build_pin_plan(1, Wiring.DIRECT)
    levels = PinLevels(plan)
    assert not relay_energized(levels.snapshot(), plan.doors[1])
    levels.set_output(plan.doors[1].relay, False)
    assert relay_energized(levels.snapshot(), plan.doors[1])


def test_only_a_backwards_diode_with_a_closed_relay_shorts_the_supply() -> None:
    assert supply_shorted(DiodeMode.BACKWARDS, True)
    assert not supply_shorted(DiodeMode.BACKWARDS, False)
    assert not supply_shorted(DiodeMode.MISSING, True)
    assert not supply_shorted(DiodeMode.CORRECT, True)
```

- [ ] **Step 2: Run the tests to see them fail**

Run: `.venv\Scripts\python -m pytest tests/model/test_devices.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'keycardsim.model.devices'`.

- [ ] **Step 3: Write the devices**

`keycardsim/model/devices.py`:
```python
"""Simulated parts: RC522 readers, button, cameras, MCP23017, relays and the 12 V side."""

from collections.abc import Mapping
from enum import StrEnum

from keycardsim.model.clock import Clock
from keycardsim.model.pins import BUTTON_GPIO, DoorPins, Gpio, Output, PinLevels
from keycardsim.model.records import Frame


class DiodeMode(StrEnum):
    CORRECT = "correct"
    MISSING = "missing"
    BACKWARDS = "backwards"


class Reader:
    """RC522: reads the card on it unless lock switching has made it deaf."""

    def __init__(self, clock: Clock) -> None:
        self._clock = clock
        self._uid: str | None = None
        self._until = 0.0
        self.deaf = False
        self.disturbed_at: float | None = None
        self.reinit_at: float | None = None

    def place(self, uid: str, seconds: float) -> None:
        self._uid = uid
        self._until = self._clock.now + seconds

    def card(self) -> str | None:
        if self._uid is None or self._clock.now >= self._until:
            return None
        return self._uid

    def read_uid(self) -> str | None:
        return None if self.deaf else self.card()

    def disturb(self) -> None:
        self.deaf = True
        self.disturbed_at = self._clock.now

    def reinit(self) -> None:
        self.deaf = False
        self.reinit_at = self._clock.now


class Button:
    """Emergency button between GPIO22 (pull-up) and GND."""

    def __init__(self, levels: PinLevels) -> None:
        self._levels = levels
        self._pin = Gpio(BUTTON_GPIO)

    def press(self) -> None:
        self._levels.set_input(self._pin, False)

    def release(self) -> None:
        self._levels.set_input(self._pin, True)

    @property
    def pressed(self) -> bool:
        return not self._levels.get(self._pin)


class Camera:
    """USB webcam, opened only to take a photo."""

    def __init__(self) -> None:
        self.photos = 0

    def capture(self, door_name: str, time: float, uid: str) -> Frame:
        self.photos += 1
        return Frame(door_name, time, uid)


class Mcp23017:
    """I2C I/O expander. Its output levels live in PinLevels; it counts writes for the drawing."""

    def __init__(self, address: int) -> None:
        self.address = address
        self.writes = 0
        self.last_write: float | None = None

    def record_write(self, now: float) -> None:
        self.writes += 1
        self.last_write = now


def relay_energized(levels: Mapping[Output, bool], pins: DoorPins) -> bool:
    """Active low: the relay pulls in while its input is low."""
    return not levels[pins.relay]


def supply_shorted(diode: DiodeMode, any_relay_closed: bool) -> bool:
    """A backwards diode across a lock shorts the 12 V adapter as soon as a relay closes."""
    return diode is DiodeMode.BACKWARDS and any_relay_closed
```

- [ ] **Step 4: Run tests, lint and types**

Run: `.venv\Scripts\python -m pytest tests/model/test_devices.py -v; .venv\Scripts\python -m ruff check .; .venv\Scripts\python -m mypy`
Expected: 7 passed; ruff and mypy clean.

- [ ] **Step 5: Commit**

```
git add keycardsim/model/devices.py tests/model/test_devices.py
git commit -m "Add simulated readers, button, cameras, expanders and relay helpers"
```

---

### Task 6: The Pi program

**Files:**
- Create: `keycardsim/model/pi.py`
- Test: `tests/model/test_pi.py`

**Interfaces:**
- Consumes: Tasks 1 to 5.
- Produces:
  - Constants: `STEP_SECONDS = 0.05`, `UNLOCK_SECONDS = 3.0`, `DEBOUNCE_SECONDS = 2.0`, `DENY_LED_SECONDS = 2.0`, `EMERGENCY_MAX_SECONDS = 15.0`, `BUTTON_DEBOUNCE_SECONDS = 0.05`, `REINIT_DELAY_SECONDS = 0.3`.
  - `PiProgram(clock, plan, levels, readers: dict[int, Reader], cameras: dict[int, Camera], expanders: list[Mcp23017], store)`:
    - methods: `start()`, `step()`, `set_emergency(active: bool, actor: str)`
    - attributes: `emergency: bool`, `interference: bool` (default False), `reinit_fix: bool` (default True), `released_at: dict[int, float]`

- [ ] **Step 1: Write the failing tests**

`tests/model/test_pi.py`:
```python
from dataclasses import dataclass

import pytest

from keycardsim.model.clock import Clock
from keycardsim.model.devices import Camera, Mcp23017, Reader
from keycardsim.model.pi import PiProgram
from keycardsim.model.pins import (
    BUTTON_GPIO,
    EXPANDER_BASE_ADDRESS,
    ExpanderPin,
    Gpio,
    Output,
    PinLevels,
    Wiring,
    build_pin_plan,
)
from keycardsim.model.records import Frame, Reason
from keycardsim.model.store import Store

RELAY1, GREEN1, RED1, RELAY2 = Gpio(17), Gpio(5), Gpio(6), Gpio(27)
BUTTON = Gpio(BUTTON_GPIO)


@dataclass
class Bench:
    clock: Clock
    levels: PinLevels
    readers: dict[int, Reader]
    cameras: dict[int, Camera]
    expanders: list[Mcp23017]
    store: Store
    pi: PiProgram

    def tap(self, uid: str, door_id: int, seconds: float = 0.5) -> None:
        self.readers[door_id].place(uid, seconds)

    def level(self, pin: Output) -> bool:
        return self.levels.get(pin)

    def press(self) -> None:
        self.levels.set_input(BUTTON, False)
        self.clock.advance(0.1)
        self.levels.set_input(BUTTON, True)
        self.clock.advance(0.1)


def bench(doors: int = 2, wiring: Wiring = Wiring.DIRECT) -> Bench:
    clock = Clock()
    plan = build_pin_plan(doors, wiring)
    levels = PinLevels(plan)
    readers = {d: Reader(clock) for d in plan.doors}
    cameras = {d: Camera() for d in plan.doors}
    expanders = [Mcp23017(EXPANDER_BASE_ADDRESS + i) for i in range(plan.expanders)]
    store = Store(doors)
    pi = PiProgram(clock, plan, levels, readers, cameras, expanders, store)
    pi.start()
    return Bench(clock, levels, readers, cameras, expanders, store, pi)


def test_own_card_unlocks_for_three_seconds() -> None:
    b = bench()
    b.tap("3E640E07", 1)
    b.clock.advance(0.1)
    assert b.level(RELAY1) is False and b.level(GREEN1) is True
    b.clock.advance(2.8)
    assert b.level(RELAY1) is False
    b.clock.advance(0.3)
    assert b.level(RELAY1) is True and b.level(GREEN1) is False
    assert [e.reason for e in b.store.log()] == [Reason.GRANTED]


def test_wrong_door_lights_red_for_two_seconds_and_takes_a_photo() -> None:
    b = bench()
    b.tap("5A641007", 1)
    b.clock.advance(0.1)
    assert b.level(RED1) is True and b.level(RELAY1) is True
    b.clock.advance(1.8)
    assert b.level(RED1) is True
    b.clock.advance(0.3)
    assert b.level(RED1) is False
    entry = b.store.log()[0]
    assert entry.reason is Reason.WRONG_DOOR
    assert entry.frame == Frame("Room 101", entry.time, "5A641007")
    assert b.cameras[1].photos == 1


def test_a_card_held_on_the_reader_counts_once() -> None:
    b = bench()
    b.tap("3E640E07", 1, seconds=5.0)
    b.clock.advance(5.5)
    assert len(b.store.log()) == 1


def test_same_card_within_two_seconds_is_ignored() -> None:
    b = bench()
    b.tap("3E640E07", 1)
    b.clock.advance(1.0)
    b.tap("3E640E07", 1)
    b.clock.advance(3.0)
    assert len(b.store.log()) == 1
    b.tap("3E640E07", 1)
    b.clock.advance(1.0)
    assert len(b.store.log()) == 2


def test_another_unlock_during_the_pulse_extends_it() -> None:
    b = bench()
    b.tap("3E640E07", 1)
    b.clock.advance(2.0)
    b.tap("AD000001", 1)
    b.clock.advance(2.5)
    assert b.level(RELAY1) is False
    b.clock.advance(0.8)
    assert b.level(RELAY1) is True
    assert [e.reason for e in b.store.log()] == [Reason.GRANTED, Reason.ADMIN]


def test_a_new_deny_restarts_the_red_led() -> None:
    b = bench()
    b.tap("DEADBEEF", 1)
    b.clock.advance(1.5)
    b.tap("5A641007", 1)
    b.clock.advance(1.5)
    assert b.level(RED1) is True
    b.clock.advance(0.7)
    assert b.level(RED1) is False


def test_button_toggles_emergency() -> None:
    b = bench()
    b.press()
    assert b.pi.emergency
    assert b.level(RELAY1) is False and b.level(RELAY2) is False
    b.press()
    assert not b.pi.emergency
    assert b.level(RELAY1) is True and b.level(RELAY2) is True
    assert [(e.active, e.actor) for e in b.store.emergencies()] == [
        (True, "button"),
        (False, "button"),
    ]


def test_holding_the_button_counts_once() -> None:
    b = bench()
    b.levels.set_input(BUTTON, False)
    b.clock.advance(2.0)
    assert b.pi.emergency


def test_emergency_releases_locks_after_15_seconds_but_stays_active() -> None:
    b = bench()
    b.pi.set_emergency(True, "app")
    b.clock.advance(14.9)
    assert b.level(RELAY1) is False
    b.clock.advance(0.2)
    assert b.level(RELAY1) is True
    assert b.pi.emergency
    b.tap("DEADBEEF", 2)
    b.clock.advance(0.1)
    assert b.store.log()[-1].reason is Reason.EMERGENCY
    assert b.level(RELAY2) is False


def test_emergency_off_releases_at_once() -> None:
    b = bench()
    b.pi.set_emergency(True, "app")
    b.clock.advance(1.0)
    b.pi.set_emergency(False, "app")
    assert b.level(RELAY1) is True and b.level(RELAY2) is True
    assert b.pi.released_at == {1: 1.0, 2: 1.0}


def test_setting_the_same_emergency_state_raises() -> None:
    with pytest.raises(ValueError):
        bench().pi.set_emergency(False, "app")


def test_interference_without_the_fix_leaves_readers_deaf() -> None:
    b = bench()
    b.pi.interference = True
    b.pi.reinit_fix = False
    b.tap("3E640E07", 1)
    b.clock.advance(0.1)
    assert b.readers[2].deaf
    b.tap("5A641007", 2)
    b.clock.advance(1.0)
    assert len(b.store.log()) == 1


def test_reinit_fix_brings_readers_back_after_0_3_seconds() -> None:
    b = bench()
    b.pi.interference = True
    b.tap("3E640E07", 1)
    b.clock.advance(0.1)
    assert b.readers[2].deaf
    b.clock.advance(0.3)
    assert not b.readers[2].deaf
    b.tap("5A641007", 2)
    b.clock.advance(0.2)
    assert len(b.store.log()) == 2


def test_expander_door_is_driven_through_the_mcp23017() -> None:
    b = bench(3, Wiring.EXPANDER)
    b.tap("A1000103", 3)
    b.clock.advance(0.1)
    assert b.level(ExpanderPin(0, 1)) is False  # relay, active low
    assert b.level(ExpanderPin(0, 2)) is True  # green
    assert b.expanders[0].writes == 2
    assert b.expanders[0].last_write == pytest.approx(0.05)
```

- [ ] **Step 2: Run the tests to see them fail**

Run: `.venv\Scripts\python -m pytest tests/model/test_pi.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'keycardsim.model.pi'`.

- [ ] **Step 3: Write the Pi program**

`keycardsim/model/pi.py`:
```python
"""The Pi's door program: polls readers, applies the rules and drives pins (spec §3.7)."""

from keycardsim.model.clock import Clock, Timer
from keycardsim.model.devices import Camera, Mcp23017, Reader
from keycardsim.model.pins import BUTTON_GPIO, ExpanderPin, Gpio, Output, PinLevels, PinPlan
from keycardsim.model.records import Decision
from keycardsim.model.rules import decide
from keycardsim.model.store import Store

STEP_SECONDS = 0.05
UNLOCK_SECONDS = 3.0
DEBOUNCE_SECONDS = 2.0
DENY_LED_SECONDS = 2.0
EMERGENCY_MAX_SECONDS = 15.0
BUTTON_DEBOUNCE_SECONDS = 0.05
REINIT_DELAY_SECONDS = 0.3


class PiProgram:
    def __init__(
        self,
        clock: Clock,
        plan: PinPlan,
        levels: PinLevels,
        readers: dict[int, Reader],
        cameras: dict[int, Camera],
        expanders: list[Mcp23017],
        store: Store,
    ) -> None:
        self._clock = clock
        self._plan = plan
        self._levels = levels
        self._readers = readers
        self._cameras = cameras
        self._expanders = expanders
        self._store = store
        self.emergency = False
        self.interference = False
        self.reinit_fix = True
        self.released_at: dict[int, float] = {}
        self._seen: dict[tuple[int, str], float] = {}
        self._unlock_ends: dict[int, float] = {}
        self._unlock_timers: dict[int, Timer] = {}
        self._red_timers: dict[int, Timer] = {}
        self._reinit_timer: Timer | None = None
        self._button_low = False
        self._last_press = float("-inf")

    def start(self) -> None:
        self._clock.call_later(STEP_SECONDS, self._tick)

    def step(self) -> None:
        self._check_button()
        for door_id, reader in self._readers.items():
            uid = reader.read_uid()
            if uid is not None:
                self._on_card(door_id, uid)

    def set_emergency(self, active: bool, actor: str) -> None:
        if active == self.emergency:
            raise ValueError(f"emergency is already {'on' if active else 'off'}")
        self.emergency = active
        self._store.add_emergency(self._clock.now, active, actor)
        for door_id in self._plan.doors:
            if active:
                self._pulse(door_id, EMERGENCY_MAX_SECONDS)
            elif door_id in self._unlock_ends:
                self._unlock_timers[door_id].cancel()
                self._release(door_id)

    def _tick(self) -> None:
        self.step()
        self._clock.call_later(STEP_SECONDS, self._tick)

    def _check_button(self) -> None:
        low = not self._levels.get(Gpio(BUTTON_GPIO))
        falling = low and not self._button_low
        self._button_low = low
        if falling and self._clock.now - self._last_press >= BUTTON_DEBOUNCE_SECONDS:
            self._last_press = self._clock.now
            self.set_emergency(not self.emergency, "button")

    def _on_card(self, door_id: int, uid: str) -> None:
        key = (door_id, uid)
        last = self._seen.get(key)
        self._seen[key] = self._clock.now  # every read refreshes: a held card counts once
        if last is not None and self._clock.now - last < DEBOUNCE_SECONDS:
            return
        verdict = decide(self._store.card(uid), door_id, self.emergency)
        frame = None
        if verdict.photo:
            name = self._store.door(door_id).name
            frame = self._cameras[door_id].capture(name, self._clock.now, uid)
        self._store.add_entry(self._clock.now, door_id, uid, verdict, frame)
        if verdict.decision is Decision.UNLOCK:
            self._pulse(door_id, UNLOCK_SECONDS)
        else:
            self._flash_red(door_id)

    def _pulse(self, door_id: int, seconds: float) -> None:
        end = self._clock.now + seconds
        current = self._unlock_ends.get(door_id)
        if current is not None:
            if end <= current:
                return
            self._unlock_timers[door_id].cancel()
        self._unlock_ends[door_id] = end
        self._unlock_timers[door_id] = self._clock.call_later(
            seconds, lambda: self._release(door_id)
        )
        if current is None:
            pins = self._plan.doors[door_id]
            self._write(pins.relay, False)  # active low: low pulls the relay in
            self._write(pins.green, True)
            self._relay_changed()

    def _release(self, door_id: int) -> None:
        pins = self._plan.doors[door_id]
        self._write(pins.relay, True)
        self._write(pins.green, False)
        del self._unlock_ends[door_id]
        del self._unlock_timers[door_id]
        self.released_at[door_id] = self._clock.now
        self._relay_changed()

    def _flash_red(self, door_id: int) -> None:
        if door_id in self._red_timers:
            self._red_timers[door_id].cancel()
        self._write(self._plan.doors[door_id].red, True)
        self._red_timers[door_id] = self._clock.call_later(
            DENY_LED_SECONDS, lambda: self._red_off(door_id)
        )

    def _red_off(self, door_id: int) -> None:
        del self._red_timers[door_id]
        self._write(self._plan.doors[door_id].red, False)

    def _relay_changed(self) -> None:
        if self.interference:
            for reader in self._readers.values():
                reader.disturb()
        if self.reinit_fix:
            if self._reinit_timer is not None:
                self._reinit_timer.cancel()
            self._reinit_timer = self._clock.call_later(
                REINIT_DELAY_SECONDS, self._reinit_readers
            )

    def _reinit_readers(self) -> None:
        self._reinit_timer = None
        for reader in self._readers.values():
            reader.reinit()

    def _write(self, pin: Output, level: bool) -> None:
        if self._levels.get(pin) == level:
            return
        self._levels.set_output(pin, level)
        if isinstance(pin, ExpanderPin):
            self._expanders[pin.chip].record_write(self._clock.now)
```

- [ ] **Step 4: Run tests, lint and types**

Run: `.venv\Scripts\python -m pytest tests/model -v; .venv\Scripts\python -m ruff check .; .venv\Scripts\python -m mypy`
Expected: all passed; ruff and mypy clean.

- [ ] **Step 5: Commit**

```
git add keycardsim/model/pi.py tests/model/test_pi.py
git commit -m "Add the Pi door program: rules, timing, button toggle and reader re-init"
```

---

### Task 7: Electrical model

**Files:**
- Create: `keycardsim/model/parts.py`, `keycardsim/model/electrical.py`
- Test: `tests/model/test_electrical.py`

**Interfaces:**
- Consumes: `PinPlan`, `Gpio`, `ExpanderPin`, `Output`, `build_pin_plan`, `PinLevels` (Task 3); `DiodeMode`, `relay_energized`, `supply_shorted` (Task 5).
- Produces:
  - `Status(OK, FLAGGED, NOTE)`.
  - Frozen `Check(name, status, now, worst, reason, suggestion)`.
  - Frozen `Rails(amps_12v, amps_5v, ma_3v3, gpio_total_ma, gpio_max_pin_ma, expander_max_pin_ma, expander_max_chip_ma)`.
  - Frozen `ElectricalReport(now: Rails, worst: Rails, shorted: bool, lock_amps: dict[int, float], output_ma: dict[Output, float], checks: list[Check])`.
  - Frozen `Release(mode, stop_seconds: float | None, contact_volts: float | None, summary: str)`.
  - Functions: `led_ma(color: str) -> float`, `compute(plan, levels: Mapping[Output, bool], diode) -> ElectricalReport`, `supply_size(amps) -> float`, `release(mode) -> Release`, `release_stop_seconds() -> float`, `release_current(t: float) -> float`.
  - Check names, exactly: `"GPIO pins"`, `"GPIO current"`, `"12 V supply"`, `"5 V supply"`, `"3.3 V rail"`, `"Expander current"` (only with expanders), `"Flyback diodes"`, `"USB cameras"`, `"Card polling"`, `"Reader wiring"`.

- [ ] **Step 1: Write the failing tests**

`tests/model/test_electrical.py`:
```python
import pytest

from keycardsim.model.devices import DiodeMode
from keycardsim.model.electrical import (
    Check,
    ElectricalReport,
    Status,
    compute,
    led_ma,
    release,
    release_current,
    supply_size,
)
from keycardsim.model.pins import Gpio, Output, PinLevels, PinPlan, Wiring, build_pin_plan


def idle(plan: PinPlan) -> dict[Output, bool]:
    return PinLevels(plan).snapshot()


def checks(report: ElectricalReport) -> dict[str, Check]:
    return {check.name: check for check in report.checks}


def test_led_currents() -> None:
    assert led_ma("green") == pytest.approx(5.4545, abs=1e-3)
    assert led_ma("red") == pytest.approx(5.9091, abs=1e-3)


def test_two_idle_doors_like_the_real_rig() -> None:
    plan = build_pin_plan(2, Wiring.DIRECT)
    report = compute(plan, idle(plan), DiodeMode.CORRECT)
    assert report.now.amps_12v == 0.0
    assert report.now.ma_3v3 == pytest.approx(27.0)
    assert report.worst.amps_12v == pytest.approx(1.6)
    assert report.worst.amps_5v == pytest.approx(1.744)
    assert report.worst.ma_3v3 == pytest.approx(31.2)
    found = checks(report)
    assert found["12 V supply"].status is Status.FLAGGED
    assert found["12 V supply"].suggestion == "Use a 12 V supply of at least 2 A"
    assert found["5 V supply"].status is Status.OK
    assert found["3.3 V rail"].status is Status.OK
    assert found["GPIO pins"].status is Status.OK
    assert found["GPIO current"].status is Status.OK
    assert found["USB cameras"].status is Status.OK
    assert found["Flyback diodes"].status is Status.OK
    assert found["Reader wiring"].status is Status.NOTE
    assert "Expander current" not in found


def test_an_open_lock_draws_0_8_amps() -> None:
    plan = build_pin_plan(2, Wiring.DIRECT)
    levels = idle(plan)
    levels[Gpio(17)] = False
    levels[Gpio(5)] = True
    report = compute(plan, levels, DiodeMode.CORRECT)
    assert report.lock_amps == {1: 0.8, 2: 0.0}
    assert report.now.amps_12v == pytest.approx(0.8)
    assert report.output_ma[Gpio(5)] == pytest.approx(led_ma("green"))
    assert report.output_ma[Gpio(17)] == pytest.approx(2.1)


def test_backwards_diode_shorts_the_supply_when_a_relay_closes() -> None:
    plan = build_pin_plan(2, Wiring.DIRECT)
    levels = idle(plan)
    levels[Gpio(17)] = False
    report = compute(plan, levels, DiodeMode.BACKWARDS)
    assert report.shorted
    assert report.lock_amps[1] == 0.0
    assert checks(report)["12 V supply"].now == "short circuit"
    assert checks(report)["Flyback diodes"].status is Status.FLAGGED


def test_backwards_diode_with_every_relay_open_is_not_a_short_yet() -> None:
    plan = build_pin_plan(2, Wiring.DIRECT)
    report = compute(plan, idle(plan), DiodeMode.BACKWARDS)
    assert not report.shorted
    assert checks(report)["Flyback diodes"].status is Status.FLAGGED


def test_missing_diode_is_flagged() -> None:
    plan = build_pin_plan(1, Wiring.DIRECT)
    found = checks(compute(plan, idle(plan), DiodeMode.MISSING))
    assert found["Flyback diodes"].status is Status.FLAGGED
    assert "arcs" in found["Flyback diodes"].reason


def test_the_3v3_flag_appears_at_four_direct_doors() -> None:
    three = build_pin_plan(3, Wiring.DIRECT)
    four = build_pin_plan(4, Wiring.DIRECT)
    assert checks(compute(three, idle(three), DiodeMode.CORRECT))["3.3 V rail"].status is Status.OK
    report = compute(four, idle(four), DiodeMode.CORRECT)
    assert report.worst.ma_3v3 == pytest.approx(62.4)
    assert checks(report)["3.3 V rail"].status is Status.FLAGGED


def test_twenty_doors() -> None:
    plan = build_pin_plan(20, Wiring.EXPANDER)
    report = compute(plan, idle(plan), DiodeMode.CORRECT)
    found = checks(report)
    assert report.worst.amps_5v == pytest.approx(3.44)
    assert found["5 V supply"].status is Status.FLAGGED
    assert found["12 V supply"].suggestion == "Use a 12 V supply of at least 20 A"
    assert found["USB cameras"].status is Status.FLAGGED
    assert found["Card polling"].status is Status.OK
    assert found["Card polling"].now == "100 ms a round"
    assert found["GPIO pins"].status is Status.OK
    assert found["Expander current"].status is Status.OK


def test_five_direct_doors_flag_the_uart_and_i2c_pins() -> None:
    direct = build_pin_plan(5, Wiring.DIRECT)
    expander = build_pin_plan(5, Wiring.EXPANDER)
    flagged = checks(compute(direct, idle(direct), DiodeMode.CORRECT))["GPIO pins"]
    assert flagged.status is Status.FLAGGED
    assert "2, 3, 14, 15" in flagged.reason
    ok = checks(compute(expander, idle(expander), DiodeMode.CORRECT))["GPIO pins"]
    assert ok.status is Status.OK


def test_supply_size() -> None:
    assert supply_size(1.6) == 2.0
    assert supply_size(16.0) == 20.0
    with pytest.raises(ValueError):
        supply_size(40.0)


def test_release_with_the_diode_fitted_correctly() -> None:
    rel = release(DiodeMode.CORRECT)
    assert rel.stop_seconds == pytest.approx(0.008875, abs=1e-5)
    assert rel.contact_volts == pytest.approx(12.9)
    assert release_current(0.0) == pytest.approx(0.8)
    assert 0.0 < release_current(0.004) < 0.8
    assert release_current(rel.stop_seconds) == 0.0


@pytest.mark.parametrize("mode", [DiodeMode.MISSING, DiodeMode.BACKWARDS])
def test_release_without_a_working_diode_has_no_curve(mode: DiodeMode) -> None:
    rel = release(mode)
    assert rel.stop_seconds is None and rel.contact_volts is None
    assert rel.summary
```

- [ ] **Step 2: Run the tests to see them fail**

Run: `.venv\Scripts\python -m pytest tests/model/test_electrical.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'keycardsim.model.electrical'`.

- [ ] **Step 3: Write the constants**

`keycardsim/model/parts.py`:
```python
"""Electrical constants (spec §3.8). Each line says where its value comes from."""

LOCK_VOLTS = 12.0  # seller listing: 9.6 W at 0.8 A
LOCK_AMPS = 0.8  # seller listing maximum
LOCK_OHMS = LOCK_VOLTS / LOCK_AMPS  # 15 ohm
LOCK_HENRY = 0.05  # assumed, as in reference/falstad
ADAPTER_12V_AMPS = 1.5  # adapter label
STANDARD_12V_AMPS = (1.5, 2.0, 3.0, 5.0, 10.0, 15.0, 20.0, 30.0)  # common adapter sizes
DIODE_DROP_VOLTS = 0.9  # 1N4007 typical
DIODE_RATING_AMPS = 1.0  # 1N4007 average forward current
ARC_VOLTS = 300.0  # air breaks down across a small gap near this
RAIL_3V3_VOLTS = 3.3
LED_DROP_VOLTS = {"green": 2.1, "red": 2.0}  # assumed typical
LED_OHMS = 220.0  # as built
GPIO_PIN_LIMIT_MA = 16.0  # Raspberry Pi GPIO documentation
GPIO_TOTAL_LIMIT_MA = 50.0  # Raspberry Pi GPIO documentation
MCP_PIN_LIMIT_MA = 25.0  # Microchip MCP23017 datasheet
MCP_CHIP_LIMIT_MA = 150.0  # Microchip MCP23017 datasheet
MCP_SUPPLY_MA = 1.0  # MCP23017 datasheet typical
RELAY_COIL_MA = 72.0  # SRD-05VDC-SL-C typical
RELAY_INPUT_MA = (3.3 - 1.2) / 1.0  # assumed: optocoupler drop 1.2 V over a 1 kOhm resistor
READER_MA = 13.5  # NXP MFRC522 datasheet typical (6.5 mA digital + 7 mA analog)
RAIL_3V3_LIMIT_MA = 50.0  # eLinux figure, disputed: shown as assumed
PI_SUPPLY_AMPS = 3.0  # official Pi 4 power supply
PI_OWN_AMPS = 1.2  # assumed, Pi 4 under load
CAMERA_AMPS = 0.2  # assumed, one USB webcam
USB_PORTS = 4  # Pi 4: 2 x USB 3, 2 x USB 2
POLL_MS_PER_READER = 5.0  # assumed: one RC522 request and anticollision
POLL_ROUND_LIMIT_MS = 250.0  # a 0.5 s tap must be seen at least twice
```

- [ ] **Step 4: Write the electrical model**

`keycardsim/model/electrical.py`:
```python
"""Currents, power budgets and limit checks worked out from pin levels (spec §3.8)."""

import math
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum

from keycardsim.model import parts
from keycardsim.model.devices import DiodeMode, relay_energized, supply_shorted
from keycardsim.model.pins import ExpanderPin, Gpio, Output, PinPlan


class Status(StrEnum):
    OK = "ok"
    FLAGGED = "flagged"
    NOTE = "note"


@dataclass(frozen=True)
class Check:
    name: str
    status: Status
    now: str
    worst: str
    reason: str
    suggestion: str


@dataclass(frozen=True)
class Rails:
    amps_12v: float
    amps_5v: float
    ma_3v3: float
    gpio_total_ma: float
    gpio_max_pin_ma: float
    expander_max_pin_ma: float
    expander_max_chip_ma: float


@dataclass(frozen=True)
class ElectricalReport:
    now: Rails
    worst: Rails
    shorted: bool
    lock_amps: dict[int, float]
    output_ma: dict[Output, float]
    checks: list[Check]


@dataclass(frozen=True)
class Release:
    mode: DiodeMode
    stop_seconds: float | None
    contact_volts: float | None
    summary: str


def led_ma(color: str) -> float:
    return (parts.RAIL_3V3_VOLTS - parts.LED_DROP_VOLTS[color]) / parts.LED_OHMS * 1000


def output_currents(plan: PinPlan, levels: Mapping[Output, bool]) -> dict[Output, float]:
    """Current through each driven output: relay inputs sink, LEDs source."""
    currents: dict[Output, float] = {}
    for pins in plan.doors.values():
        if relay_energized(levels, pins):
            currents[pins.relay] = parts.RELAY_INPUT_MA
        if levels[pins.green]:
            currents[pins.green] = led_ma("green")
        if levels[pins.red]:
            currents[pins.red] = led_ma("red")
    return currents


def rails(plan: PinPlan, levels: Mapping[Output, bool], diode: DiodeMode) -> Rails:
    closed = sum(1 for pins in plan.doors.values() if relay_energized(levels, pins))
    shorted = supply_shorted(diode, closed > 0)
    currents = output_currents(plan, levels)
    relays = {pins.relay for pins in plan.doors.values()}
    gpio = [ma for pin, ma in currents.items() if isinstance(pin, Gpio)]
    expander_pins = [ma for pin, ma in currents.items() if isinstance(pin, ExpanderPin)]
    chips: dict[int, float] = {}
    expander_leds = 0.0
    for pin, ma in currents.items():
        if isinstance(pin, ExpanderPin):
            chips[pin.chip] = chips.get(pin.chip, 0.0) + ma
            if pin not in relays:
                expander_leds += ma
    doors = len(plan.doors)
    return Rails(
        amps_12v=0.0 if shorted else parts.LOCK_AMPS * closed,
        amps_5v=parts.PI_OWN_AMPS
        + parts.RELAY_COIL_MA / 1000 * closed
        + parts.CAMERA_AMPS * min(doors, parts.USB_PORTS),
        ma_3v3=parts.READER_MA * doors
        + parts.RELAY_INPUT_MA * closed
        + parts.MCP_SUPPLY_MA * plan.expanders
        + expander_leds,
        gpio_total_ma=sum(gpio),
        gpio_max_pin_ma=max(gpio, default=0.0),
        expander_max_pin_ma=max(expander_pins, default=0.0),
        expander_max_chip_ma=max(chips.values(), default=0.0),
    )


def worst_levels(plan: PinPlan, levels: Mapping[Output, bool]) -> dict[Output, bool]:
    """Emergency with every lock on: every relay in, every green LED lit."""
    worst = dict(levels)
    for pins in plan.doors.values():
        worst[pins.relay] = False
        worst[pins.green] = True
        worst[pins.red] = False
    return worst


def compute(plan: PinPlan, levels: Mapping[Output, bool], diode: DiodeMode) -> ElectricalReport:
    closed = {d: relay_energized(levels, pins) for d, pins in plan.doors.items()}
    shorted = supply_shorted(diode, any(closed.values()))
    now = rails(plan, levels, diode)
    worst = rails(plan, worst_levels(plan, levels), DiodeMode.CORRECT)
    lock_amps = {d: parts.LOCK_AMPS if on and not shorted else 0.0 for d, on in closed.items()}
    found = [
        _gpio_pins(plan),
        _gpio_current(now, worst),
        _supply_12v(now, worst, shorted),
        _supply_5v(now, worst),
        _rail_3v3(now, worst),
    ]
    if plan.expanders:
        found.append(_expander_current(now, worst))
    found += [_diodes(diode), _cameras(len(plan.doors)), _polling(len(plan.doors)), _wiring_note()]
    return ElectricalReport(now, worst, shorted, lock_amps, output_currents(plan, levels), found)


def supply_size(amps: float) -> float:
    for size in parts.STANDARD_12V_AMPS:
        if size >= amps:
            return size
    raise ValueError(f"no standard 12 V supply for {amps:.1f} A")


def _status(bad: bool) -> Status:
    return Status.FLAGGED if bad else Status.OK


def _gpio_pins(plan: PinPlan) -> Check:
    text = f"{len(plan.used_gpios())} used, {len(plan.free_gpios())} free"
    special = plan.special_pins_used()
    if special:
        pins = ", ".join(map(str, special))
        reason = f"Doors use the UART/I2C pins (GPIO {pins}): serial console off, I2C pull-ups"
        return Check("GPIO pins", Status.FLAGGED, text, text, reason, "Use the I/O expander wiring")
    return Check("GPIO pins", Status.OK, text, text, "Enough plain GPIO pins", "")


def _gpio_current(now: Rails, worst: Rails) -> Check:
    bad = (
        worst.gpio_max_pin_ma > parts.GPIO_PIN_LIMIT_MA
        or worst.gpio_total_ma > parts.GPIO_TOTAL_LIMIT_MA
    )
    pin_limit, total_limit = parts.GPIO_PIN_LIMIT_MA, parts.GPIO_TOTAL_LIMIT_MA
    reason = f"Limits {pin_limit:.0f} mA a pin, {total_limit:.0f} mA in total"
    return Check(
        "GPIO current",
        _status(bad),
        f"{now.gpio_total_ma:.1f} mA",
        f"{worst.gpio_total_ma:.1f} mA",
        reason,
        "Move the loads to I/O expanders" if bad else "",
    )


def _supply_12v(now: Rails, worst: Rails, shorted: bool) -> Check:
    worst_text = f"{worst.amps_12v:.1f} A"
    if shorted:
        return Check(
            "12 V supply",
            Status.FLAGGED,
            "short circuit",
            worst_text,
            "The backwards diode shorts the adapter when a relay closes",
            "Turn each diode round: stripe to +12 V",
        )
    bad = worst.amps_12v > parts.ADAPTER_12V_AMPS
    return Check(
        "12 V supply",
        _status(bad),
        f"{now.amps_12v:.1f} A",
        worst_text,
        f"Adapter limit {parts.ADAPTER_12V_AMPS:.1f} A; worst case is every lock on",
        f"Use a 12 V supply of at least {supply_size(worst.amps_12v):g} A" if bad else "",
    )


def _supply_5v(now: Rails, worst: Rails) -> Check:
    bad = worst.amps_5v > parts.PI_SUPPLY_AMPS
    return Check(
        "5 V supply",
        _status(bad),
        f"{now.amps_5v:.2f} A",
        f"{worst.amps_5v:.2f} A",
        f"Pi supply {parts.PI_SUPPLY_AMPS:.1f} A: Pi, relay coils, cameras on the Pi's USB",
        "Power the relay boards' JD-VCC from a separate 5 V supply" if bad else "",
    )


def _rail_3v3(now: Rails, worst: Rails) -> Check:
    bad = worst.ma_3v3 > parts.RAIL_3V3_LIMIT_MA
    return Check(
        "3.3 V rail",
        _status(bad),
        f"{now.ma_3v3:.1f} mA",
        f"{worst.ma_3v3:.1f} mA",
        f"Assumed limit {parts.RAIL_3V3_LIMIT_MA:.0f} mA (eLinux figure, disputed)",
        "Power the readers from a separate 3.3 V regulator" if bad else "",
    )


def _expander_current(now: Rails, worst: Rails) -> Check:
    bad = (
        worst.expander_max_pin_ma > parts.MCP_PIN_LIMIT_MA
        or worst.expander_max_chip_ma > parts.MCP_CHIP_LIMIT_MA
    )
    return Check(
        "Expander current",
        _status(bad),
        f"{now.expander_max_chip_ma:.1f} mA a chip",
        f"{worst.expander_max_chip_ma:.1f} mA a chip",
        f"Limits {parts.MCP_PIN_LIMIT_MA:.0f} mA a pin, {parts.MCP_CHIP_LIMIT_MA:.0f} mA a chip",
        "Spread the doors over more expanders" if bad else "",
    )


def _diodes(mode: DiodeMode) -> Check:
    if mode is DiodeMode.CORRECT:
        reason = f"1N4007 rated {parts.DIODE_RATING_AMPS:.0f} A, lock {parts.LOCK_AMPS:.1f} A"
        return Check("Flyback diodes", Status.OK, "correct", "correct", reason, "")
    if mode is DiodeMode.MISSING:
        return Check(
            "Flyback diodes",
            Status.FLAGGED,
            "missing",
            "missing",
            "The relay contact arcs at every release",
            "Fit a 1N4007 across each lock, stripe to +12 V",
        )
    return Check(
        "Flyback diodes",
        Status.FLAGGED,
        "backwards",
        "backwards",
        "Shorts the 12 V adapter when a relay closes",
        "Turn each diode round: stripe to +12 V",
    )


def _cameras(doors: int) -> Check:
    bad = doors > parts.USB_PORTS
    return Check(
        "USB cameras",
        _status(bad),
        f"{doors} cameras",
        f"{doors} cameras",
        f"The Pi 4 has {parts.USB_PORTS} USB ports; photos are taken one camera at a time",
        "Add a powered USB hub" if bad else "",
    )


def _polling(doors: int) -> Check:
    ms = doors * parts.POLL_MS_PER_READER
    text = f"{ms:.0f} ms a round"
    bad = ms > parts.POLL_ROUND_LIMIT_MS
    return Check(
        "Card polling",
        _status(bad),
        text,
        text,
        f"{parts.POLL_MS_PER_READER:.0f} ms a reader (assumed); a 0.5 s tap must be seen",
        "Split the doors over more systems" if bad else "",
    )


def _wiring_note() -> Check:
    return Check(
        "Reader wiring",
        Status.NOTE,
        "",
        "",
        "RC522 readers on SPI work only within about 1 m of the Pi",
        "A real hotel needs a controller at each door",
    )


def release_stop_seconds() -> float:
    """Time for the lock current to die out through a correctly fitted diode."""
    r, inductance = parts.LOCK_OHMS, parts.LOCK_HENRY
    return (inductance / r) * math.log(1 + parts.LOCK_AMPS * r / parts.DIODE_DROP_VOLTS)


def release_current(t: float) -> float:
    """Lock current t seconds after the relay opens, with the diode fitted correctly."""
    if t >= release_stop_seconds():
        return 0.0
    r, vf = parts.LOCK_OHMS, parts.DIODE_DROP_VOLTS
    return (parts.LOCK_AMPS + vf / r) * math.exp(-t * r / parts.LOCK_HENRY) - vf / r


def release(mode: DiodeMode) -> Release:
    if mode is DiodeMode.CORRECT:
        stop = release_stop_seconds()
        volts = parts.LOCK_VOLTS + parts.DIODE_DROP_VOLTS
        return Release(
            mode,
            stop,
            volts,
            f"The diode carries the lock current until it dies out in {stop * 1000:.1f} ms. "
            f"The opening contact sees only {volts:.1f} V.",
        )
    if mode is DiodeMode.MISSING:
        return Release(
            mode,
            None,
            None,
            "No path for the lock current: the voltage rises until the contact arcs "
            f"(air breaks down near {parts.ARC_VOLTS:.0f} V). It pits the contact and "
            "puts noise into the Pi wiring.",
        )
    return Release(
        mode,
        None,
        None,
        "The diode conducts as soon as the relay closes: a short across the 12 V adapter. "
        "The lock never gets 12 V, so the door stays shut while the Pi thinks it is open.",
    )
```

- [ ] **Step 5: Run tests, lint and types**

Run: `.venv\Scripts\python -m pytest tests/model/test_electrical.py -v; .venv\Scripts\python -m ruff check .; .venv\Scripts\python -m mypy`
Expected: all passed; ruff and mypy clean.

- [ ] **Step 6: Commit**

```
git add keycardsim/model/parts.py keycardsim/model/electrical.py tests/model/test_electrical.py
git commit -m "Add electrical model: currents, power budgets, limit checks and diode release"
```

---

### Task 8: Log report

**Files:**
- Create: `keycardsim/model/report.py`
- Test: `tests/model/test_report.py`

**Interfaces:**
- Consumes: `Store` (Task 4); records (Task 2); `Wiring` (Task 3).
- Produces:
  - `REPORT_TITLE`; `format_time(started_at: datetime, seconds: float) -> str` (`"%Y-%m-%d %H:%M:%S"`).
  - Frozen dataclasses:
    - `ReportFilters(door_id: int | None = None, decision: Decision | None = None, since: float | None = None)`
    - `ReportRow(time, door, card, uid, decision, reason, frame)`
    - `Summary(total, unlocks, denials: dict[Reason, int], per_door: dict[str, int], emergencies: list[str])`
    - `LogReport(title, system, generated, filters, summary, rows)`
  - `build_report(store, filters, started_at, generated_at, wiring) -> LogReport`. Rows come newest first.

- [ ] **Step 1: Write the failing tests**

`tests/model/test_report.py`:
```python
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
```

- [ ] **Step 2: Run the tests to see them fail**

Run: `.venv\Scripts\python -m pytest tests/model/test_report.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'keycardsim.model.report'`.

- [ ] **Step 3: Write the report**

`keycardsim/model/report.py`:
```python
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
```

- [ ] **Step 4: Run tests, lint and types**

Run: `.venv\Scripts\python -m pytest tests/model/test_report.py -v; .venv\Scripts\python -m ruff check .; .venv\Scripts\python -m mypy`
Expected: all passed; ruff and mypy clean.

- [ ] **Step 5: Commit**

```
git add keycardsim/model/report.py tests/model/test_report.py
git commit -m "Add log report data with filters and summary"
```

---

### Task 9: Rig

**Files:**
- Create: `keycardsim/model/rig.py`
- Test: `tests/model/test_rig.py`

**Interfaces:**
- Consumes: everything in `keycardsim/model`.
- Produces:
  - Constants: `TAP_SECONDS = 0.5`, `BUTTON_HOLD_SECONDS = 0.2`, `I2C_FLASH_SECONDS = 0.15`, `REINIT_BADGE_SECONDS = 0.5`.
  - Frozen `DoorState(id, name, relay_closed, lock_open, green, red, reader_card: str | None, reader_deaf, reinit_recent, released_at: float | None)`.
  - Frozen `RigState(time, started_at: datetime, plan, levels: dict[Output, bool], doors: list[DoorState], cards: list[Card], log: list[LogEntry], emergency, button_pressed, shorted, diode, interference, reinit_fix, electrical: ElectricalReport, i2c_active)`.
  - `Rig(doors: int, wiring: Wiring, started_at: datetime | None = None)`:
    - attributes: `started_at`, `plan`
    - simulation: `advance(seconds)`, `tap(uid, door_id)`, `click_button()`, `set_emergency(active)`, `set_interference(on)`, `set_reinit_fix(on)`, `set_diode(mode)`
    - app: `add_card(uid, label, role, door_id) -> Card`, `revoke_card(uid)`, `assign_card(uid, door_id)`, `rename_card(uid, label)`, `rename_door(door_id, name)`
    - read: `state() -> RigState`, `report(filters, generated_at) -> LogReport`

- [ ] **Step 1: Write the failing tests**

`tests/model/test_rig.py`:
```python
from datetime import datetime

import pytest

from keycardsim.model.devices import DiodeMode
from keycardsim.model.pins import Wiring
from keycardsim.model.records import Reason, Role
from keycardsim.model.report import ReportFilters
from keycardsim.model.rig import Rig


def test_a_new_rig_is_idle() -> None:
    state = Rig(2, Wiring.DIRECT).state()
    assert [d.name for d in state.doors] == ["Room 101", "Room 102"]
    assert not any(d.lock_open or d.green or d.red for d in state.doors)
    assert len(state.cards) == 4
    assert state.log == []
    assert not state.emergency and not state.shorted
    assert state.electrical.checks


def test_tapping_the_own_card_opens_the_lock() -> None:
    rig = Rig(2, Wiring.DIRECT)
    rig.tap("3e640e07", 1)
    rig.advance(0.1)
    door = rig.state().doors[0]
    assert door.relay_closed and door.lock_open and door.green
    assert door.reader_card == "3E640E07"
    assert rig.state().log[0].reason is Reason.GRANTED


def test_bad_taps_raise() -> None:
    rig = Rig(2, Wiring.DIRECT)
    with pytest.raises(ValueError):
        rig.tap("3E640E07", 3)
    with pytest.raises(ValueError):
        rig.tap("nope", 1)


def test_clicking_the_button_presses_it_for_a_moment_and_toggles_emergency() -> None:
    rig = Rig(2, Wiring.DIRECT)
    rig.click_button()
    rig.advance(0.1)
    assert rig.state().button_pressed and rig.state().emergency
    rig.advance(0.2)
    assert not rig.state().button_pressed


def test_backwards_diode_keeps_the_lock_shut() -> None:
    rig = Rig(2, Wiring.DIRECT)
    rig.set_diode(DiodeMode.BACKWARDS)
    rig.tap("3E640E07", 1)
    rig.advance(0.1)
    state = rig.state()
    assert state.shorted
    assert state.doors[0].relay_closed and not state.doors[0].lock_open


def test_expander_doors_flash_the_i2c_wires() -> None:
    rig = Rig(6, Wiring.EXPANDER)
    rig.tap("A1000106", 6)
    rig.advance(0.1)
    assert rig.state().i2c_active
    assert rig.state().doors[5].lock_open
    rig.advance(0.3)
    assert not rig.state().i2c_active


def test_interference_switches_reach_the_pi() -> None:
    rig = Rig(2, Wiring.DIRECT)
    rig.set_interference(True)
    rig.set_reinit_fix(False)
    rig.tap("3E640E07", 1)
    rig.advance(0.1)
    assert rig.state().doors[1].reader_deaf


def test_reinit_shows_for_half_a_second() -> None:
    rig = Rig(2, Wiring.DIRECT)
    rig.tap("3E640E07", 1)
    rig.advance(0.4)
    assert rig.state().doors[1].reinit_recent
    rig.advance(0.6)
    assert not rig.state().doors[1].reinit_recent


def test_app_actions_change_the_cards_and_doors() -> None:
    rig = Rig(2, Wiring.DIRECT)
    rig.add_card("C0FFEE01", "Spare", Role.GUEST, 2)
    rig.revoke_card("3E640E07")
    rig.assign_card("C0FFEE01", 1)
    rig.rename_card("C0FFEE01", "Spare 101")
    rig.rename_door(1, "Suite")
    state = rig.state()
    assert state.doors[0].name == "Suite"
    cards = {card.uid: card for card in state.cards}
    assert cards["C0FFEE01"].door_id == 1 and cards["C0FFEE01"].label == "Spare 101"
    assert not cards["3E640E07"].active


def test_report_uses_the_session_start() -> None:
    start = datetime(2026, 12, 5, 9, 0, 0)
    rig = Rig(2, Wiring.DIRECT, started_at=start)
    rig.tap("DEADBEEF", 2)
    rig.advance(0.1)
    report = rig.report(ReportFilters(), datetime(2026, 12, 5, 9, 5, 0))
    assert [row.uid for row in report.rows] == ["DEADBEEF"]
    assert report.rows[0].time == "2026-12-05 09:00:00"
```

- [ ] **Step 2: Run the tests to see them fail**

Run: `.venv\Scripts\python -m pytest tests/model/test_rig.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'keycardsim.model.rig'`.

- [ ] **Step 3: Write the rig**

`keycardsim/model/rig.py`:
```python
"""Rig: the one object the UI talks to. Builds the clock, pins, devices, store and Pi program."""

from dataclasses import dataclass
from datetime import datetime

from keycardsim.model.clock import Clock
from keycardsim.model.devices import (
    Button,
    Camera,
    DiodeMode,
    Mcp23017,
    Reader,
    relay_energized,
    supply_shorted,
)
from keycardsim.model.electrical import ElectricalReport, compute
from keycardsim.model.pi import PiProgram
from keycardsim.model.pins import (
    EXPANDER_BASE_ADDRESS,
    Output,
    PinLevels,
    PinPlan,
    Wiring,
    build_pin_plan,
)
from keycardsim.model.records import Card, LogEntry, Role
from keycardsim.model.report import LogReport, ReportFilters, build_report
from keycardsim.model.store import Store, normalize_uid

TAP_SECONDS = 0.5
BUTTON_HOLD_SECONDS = 0.2
I2C_FLASH_SECONDS = 0.15
REINIT_BADGE_SECONDS = 0.5


@dataclass(frozen=True)
class DoorState:
    id: int
    name: str
    relay_closed: bool
    lock_open: bool
    green: bool
    red: bool
    reader_card: str | None
    reader_deaf: bool
    reinit_recent: bool
    released_at: float | None


@dataclass(frozen=True)
class RigState:
    time: float
    started_at: datetime
    plan: PinPlan
    levels: dict[Output, bool]
    doors: list[DoorState]
    cards: list[Card]
    log: list[LogEntry]
    emergency: bool
    button_pressed: bool
    shorted: bool
    diode: DiodeMode
    interference: bool
    reinit_fix: bool
    electrical: ElectricalReport
    i2c_active: bool


class Rig:
    def __init__(self, doors: int, wiring: Wiring, started_at: datetime | None = None) -> None:
        self.started_at = started_at if started_at is not None else datetime.now()
        self.plan = build_pin_plan(doors, wiring)
        self._clock = Clock()
        self._levels = PinLevels(self.plan)
        self._readers = {d: Reader(self._clock) for d in self.plan.doors}
        self._expanders = [
            Mcp23017(EXPANDER_BASE_ADDRESS + i) for i in range(self.plan.expanders)
        ]
        self._button = Button(self._levels)
        self._store = Store(doors)
        self._diode = DiodeMode.CORRECT
        self._pi = PiProgram(
            self._clock,
            self.plan,
            self._levels,
            self._readers,
            {d: Camera() for d in self.plan.doors},
            self._expanders,
            self._store,
        )
        self._pi.start()

    def advance(self, seconds: float) -> None:
        self._clock.advance(seconds)

    def tap(self, uid: str, door_id: int) -> None:
        if door_id not in self._readers:
            raise ValueError(f"unknown door {door_id}")
        self._readers[door_id].place(normalize_uid(uid), TAP_SECONDS)

    def click_button(self) -> None:
        self._button.press()
        self._clock.call_later(BUTTON_HOLD_SECONDS, self._button.release)

    def set_emergency(self, active: bool) -> None:
        self._pi.set_emergency(active, "app")

    def set_interference(self, on: bool) -> None:
        self._pi.interference = on

    def set_reinit_fix(self, on: bool) -> None:
        self._pi.reinit_fix = on

    def set_diode(self, mode: DiodeMode) -> None:
        self._diode = mode

    def add_card(self, uid: str, label: str, role: Role, door_id: int | None) -> Card:
        return self._store.add_card(uid, label, role, door_id)

    def revoke_card(self, uid: str) -> None:
        self._store.revoke_card(uid)

    def assign_card(self, uid: str, door_id: int) -> None:
        self._store.assign_card(uid, door_id)

    def rename_card(self, uid: str, label: str) -> None:
        self._store.rename_card(uid, label)

    def rename_door(self, door_id: int, name: str) -> None:
        self._store.rename_door(door_id, name)

    def report(self, filters: ReportFilters, generated_at: datetime) -> LogReport:
        return build_report(self._store, filters, self.started_at, generated_at, self.plan.wiring)

    def state(self) -> RigState:
        now = self._clock.now
        levels = self._levels.snapshot()
        closed = {d: relay_energized(levels, pins) for d, pins in self.plan.doors.items()}
        shorted = supply_shorted(self._diode, any(closed.values()))
        doors = []
        for door in self._store.doors():
            pins = self.plan.doors[door.id]
            reader = self._readers[door.id]
            doors.append(
                DoorState(
                    id=door.id,
                    name=door.name,
                    relay_closed=closed[door.id],
                    lock_open=closed[door.id] and not shorted,
                    green=levels[pins.green],
                    red=levels[pins.red],
                    reader_card=reader.card(),
                    reader_deaf=reader.deaf,
                    reinit_recent=reader.reinit_at is not None
                    and now - reader.reinit_at < REINIT_BADGE_SECONDS,
                    released_at=self._pi.released_at.get(door.id),
                )
            )
        i2c_active = any(
            chip.last_write is not None and now - chip.last_write < I2C_FLASH_SECONDS
            for chip in self._expanders
        )
        return RigState(
            time=now,
            started_at=self.started_at,
            plan=self.plan,
            levels=levels,
            doors=doors,
            cards=self._store.cards(),
            log=self._store.log(),
            emergency=self._pi.emergency,
            button_pressed=self._button.pressed,
            shorted=shorted,
            diode=self._diode,
            interference=self._pi.interference,
            reinit_fix=self._pi.reinit_fix,
            electrical=compute(self.plan, levels, self._diode),
            i2c_active=i2c_active,
        )
```

- [ ] **Step 4: Run the whole model suite, lint and types**

Run: `.venv\Scripts\python -m pytest tests/model -v; .venv\Scripts\python -m ruff check .; .venv\Scripts\python -m mypy`
Expected: all passed; ruff and mypy clean.

- [ ] **Step 5: Commit**

```
git add keycardsim/model/rig.py tests/model/test_rig.py
git commit -m "Add Rig: the single entry point the UI uses"
```

---

### Task 10: The drawn rig (card tray, drawing, rig view)

**Files:**
- Create: `keycardsim/ui/card_tray.py`, `keycardsim/ui/drawing.py`, `keycardsim/ui/rig_view.py`
- Test: `tests/ui/test_rig_view.py`

**Interfaces:**
- Consumes: `Rig`, `RigState`, `DoorState` (Task 9); pin constants and `roles` (Task 3); `DiodeMode` (Task 5); `Card` (Task 2); `UNKNOWN_UID` (Task 4).
- Produces:
  - `card_tray.py`: `UID_MIME = "application/x-keycard-uid"`; `CardTray(QListWidget)` with `set_cards(cards: list[Card])` and `uids() -> list[str]`.
  - `drawing.py`:
    - `READER_KEY = 0`; `Lamp` with `lit: bool` and `set_lit(lit)`; `ButtonItem`.
    - Dataclass `DoorUnit(title, reader, status, green, red, camera, contact, lock, lock_text, diode, diode_text, loop, arc)`.
    - `Drawing(scene, state, on_button)`:
      - attributes: `pins: dict[int, Lamp]` (by physical pin), `units: dict[int, DoorUnit]`, `button: ButtonItem`, `hub: QGraphicsRectItem | None` (drawn above 4 doors)
      - methods: `show(state)`, `pin_point(physical) -> QPointF`
  - `rig_view.py`: `RigView(QGraphicsView)` with `set_rig(rig)`, `show_state(state)`, `drawing() -> Drawing`, `door_at(pos: QPoint) -> int | None`, `reader_point(door_id) -> QPoint`, `fit()`. It accepts drops of `UID_MIME` on a reader and calls `rig.tap`.

- [ ] **Step 1: Write the failing tests**

`tests/ui/test_rig_view.py`:
```python
from PySide6.QtCore import QByteArray, QMimeData, QPointF, Qt
from PySide6.QtGui import QDropEvent
from pytestqt.qtbot import QtBot

from keycardsim.model.pins import PHYSICAL, Wiring
from keycardsim.model.records import Card, Role
from keycardsim.model.rig import Rig
from keycardsim.model.store import UNKNOWN_UID
from keycardsim.ui.card_tray import UID_MIME, CardTray
from keycardsim.ui.rig_view import RigView


def make_view(
    qtbot: QtBot, doors: int = 2, wiring: Wiring = Wiring.DIRECT
) -> tuple[RigView, Rig]:
    view = RigView()
    qtbot.addWidget(view)
    view.resize(1200, 800)
    view.show()
    rig = Rig(doors, wiring)
    view.set_rig(rig)
    return view, rig


def drop(view: RigView, uid: str, door_id: int) -> None:
    mime = QMimeData()
    mime.setData(UID_MIME, QByteArray(uid.encode("ascii")))
    event = QDropEvent(
        QPointF(view.reader_point(door_id)),
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    view.dropEvent(event)


def test_dropping_a_card_on_a_reader_taps_it_and_lights_the_green_led(qtbot: QtBot) -> None:
    view, rig = make_view(qtbot)
    drop(view, "3E640E07", 1)
    rig.advance(0.1)
    view.show_state(rig.state())
    assert len(rig.state().log) == 1
    assert view.drawing().units[1].green.lit
    assert view.drawing().pins[PHYSICAL[5]].lit  # GPIO5 drives the green LED
    assert not view.drawing().pins[PHYSICAL[17]].lit  # relay input pulled low


def test_door_at_finds_the_reader_under_a_point(qtbot: QtBot) -> None:
    view, _ = make_view(qtbot)
    assert view.door_at(view.reader_point(2)) == 2


def test_clicking_the_button_toggles_emergency(qtbot: QtBot) -> None:
    view, rig = make_view(qtbot)
    center = view.drawing().button.sceneBoundingRect().center()
    qtbot.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, pos=view.mapFromScene(center))
    rig.advance(0.3)
    assert rig.state().emergency


def test_one_unit_per_door_and_a_hub_above_four(qtbot: QtBot) -> None:
    view, _ = make_view(qtbot, 7, Wiring.EXPANDER)
    assert sorted(view.drawing().units) == list(range(1, 8))
    assert view.drawing().hub is not None
    small, _ = make_view(qtbot, 4, Wiring.DIRECT)
    assert small.drawing().hub is None


def test_the_camera_flashes_when_it_takes_a_photo(qtbot: QtBot) -> None:
    view, rig = make_view(qtbot)
    rig.tap("DEADBEEF", 2)
    rig.advance(0.1)
    view.show_state(rig.state())
    assert view.drawing().units[2].camera.lit
    rig.advance(1.0)
    view.show_state(rig.state())
    assert not view.drawing().units[2].camera.lit


def test_a_disturbed_reader_says_so(qtbot: QtBot) -> None:
    view, rig = make_view(qtbot)
    rig.set_interference(True)
    rig.set_reinit_fix(False)
    rig.tap("3E640E07", 1)
    rig.advance(0.1)
    view.show_state(rig.state())
    assert "disturbed" in view.drawing().units[2].status.text()


def test_the_tray_lists_every_card_and_the_unknown_one(qtbot: QtBot) -> None:
    tray = CardTray()
    qtbot.addWidget(tray)
    tray.set_cards([Card("3E640E07", "Room 101", Role.GUEST, 1, True)])
    assert tray.uids() == ["3E640E07", UNKNOWN_UID]
    mime = tray.mimeData([tray.item(0)])
    assert bytes(mime.data(UID_MIME).data()) == b"3E640E07"
```

- [ ] **Step 2: Run the tests to see them fail**

Run: `.venv\Scripts\python -m pytest tests/ui/test_rig_view.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'keycardsim.ui.card_tray'`.

- [ ] **Step 3: Write the card tray**

`keycardsim/ui/card_tray.py`:
```python
"""Cards to drag onto a reader. Mirrors the app's card list, plus the unknown card."""

from collections.abc import Sequence

from PySide6.QtCore import QByteArray, QMimeData, Qt
from PySide6.QtWidgets import QAbstractItemView, QListWidget, QListWidgetItem

from keycardsim.model.records import Card
from keycardsim.model.store import UNKNOWN_UID

UID_MIME = "application/x-keycard-uid"


class CardTray(QListWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setDragEnabled(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragOnly)
        self.setToolTip("Drag a card onto a reader to tap it")
        self._cards: list[Card] | None = None

    def set_cards(self, cards: list[Card]) -> None:
        if cards == self._cards:
            return
        self._cards = list(cards)
        self.clear()
        for card in cards:
            suffix = "" if card.active else " (revoked)"
            self._add(f"{card.label}{suffix} · {card.uid}", card.uid)
        self._add(f"Unknown card · {UNKNOWN_UID}", UNKNOWN_UID)

    def uids(self) -> list[str]:
        return [str(self.item(i).data(Qt.ItemDataRole.UserRole)) for i in range(self.count())]

    def mimeTypes(self) -> list[str]:
        return [UID_MIME]

    def mimeData(self, items: Sequence[QListWidgetItem]) -> QMimeData:
        mime = QMimeData()
        uid = str(items[0].data(Qt.ItemDataRole.UserRole))
        mime.setData(UID_MIME, QByteArray(uid.encode("ascii")))
        return mime

    def _add(self, text: str, uid: str) -> None:
        item = QListWidgetItem(text)
        item.setData(Qt.ItemDataRole.UserRole, uid)
        self.addItem(item)
```

- [ ] **Step 4: Write the drawing**

`keycardsim/ui/drawing.py`:
```python
"""Scene items of the rig and how they change with RigState (spec §4)."""

import math
from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QPainterPath, QPen
from PySide6.QtWidgets import (
    QGraphicsEllipseItem,
    QGraphicsItem,
    QGraphicsPathItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsSceneMouseEvent,
    QGraphicsSimpleTextItem,
)

from keycardsim.model.devices import DiodeMode
from keycardsim.model.pins import (
    BUTTON_GPIO,
    EXPANDER_BASE_ADDRESS,
    HEADER,
    PHYSICAL,
    POWER_PINS,
    SPI_GPIOS,
    Gpio,
    Output,
    roles,
)
from keycardsim.model.rig import DoorState, RigState

READER_KEY = 0  # QGraphicsItem.data() key that holds a reader's door id
UNIT_W, UNIT_H, UNIT_GAP = 220.0, 190.0, 20.0
GRID_X, GRID_COLUMNS = 440.0, 4
LANE_X, LANE_SPAN = 370.0, 48.0
SPI_X, POWER_X = GRID_X - 10.0, GRID_X - 18.0
SUPPLY_Y = 580.0
ARC_SECONDS = 0.4
PHOTO_FLASH_SECONDS = 0.5

INK, MUTED, PANEL, BOARD, OUTLINE = "#e8ecf2", "#9aa4b5", "#1b2029", "#1f6f43", "#0e1116"
PIN_ON, PIN_OFF = "#ffd84d", "#3a3f4b"
GREEN_ON, GREEN_OFF = "#3ddc84", "#16331d"
RED_ON, RED_OFF = "#ff4545", "#3a1717"
WIRE_ON, WIRE_OFF = "#ffd84d", "#596273"
SPI_COLOR, I2C_ON, I2C_OFF = "#4d8dff", "#e0c3ff", "#7b5cc4"
POWER_ON, POWER_OFF, SHORT = "#ff8c1a", "#7a2e2e", "#ff2d2d"
RAIL_COLORS = {"3V3": "#ff9f43", "5V": "#ff4545", "GND": "#111111"}
BUTTON_UP, BUTTON_DOWN = "#b3261e", "#ff6b5e"
LOCK_OPEN, LOCK_SHUT = "#1f7a45", "#3a3f4b"
DIODE_NOTES = {
    DiodeMode.CORRECT: "",
    DiodeMode.MISSING: "no diode",
    DiodeMode.BACKWARDS: "reversed",
}

Signal = tuple[Output, bool]  # (pin, active when low)


def _pen(color: str, width: float = 2.0) -> QPen:
    pen = QPen(QColor(color), width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    return pen


def _route(start: QPointF, lane_x: float, end: QPointF) -> QPainterPath:
    path = QPainterPath(start)
    path.lineTo(lane_x, start.y())
    path.lineTo(lane_x, end.y())
    path.lineTo(end)
    return path


def _contact_path(closed: bool) -> QPainterPath:
    path = QPainterPath(QPointF(120, 92))
    path.lineTo(QPointF(150, 92) if closed else QPointF(146, 76))
    return path


def _diode_path(mode: DiodeMode) -> QPainterPath:
    """Triangle and stripe left of the lock; the stripe points to +12 V when correct."""
    path = QPainterPath()
    if mode is DiodeMode.MISSING:
        return path
    tip, base = (128.0, 150.0) if mode is DiodeMode.CORRECT else (150.0, 128.0)
    path.moveTo(84, base)
    path.lineTo(96, base)
    path.lineTo(90, tip)
    path.closeSubpath()
    path.moveTo(84, tip)
    path.lineTo(96, tip)
    return path


def _loop_path() -> QPainterPath:
    """12 V loop inside a door unit: relay contact to lock and back."""
    path = QPainterPath(QPointF(208, 80))
    path.lineTo(214, 80)
    path.lineTo(214, 145)
    path.lineTo(208, 145)
    path.moveTo(108, 145)
    path.lineTo(100, 145)
    path.lineTo(100, 92)
    path.lineTo(120, 92)
    return path


def reader_status(door: DoorState) -> str:
    if door.reader_deaf:
        return "disturbed: not reading"
    if door.reinit_recent:
        return "re-initialised"
    if door.reader_card is not None:
        return f"card {door.reader_card}"
    return "ready"


def _active(levels: dict[Output, bool], signal: Signal) -> bool:
    pin, active_low = signal
    return not levels[pin] if active_low else levels[pin]


class Lamp(QGraphicsEllipseItem):
    """A round light, LED or header pin: bright when lit."""

    def __init__(self, rect: QRectF, on: str, off: str, parent: QGraphicsItem | None) -> None:
        super().__init__(rect, parent)
        self._on, self._off = QBrush(QColor(on)), QBrush(QColor(off))
        self.lit = False
        self.setBrush(self._off)
        self.setPen(_pen(OUTLINE, 1))

    def set_lit(self, lit: bool) -> None:
        if lit != self.lit:
            self.lit = lit
            self.setBrush(self._on if lit else self._off)


class ButtonItem(QGraphicsEllipseItem):
    def __init__(self, rect: QRectF, on_click: Callable[[], None]) -> None:
        super().__init__(rect)
        self._on_click = on_click
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Emergency button on GPIO22 (pin 15): click to press")

    def mousePressEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        self._on_click()
        event.accept()


@dataclass
class Wire:
    item: QGraphicsPathItem
    signals: list[Signal]


@dataclass
class DoorUnit:
    title: QGraphicsSimpleTextItem
    reader: QGraphicsRectItem
    status: QGraphicsSimpleTextItem
    green: Lamp
    red: Lamp
    camera: Lamp
    contact: QGraphicsPathItem
    lock: QGraphicsRectItem
    lock_text: QGraphicsSimpleTextItem
    diode: QGraphicsPathItem
    diode_text: QGraphicsSimpleTextItem
    loop: QGraphicsPathItem
    arc: QGraphicsSimpleTextItem


class Drawing:
    def __init__(
        self, scene: QGraphicsScene, state: RigState, on_button: Callable[[], None]
    ) -> None:
        self._scene = scene
        self.pins: dict[int, Lamp] = {}
        self._pin_text: dict[int, str] = {}
        self.units: dict[int, DoorUnit] = {}
        self._origins: dict[int, QPointF] = {}
        self._wires: list[Wire] = []
        self._i2c: list[QGraphicsPathItem] = []
        self._names = roles(state.plan)
        self._build_pi(self._names)
        self.button = self._build_button(on_button)
        self._supply, self._supply_text = self._build_supply()
        chips = self._build_expanders(state.plan.expanders)
        columns = min(GRID_COLUMNS, len(state.doors))
        for index, door in enumerate(state.doors):
            col, row = index % columns, index // columns
            origin = QPointF(GRID_X + col * (UNIT_W + UNIT_GAP), row * (UNIT_H + UNIT_GAP))
            self._origins[door.id] = origin
            self.units[door.id] = self._build_unit(door, origin)
        self._power = self._build_buses()
        self._build_signal_wires(state, chips)
        self.hub = self._build_hub() if len(state.doors) > 4 else None

    def pin_point(self, physical: int) -> QPointF:
        return self.pins[physical].sceneBoundingRect().center()

    def show(self, state: RigState) -> None:
        for physical, gpio in HEADER.items():
            level = state.levels.get(Gpio(gpio))
            self.pins[physical].set_lit(bool(level))
            suffix = "" if level is None else f" · {'HIGH' if level else 'LOW'}"
            ma = state.electrical.output_ma.get(Gpio(gpio))
            if ma is not None:
                suffix += f" · {ma:.1f} mA"
            self.pins[physical].setToolTip(self._pin_text[physical] + suffix)
        for wire in self._wires:
            on = any(_active(state.levels, signal) for signal in wire.signals)
            wire.item.setPen(_pen(WIRE_ON if on else WIRE_OFF, 1.5))
        for item in self._i2c:
            item.setPen(_pen(I2C_ON if state.i2c_active else I2C_OFF, 1.5))
        self.button.setBrush(QColor(BUTTON_DOWN if state.button_pressed else BUTTON_UP))
        powered = any(door.lock_open for door in state.doors)
        color = SHORT if state.shorted else POWER_ON if powered else POWER_OFF
        self._power.setPen(_pen(color, 3))
        self._supply.setBrush(QColor("#5c1414" if state.shorted else PANEL))
        amps = state.electrical.now.amps_12v
        self._supply_text.setText("SHORT CIRCUIT" if state.shorted else f"{amps:.1f} A of 1.5 A")
        photos: dict[int, float] = {}
        for entry in state.log:
            if entry.frame is not None:
                photos[entry.door_id] = entry.time
        for door in state.doors:
            self._show_door(self.units[door.id], door, state)
            taken = photos.get(door.id)
            flash = taken is not None and state.time - taken < PHOTO_FLASH_SECONDS
            self.units[door.id].camera.set_lit(flash)

    def _show_door(self, unit: DoorUnit, door: DoorState, state: RigState) -> None:
        unit.title.setText(door.name)
        unit.green.set_lit(door.green)
        unit.red.set_lit(door.red)
        unit.status.setText(reader_status(door))
        unit.contact.setPath(_contact_path(door.relay_closed))
        unit.lock.setBrush(QColor(LOCK_OPEN if door.lock_open else LOCK_SHUT))
        unit.lock_text.setText("OPEN" if door.lock_open else "LOCKED")
        unit.diode.setPath(_diode_path(state.diode))
        unit.diode_text.setText(DIODE_NOTES[state.diode])
        if state.shorted and door.relay_closed:
            unit.loop.setPen(_pen(SHORT, 3))
        elif door.lock_open:
            pen = QPen(QColor(POWER_ON), 3, Qt.PenStyle.DashLine)
            pen.setDashOffset(-state.time * 20)  # moving dashes: current flowing
            unit.loop.setPen(pen)
        else:
            unit.loop.setPen(QPen(Qt.PenStyle.NoPen))
        released = door.released_at
        unit.arc.setVisible(
            state.diode is DiodeMode.MISSING
            and released is not None
            and state.time - released < ARC_SECONDS
        )

    def _label(
        self,
        text: str,
        x: float,
        y: float,
        parent: QGraphicsItem | None = None,
        size: float = 9.0,
        color: str = INK,
    ) -> QGraphicsSimpleTextItem:
        item = QGraphicsSimpleTextItem(text, parent)
        font = item.font()
        font.setPointSizeF(size)
        item.setFont(font)
        item.setBrush(QColor(color))
        item.setPos(x, y)
        if parent is None:
            self._scene.addItem(item)
        return item

    def _add_wire(self, path: QPainterPath, signals: list[Signal]) -> None:
        item = self._scene.addPath(path, _pen(WIRE_OFF, 1.5))
        item.setToolTip(" / ".join(self._names.get(pin, str(pin)) for pin, _ in signals))
        self._wires.append(Wire(item, signals))

    def _build_pi(self, names: dict[Output, str]) -> None:
        board = self._scene.addRect(QRectF(0, 0, 230, 440), _pen(OUTLINE, 1), QColor(BOARD))
        self._label("Raspberry Pi 4", 12, 10, board, 11)
        self._label("40-pin header", 12, 30, board, 8, "#bfe6cf")
        for physical in range(1, 41):
            x = 150 + ((physical - 1) % 2) * 22
            y = 26 + ((physical - 1) // 2) * 20
            rect = QRectF(x, y, 14, 14)
            if physical in POWER_PINS:
                rail = POWER_PINS[physical]
                lamp = Lamp(rect, RAIL_COLORS[rail], RAIL_COLORS[rail], board)
                lamp.set_lit(True)
                lamp.setToolTip(f"Pin {physical} · {rail}")
            else:
                gpio = HEADER[physical]
                lamp = Lamp(rect, PIN_ON, PIN_OFF, board)
                role = names.get(Gpio(gpio), "free")
                self._pin_text[physical] = f"Pin {physical} · GPIO{gpio} · {role}"
                lamp.setToolTip(self._pin_text[physical])
            self.pins[physical] = lamp

    def _build_button(self, on_button: Callable[[], None]) -> ButtonItem:
        button = ButtonItem(QRectF(60, 470, 60, 60), on_button)
        button.setBrush(QColor(BUTTON_UP))
        button.setPen(_pen(INK, 2))
        self._scene.addItem(button)
        self._label("EMERGENCY", 52, 536, None, 9)
        start = self.pin_point(PHYSICAL[BUTTON_GPIO])
        path = QPainterPath(start)
        path.lineTo(135, start.y())
        path.lineTo(135, 500)
        path.lineTo(120, 500)
        self._add_wire(path, [(Gpio(BUTTON_GPIO), True)])
        return button

    def _build_supply(self) -> tuple[QGraphicsRectItem, QGraphicsSimpleTextItem]:
        supply = self._scene.addRect(
            QRectF(0, SUPPLY_Y, 230, 80), _pen(OUTLINE, 1), QColor(PANEL)
        )
        supply.setToolTip("12 V adapter, 1.5 A: + to every relay COM, - to every lock")
        self._label("12 V adapter (1.5 A)", 12, SUPPLY_Y + 10, supply, 10)
        text = self._label("0.0 A of 1.5 A", 12, SUPPLY_Y + 40, supply, 10, POWER_ON)
        return supply, text

    def _build_expanders(self, count: int) -> list[QGraphicsRectItem]:
        chips = []
        for index in range(count):
            y = 20 + index * 84
            address = EXPANDER_BASE_ADDRESS + index
            chip = self._scene.addRect(
                QRectF(250, y, 100, 66), _pen(OUTLINE, 1), QColor("#3b2f5c")
            )
            chip.setToolTip(f"MCP23017 at 0x{address:02X}: 16 outputs, 4 doors")
            self._label(f"MCP23017\n0x{address:02X}", 258, y + 12, chip, 9)
            for offset, physical in enumerate((PHYSICAL[2], PHYSICAL[3])):  # SDA, SCL
                end = QPointF(250, y + 20 + offset * 8)
                path = _route(self.pin_point(physical), 238 + offset * 4, end)
                self._i2c.append(self._scene.addPath(path, _pen(I2C_OFF, 1.5)))
            chips.append(chip)
        return chips

    def _build_hub(self) -> QGraphicsRectItem:
        hub = self._scene.addRect(QRectF(250, 470, 100, 44), _pen(OUTLINE, 1), QColor("#2b2f3a"))
        hub.setToolTip("Powered USB hub: the Pi 4 has 4 USB ports, one camera per door")
        self._label("USB hub
(powered)", 262, 476, hub, 8)
        return hub

    def _build_unit(self, door: DoorState, origin: QPointF) -> DoorUnit:
        frame = QGraphicsRectItem(0, 0, UNIT_W, UNIT_H)
        frame.setPos(origin)
        frame.setPen(_pen("#2c3340", 1))
        frame.setBrush(QColor(PANEL))
        self._scene.addItem(frame)
        title = self._label(door.name, 8, 6, frame, 10)
        reader = QGraphicsRectItem(8, 30, 88, 56, frame)
        reader.setBrush(QColor("#1e4fa3"))
        reader.setPen(_pen(OUTLINE, 1))
        reader.setData(READER_KEY, door.id)
        reader.setToolTip(f"RC522 reader of door {door.id}: drop a card here")
        self._label("RC522", 30, 50, reader, 9)
        status = self._label("ready", 8, 92, frame, 8, MUTED)
        green = Lamp(QRectF(108, 34, 16, 16), GREEN_ON, GREEN_OFF, frame)
        green.setToolTip("green LED, 220 ohm resistor")
        red = Lamp(QRectF(132, 34, 16, 16), RED_ON, RED_OFF, frame)
        red.setToolTip("red LED, 220 ohm resistor")
        camera = Lamp(QRectF(176, 30, 24, 24), INK, "#2b2f3a", frame)
        camera.setToolTip(f"USB camera of door {door.id}: flashes when it takes a photo")
        self._label("CAM", 153, 37, frame, 7, MUTED)
        relay = QGraphicsRectItem(108, 60, 100, 40, frame)
        relay.setBrush(QColor("#2a3a5c"))
        relay.setPen(_pen(OUTLINE, 1))
        relay.setToolTip("relay channel: COM, NO; input active low")
        self._label("relay", 160, 64, relay, 8)
        contact = QGraphicsPathItem(_contact_path(False), frame)
        contact.setPen(_pen(INK, 2))
        lock = QGraphicsRectItem(108, 120, 100, 50, frame)
        lock.setPen(_pen(OUTLINE, 1))
        lock.setToolTip("12 V lock, 0.8 A, power to open")
        lock_text = self._label("LOCKED", 128, 136, lock, 10)
        diode = QGraphicsPathItem(_diode_path(DiodeMode.CORRECT), frame)
        diode.setPen(_pen(INK, 1.5))
        diode.setBrush(QColor(INK))
        diode.setToolTip("1N4007 flyback diode across the lock")
        diode_text = self._label("", 60, 172, frame, 8, RED_ON)
        loop = QGraphicsPathItem(_loop_path(), frame)
        loop.setPen(QPen(Qt.PenStyle.NoPen))
        arc = self._label("arc!", 152, 102, frame, 9, PIN_ON)
        arc.setVisible(False)
        return DoorUnit(
            title, reader, status, green, red, camera, contact, lock, lock_text, diode,
            diode_text, loop, arc,
        )  # fmt: skip

    def _build_buses(self) -> QGraphicsPathItem:
        origins = list(self._origins.values())
        sck = self.pin_point(PHYSICAL[SPI_GPIOS["SCK"]])
        spi = QPainterPath(sck)
        spi.lineTo(SPI_X, sck.y())
        spi.lineTo(SPI_X, max(o.y() for o in origins) + 58)
        for origin in origins:
            spi.moveTo(SPI_X, origin.y() + 58)
            spi.lineTo(origin.x() + 8, origin.y() + 58)
        bus = self._scene.addPath(spi, _pen(SPI_COLOR, 3))
        bus.setToolTip("SPI bus: SCK GPIO11, MOSI GPIO10, MISO GPIO9 to every reader")
        lowest = max(max(o.y() for o in origins) + 182, SUPPLY_Y + 20)
        power = QPainterPath(QPointF(230, SUPPLY_Y + 20))
        power.lineTo(POWER_X, SUPPLY_Y + 20)
        power.moveTo(POWER_X, 0)
        power.lineTo(POWER_X, lowest)
        for origin in origins:
            power.moveTo(POWER_X, origin.y() + 182)
            power.lineTo(origin.x() + 214, origin.y() + 182)
            power.lineTo(origin.x() + 214, origin.y() + 145)
        item = self._scene.addPath(power, _pen(POWER_OFF, 3))
        item.setToolTip("12 V from the adapter to every relay COM")
        return item

    def _build_signal_wires(self, state: RigState, chips: list[QGraphicsRectItem]) -> None:
        gpio_doors = [d for d in state.doors if isinstance(state.plan.doors[d.id].relay, Gpio)]
        total = 3 * len(gpio_doors) + (len(state.doors) - len(gpio_doors))
        spacing = min(3.0, LANE_SPAN / max(total, 1))
        lane = 0
        for door in state.doors:
            pins = state.plan.doors[door.id]
            o = self._origins[door.id]
            if isinstance(pins.relay, Gpio):
                targets: list[tuple[Output, bool, QPointF]] = [
                    (pins.relay, True, QPointF(o.x() + 108, o.y() + 80)),
                    (pins.green, False, QPointF(o.x() + 116, o.y() + 42)),
                    (pins.red, False, QPointF(o.x() + 140, o.y() + 42)),
                ]
                for pin, active_low, end in targets:
                    assert isinstance(pin, Gpio)
                    start = self.pin_point(PHYSICAL[pin.n])
                    self._add_wire(_route(start, LANE_X + spacing * lane, end), [(pin, active_low)])
                    lane += 1
            else:
                chip = chips[pins.relay.chip].rect()
                start = QPointF(chip.right(), chip.center().y())
                end = QPointF(o.x(), o.y() + 110)
                signals: list[Signal] = [
                    (pins.relay, True),
                    (pins.green, False),
                    (pins.red, False),
                ]
                self._add_wire(_route(start, LANE_X + spacing * lane, end), signals)
                lane += 1
```

- [ ] **Step 5: Write the rig view**

`keycardsim/ui/rig_view.py`:
```python
"""Zoomable view of the drawn rig. Takes card drops on readers and clicks on the button."""

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import (
    QColor,
    QDragEnterEvent,
    QDragMoveEvent,
    QDropEvent,
    QPainter,
    QShowEvent,
    QWheelEvent,
)
from PySide6.QtWidgets import QGraphicsScene, QGraphicsView

from keycardsim.model.rig import Rig, RigState
from keycardsim.ui.card_tray import UID_MIME
from keycardsim.ui.drawing import READER_KEY, Drawing

ZOOM_STEP = 1.15


class RigView(QGraphicsView):
    def __init__(self) -> None:
        super().__init__()
        self.setScene(QGraphicsScene(self))
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setBackgroundBrush(QColor("#11151c"))
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setAcceptDrops(True)
        self._rig: Rig | None = None
        self._drawing: Drawing | None = None

    def set_rig(self, rig: Rig) -> None:
        self._rig = rig
        scene = self.scene()
        scene.clear()
        state = rig.state()
        self._drawing = Drawing(scene, state, rig.click_button)
        self._drawing.show(state)
        scene.setSceneRect(scene.itemsBoundingRect().adjusted(-20, -20, 20, 20))
        self.fit()

    def show_state(self, state: RigState) -> None:
        self.drawing().show(state)

    def drawing(self) -> Drawing:
        if self._drawing is None:
            raise RuntimeError("set_rig() first")
        return self._drawing

    def fit(self) -> None:
        self.resetTransform()
        self.fitInView(self.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)

    def door_at(self, pos: QPoint) -> int | None:
        for item in self.items(pos):
            current = item
            while current is not None:
                door = current.data(READER_KEY)
                if door is not None:
                    return int(door)
                current = current.parentItem()
        return None

    def reader_point(self, door_id: int) -> QPoint:
        rect = self.drawing().units[door_id].reader.sceneBoundingRect()
        return self.mapFromScene(rect.center())

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self.fit()

    def wheelEvent(self, event: QWheelEvent) -> None:
        factor = ZOOM_STEP if event.angleDelta().y() > 0 else 1 / ZOOM_STEP
        self.scale(factor, factor)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasFormat(UID_MIME):
            event.acceptProposedAction()

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:
        if event.mimeData().hasFormat(UID_MIME):
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:
        door_id = self.door_at(event.position().toPoint())
        if door_id is None or self._rig is None or not event.mimeData().hasFormat(UID_MIME):
            event.ignore()
            return
        uid = bytes(event.mimeData().data(UID_MIME).data()).decode("ascii")
        self._rig.tap(uid, door_id)
        event.acceptProposedAction()
```

- [ ] **Step 6: Run tests, lint and types**

Run: `.venv\Scripts\python -m pytest tests/ui/test_rig_view.py -v; .venv\Scripts\python -m ruff check .; .venv\Scripts\python -m mypy`
Expected: 7 passed; ruff and mypy clean. If mypy reports an override mismatch on `CardTray.mimeData`, match the stub's parameter type exactly (`Sequence[QListWidgetItem]` from `collections.abc`, as written) rather than adding `type: ignore`.

- [ ] **Step 7: Look at it**

Run this one-off check from `PS C:\Users\Deniz\Desktop\KeycardSim>` (it opens a window; close it to finish):
```
.venv\Scripts\python -c "import sys; from PySide6.QtWidgets import QApplication; from keycardsim.model.pins import Wiring; from keycardsim.model.rig import Rig; from keycardsim.ui.rig_view import RigView; app = QApplication(sys.argv); v = RigView(); v.resize(1400, 800); v.show(); v.set_rig(Rig(7, Wiring.EXPANDER)); app.exec()"
```
Expected:
- the Pi board with 40 header pins on the left;
- the button and the 12 V adapter under it;
- two MCP23017 chips;
- seven door units in a 4-column grid with SPI (blue) and 12 V (dark red) trunks.

Nothing overlaps the units.

- [ ] **Step 8: Commit**

```
git add keycardsim/ui tests/ui
git commit -m "Add the drawn rig: header pins, door units, buses, card drops and the button"
```

---

### Task 11: Hotel app with PDF log export

**Files:**
- Create: `keycardsim/ui/frame_image.py`, `keycardsim/ui/pdf_export.py`, `keycardsim/ui/app_view.py`
- Test: `tests/ui/test_app_view.py`

**Interfaces:**
- Consumes: `Rig`, `RigState` (Task 9); `ReportFilters`, `ReportRow`, `LogReport`, `format_time` (Task 8); `Role`, `Decision`, `Frame` (Task 2).
- Produces:
  - `draw_frame(frame: Frame, time_text: str, width: int = 320, height: int = 240) -> QImage`.
  - `report_html(report: LogReport) -> str`; `export_pdf(report: LogReport, path: Path) -> None`.
  - `AppView(QWidget)`:
    - methods: `set_rig(rig)`, `show_state(state)`, `filters(now: float) -> ReportFilters`, `export_to(path: Path)`
    - top: `banner`, `emergency_button`
    - Doors tab: `doors_table`, `doors_error`
    - Cards tab: `cards_table`, `uid_edit`, `label_edit`, `role_combo`, `door_combo`, `add_button`, `revoke_button`, `move_combo`, `move_button`, `cards_error`
    - Log tab: `filter_door`, `filter_decision`, `filter_time`, `log_table`, `photo`, `log_status`, `export_button`

- [ ] **Step 1: Write the failing tests**

`tests/ui/test_app_view.py`:
```python
from datetime import datetime
from pathlib import Path

from pytestqt.qtbot import QtBot

from keycardsim.model.pins import Wiring
from keycardsim.model.records import Decision, Role
from keycardsim.model.report import ReportFilters
from keycardsim.model.rig import Rig
from keycardsim.ui.app_view import AppView
from keycardsim.ui.pdf_export import report_html

START = datetime(2026, 12, 5, 10, 0, 0)


def make_app(qtbot: QtBot) -> tuple[AppView, Rig]:
    view = AppView()
    qtbot.addWidget(view)
    rig = Rig(2, Wiring.DIRECT, started_at=START)
    view.set_rig(rig)
    return view, rig


def two_taps(view: AppView, rig: Rig) -> None:
    rig.tap("DEADBEEF", 2)
    rig.advance(1.0)
    rig.tap("3E640E07", 1)
    rig.advance(0.1)
    view.show_state(rig.state())


def test_banner_follows_emergency(qtbot: QtBot) -> None:
    view, rig = make_app(qtbot)
    assert view.banner.isHidden()
    view.emergency_button.click()
    assert rig.state().emergency
    assert not view.banner.isHidden()
    assert view.emergency_button.text() == "Emergency OFF"


def test_doors_tab_shows_names_lock_state_and_last_activity(qtbot: QtBot) -> None:
    view, rig = make_app(qtbot)
    rig.tap("3E640E07", 1)
    rig.advance(0.1)
    view.show_state(rig.state())
    assert view.doors_table.item(0, 0).text() == "Room 101"
    assert view.doors_table.item(0, 1).text() == "open"
    assert "3E640E07" in view.doors_table.item(0, 2).text()


def test_renaming_a_door_in_the_table(qtbot: QtBot) -> None:
    view, rig = make_app(qtbot)
    view.doors_table.item(1, 0).setText("Suite")
    assert rig.state().doors[1].name == "Suite"


def test_adding_a_card(qtbot: QtBot) -> None:
    view, rig = make_app(qtbot)
    view.uid_edit.setText("c0ffee01")
    view.label_edit.setText("Spare 102")
    view.role_combo.setCurrentIndex(view.role_combo.findData(Role.GUEST))
    view.door_combo.setCurrentIndex(view.door_combo.findData(2))
    view.add_button.click()
    assert any(c.uid == "C0FFEE01" and c.door_id == 2 for c in rig.state().cards)
    assert view.cards_table.rowCount() == 5
    assert view.cards_error.text() == ""


def test_a_bad_uid_shows_the_error(qtbot: QtBot) -> None:
    view, _ = make_app(qtbot)
    view.uid_edit.setText("xyz")
    view.label_edit.setText("Bad")
    view.add_button.click()
    assert "8 hex digits" in view.cards_error.text()


def test_revoking_the_selected_card(qtbot: QtBot) -> None:
    view, rig = make_app(qtbot)
    view.cards_table.selectRow(0)
    view.revoke_button.click()
    assert not {c.uid: c for c in rig.state().cards}["3E640E07"].active


def test_log_lists_taps_newest_first_and_shows_photos(qtbot: QtBot) -> None:
    view, rig = make_app(qtbot)
    two_taps(view, rig)
    assert view.log_table.rowCount() == 2
    assert view.log_table.item(0, 2).text() == "Room 101"
    assert view.log_table.item(1, 5).text() == "photo"
    view.log_table.setCurrentCell(1, 0)
    assert not view.photo.pixmap().isNull()


def test_log_filters(qtbot: QtBot) -> None:
    view, rig = make_app(qtbot)
    two_taps(view, rig)
    view.filter_decision.setCurrentIndex(view.filter_decision.findData(Decision.DENY))
    assert view.log_table.rowCount() == 1
    assert view.filters(rig.state().time) == ReportFilters(decision=Decision.DENY)


def test_export_writes_a_pdf(qtbot: QtBot, tmp_path: Path) -> None:
    view, rig = make_app(qtbot)
    two_taps(view, rig)
    path = tmp_path / "log.pdf"
    view.export_to(path)
    data = path.read_bytes()
    assert data.startswith(b"%PDF")
    assert b"/Page" in data
    assert view.log_status.text() == "Saved log.pdf"


def test_report_html_lists_every_row_with_its_photo() -> None:
    rig = Rig(2, Wiring.DIRECT, started_at=START)
    rig.tap("DEADBEEF", 2)
    rig.advance(0.1)
    html = report_html(rig.report(ReportFilters(), START))
    assert "DEADBEEF" in html and "Unknown card" in html and 'src="frame:0"' in html
```

- [ ] **Step 2: Run the tests to see them fail**

Run: `.venv\Scripts\python -m pytest tests/ui/test_app_view.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'keycardsim.ui.app_view'`.

- [ ] **Step 3: Write the camera frame drawing**

`keycardsim/ui/frame_image.py`:
```python
"""Draws a camera Frame as a picture: a person at a door with a timestamp overlay."""

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen

from keycardsim.model.records import Frame


def draw_frame(frame: Frame, time_text: str, width: int = 320, height: int = 240) -> QImage:
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(QColor("#1d2330"))
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    door = QRectF(width * 0.35, height * 0.18, width * 0.3, height * 0.82)
    painter.fillRect(door, QColor("#3a4254"))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#8a93a6"))
    head = width * 0.12
    painter.drawEllipse(QRectF(width * 0.44, height * 0.32, head, head))
    body = QRectF(width * 0.40, height * 0.32 + head * 1.1, width * 0.2, height * 0.45)
    painter.drawRoundedRect(body, 12, 12)
    painter.setPen(QColor("#f5f7fa"))
    painter.setFont(QFont("Consolas", max(7, height // 22)))
    top = QRectF(8, 6, width - 16, 20)
    painter.drawText(top, Qt.AlignmentFlag.AlignLeft, f"CAM  {frame.door_name}")
    painter.drawText(top, Qt.AlignmentFlag.AlignRight, time_text)
    bottom = QRectF(8, height - 26, width - 16, 20)
    painter.drawText(bottom, Qt.AlignmentFlag.AlignLeft, f"Card {frame.uid}")
    painter.setPen(QPen(QColor("#ff4545"), 2))
    painter.setBrush(QColor("#ff4545"))
    painter.drawEllipse(QRectF(width - 20, 32, 8, 8))
    painter.end()
    return image
```

- [ ] **Step 4: Write the PDF export**

`keycardsim/ui/pdf_export.py`:
```python
"""Writes a LogReport to an A4 PDF with Qt's own PDF writer (page numbers come from Qt)."""

from html import escape
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QPageSize, QPdfWriter, QTextDocument

from keycardsim.model.report import LogReport, ReportRow
from keycardsim.ui.frame_image import draw_frame

PHOTO_WIDTH = 96


def report_html(report: LogReport) -> str:
    s = report.summary
    denials = ", ".join(f"{escape(r.value)}: {n}" for r, n in s.denials.items()) or "none"
    per_door = ", ".join(f"{escape(name)}: {n}" for name, n in s.per_door.items()) or "none"
    emergencies = "<br>".join(escape(line) for line in s.emergencies) or "none"
    rows = "".join(_row_html(index, row) for index, row in enumerate(report.rows))
    return f"""
<h1 style="font-size:16pt">{escape(report.title)}</h1>
<p>System: {escape(report.system)}<br>
Generated: {escape(report.generated)}<br>
Filters: {escape(report.filters)}</p>
<h2 style="font-size:12pt">Summary</h2>
<table cellpadding="3">
<tr><td>Entries</td><td>{s.total}</td></tr>
<tr><td>Unlocks</td><td>{s.unlocks}</td></tr>
<tr><td>Denials</td><td>{denials}</td></tr>
<tr><td>Per door</td><td>{per_door}</td></tr>
<tr><td>Emergency</td><td>{emergencies}</td></tr>
</table>
<h2 style="font-size:12pt">Entries, newest first</h2>
<table border="1" cellspacing="0" cellpadding="3" width="100%">
<tr><th>Time</th><th>Door</th><th>Card</th><th>UID</th><th>Decision</th><th>Reason</th>
<th>Photo</th></tr>
{rows}
</table>"""


def _row_html(index: int, row: ReportRow) -> str:
    photo = "" if row.frame is None else f'<img src="frame:{index}" width="{PHOTO_WIDTH}">'
    cells = (row.time, row.door, row.card, row.uid, row.decision.value, row.reason.value)
    return "<tr>" + "".join(f"<td>{escape(c)}</td>" for c in cells) + f"<td>{photo}</td></tr>"


def export_pdf(report: LogReport, path: Path) -> None:
    document = QTextDocument()
    for index, row in enumerate(report.rows):
        if row.frame is not None:
            image = draw_frame(row.frame, row.time, 192, 144)
            document.addResource(
                QTextDocument.ResourceType.ImageResource.value, QUrl(f"frame:{index}"), image
            )
    document.setHtml(report_html(report))
    writer = QPdfWriter(str(path))
    writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    writer.setTitle(report.title)
    document.print_(writer)
```

- [ ] **Step 5: Write the app view**

`keycardsim/ui/app_view.py`:
```python
"""The built-in hotel app: emergency, doors, cards and the access log with PDF export."""

from collections.abc import Callable, Sequence
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from keycardsim.model.records import Decision, Role
from keycardsim.model.report import ReportFilters, ReportRow, format_time
from keycardsim.model.rig import Rig, RigState
from keycardsim.ui.frame_image import draw_frame
from keycardsim.ui.pdf_export import export_pdf

TIME_RANGES: list[tuple[str, float | None]] = [
    ("Whole session", None),
    ("Last 5 minutes", 300.0),
    ("Last 15 minutes", 900.0),
    ("Last hour", 3600.0),
]
EDIT_ON_DOUBLE_CLICK = (
    QAbstractItemView.EditTrigger.DoubleClicked | QAbstractItemView.EditTrigger.EditKeyPressed
)


def _table(headers: list[str]) -> QTableWidget:
    table = QTableWidget(0, len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.verticalHeader().setVisible(False)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.horizontalHeader().setStretchLastSection(True)
    return table


def _item(text: str, key: object = None, editable: bool = False) -> QTableWidgetItem:
    item = QTableWidgetItem(text)
    if key is not None:
        item.setData(Qt.ItemDataRole.UserRole, key)
    if not editable:
        item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
    return item


def _error_label() -> QLabel:
    label = QLabel()
    label.setStyleSheet("color: #ff6b6b;")
    label.setWordWrap(True)
    return label


def _refill(combo: QComboBox, items: Sequence[tuple[str, object]]) -> None:
    """Replace a combo's items, keeping the chosen one when it still exists."""
    chosen = combo.currentData()
    combo.blockSignals(True)
    combo.clear()
    for text, data in items:
        combo.addItem(text, data)
    combo.setCurrentIndex(max(combo.findData(chosen), 0))
    combo.blockSignals(False)


class AppView(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self._rig: Rig | None = None
        self._state: RigState | None = None
        self._filling = False
        self._keys: dict[str, object] = {}
        self._rows: list[ReportRow] = []
        self.banner = QLabel("EMERGENCY ACTIVE: every door opens on any card")
        self.banner.setStyleSheet(
            "background: #b3261e; color: white; font-weight: 700; padding: 6px;"
        )
        self.banner.hide()
        self.emergency_button = QPushButton("Emergency ON")
        self.emergency_button.clicked.connect(self._toggle_emergency)
        self.tabs = QTabWidget()
        self.tabs.addTab(self._doors_tab(), "Doors")
        self.tabs.addTab(self._cards_tab(), "Cards")
        self.tabs.addTab(self._log_tab(), "Log")
        title = QLabel("Hotel app")
        title.setStyleSheet("font-weight: 700; font-size: 14px;")
        top = QHBoxLayout()
        top.addWidget(title)
        top.addStretch()
        top.addWidget(self.emergency_button)
        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(self.banner)
        layout.addWidget(self.tabs)

    def set_rig(self, rig: Rig) -> None:
        self._rig = rig
        self._keys.clear()
        self.show_state(rig.state())

    def show_state(self, state: RigState) -> None:
        self._state = state
        self.banner.setVisible(state.emergency)
        self.emergency_button.setText("Emergency OFF" if state.emergency else "Emergency ON")
        self._show_door_choices(state)
        self._show_doors(state)
        self._show_cards(state)
        self._show_log(state)

    def filters(self, now: float) -> ReportFilters:
        door = self.filter_door.currentData()
        decision = self.filter_decision.currentData()
        seconds = self.filter_time.currentData()
        return ReportFilters(
            door_id=None if door is None else int(door),
            decision=None if decision is None else Decision(decision),
            since=None if seconds is None else now - float(seconds),
        )

    def export_to(self, path: Path) -> None:
        state = self._need_state()
        report = self._need_rig().report(self.filters(state.time), datetime.now())
        export_pdf(report, path)
        self.log_status.setText(f"Saved {path.name}")

    # --- tabs -----------------------------------------------------------------------------

    def _doors_tab(self) -> QWidget:
        self.doors_table = _table(["Name", "Lock", "Last activity"])
        self.doors_table.setEditTriggers(EDIT_ON_DOUBLE_CLICK)
        self.doors_table.itemChanged.connect(self._door_renamed)
        self.doors_error = _error_label()
        page = QWidget()
        box = QVBoxLayout(page)
        box.addWidget(QLabel("Double-click a name to rename the door."))
        box.addWidget(self.doors_table)
        box.addWidget(self.doors_error)
        return page

    def _cards_tab(self) -> QWidget:
        self.cards_table = _table(["UID", "Label", "Role", "Door", "Status"])
        self.cards_table.setEditTriggers(EDIT_ON_DOUBLE_CLICK)
        self.cards_table.itemChanged.connect(self._card_renamed)
        self.uid_edit = QLineEdit()
        self.uid_edit.setPlaceholderText("UID, 8 hex digits")
        self.label_edit = QLineEdit()
        self.label_edit.setPlaceholderText("Label")
        self.role_combo = QComboBox()
        for role in Role:
            self.role_combo.addItem(role.value.capitalize(), role)
        self.door_combo = QComboBox()
        self.add_button = QPushButton("Add card")
        self.add_button.clicked.connect(self._add_card)
        self.revoke_button = QPushButton("Revoke selected")
        self.revoke_button.clicked.connect(self._revoke)
        self.move_combo = QComboBox()
        self.move_button = QPushButton("Move selected to door")
        self.move_button.clicked.connect(self._move)
        self.cards_error = _error_label()
        add_row = QHBoxLayout()
        for widget in (self.uid_edit, self.label_edit, self.role_combo, self.door_combo):
            add_row.addWidget(widget)
        add_row.addWidget(self.add_button)
        edit_row = QHBoxLayout()
        edit_row.addWidget(self.revoke_button)
        edit_row.addStretch()
        edit_row.addWidget(self.move_combo)
        edit_row.addWidget(self.move_button)
        page = QWidget()
        box = QVBoxLayout(page)
        box.addLayout(add_row)
        box.addLayout(edit_row)
        box.addWidget(self.cards_table)
        box.addWidget(self.cards_error)
        return page

    def _log_tab(self) -> QWidget:
        self.filter_door = QComboBox()
        self.filter_decision = QComboBox()
        self.filter_decision.addItem("All decisions", None)
        self.filter_decision.addItem("Unlock", Decision.UNLOCK)
        self.filter_decision.addItem("Deny", Decision.DENY)
        self.filter_time = QComboBox()
        for text, seconds in TIME_RANGES:
            self.filter_time.addItem(text, seconds)
        for combo in (self.filter_door, self.filter_decision, self.filter_time):
            combo.currentIndexChanged.connect(self._filters_changed)
        self.export_button = QPushButton("Export PDF…")
        self.export_button.clicked.connect(self._export)
        self.log_table = _table(["Time", "Door", "Card", "Decision", "Reason", "Photo"])
        self.log_table.currentCellChanged.connect(self._show_photo)
        self.photo = QLabel("Select a denied entry with a photo to see it.")
        self.photo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.photo.setMinimumHeight(130)
        self.log_status = QLabel()
        filters = QHBoxLayout()
        for widget in (self.filter_door, self.filter_decision, self.filter_time):
            filters.addWidget(widget)
        filters.addStretch()
        filters.addWidget(self.export_button)
        page = QWidget()
        box = QVBoxLayout(page)
        box.addLayout(filters)
        box.addWidget(self.log_table, 1)
        box.addWidget(self.photo)
        box.addWidget(self.log_status)
        return page

    # --- showing state ----------------------------------------------------------------------

    def _changed(self, name: str, key: object) -> bool:
        if name in self._keys and self._keys[name] == key:
            return False
        self._keys[name] = key
        return True

    def _show_door_choices(self, state: RigState) -> None:
        names = [(door.name, door.id) for door in state.doors]
        if not self._changed("names", tuple(names)):
            return
        _refill(self.door_combo, names)
        _refill(self.move_combo, names)
        _refill(self.filter_door, [("All doors", None), *names])

    def _show_doors(self, state: RigState) -> None:
        last: dict[int, str] = {}
        for entry in state.log:
            when = format_time(state.started_at, entry.time)[11:]
            last[entry.door_id] = f"{when} · {entry.uid} · {entry.reason.value}"
        rows = [
            (d.id, d.name, "open" if d.lock_open else "locked", last.get(d.id, "none yet"))
            for d in state.doors
        ]
        if not self._changed("doors", tuple(rows)):
            return
        self._filling = True
        self.doors_table.setRowCount(len(rows))
        for row, (door_id, name, lock, activity) in enumerate(rows):
            self.doors_table.setItem(row, 0, _item(name, door_id, editable=True))
            self.doors_table.setItem(row, 1, _item(lock))
            self.doors_table.setItem(row, 2, _item(activity))
        self._filling = False

    def _show_cards(self, state: RigState) -> None:
        names = {door.id: door.name for door in state.doors}
        if not self._changed("cards", (tuple(state.cards), tuple(names.items()))):
            return
        self._filling = True
        self.cards_table.setRowCount(len(state.cards))
        for row, card in enumerate(state.cards):
            door = "all doors" if card.door_id is None else names[card.door_id]
            cells = [
                _item(card.uid, card.uid),
                _item(card.label, card.uid, editable=True),
                _item(card.role.value),
                _item(door),
                _item("active" if card.active else "revoked"),
            ]
            for column, item in enumerate(cells):
                self.cards_table.setItem(row, column, item)
        self._filling = False

    def _show_log(self, state: RigState) -> None:
        key = (
            len(state.log),
            self.filter_door.currentIndex(),
            self.filter_decision.currentIndex(),
            self.filter_time.currentIndex(),
            tuple(door.name for door in state.doors),
        )
        if not self._changed("log", key):
            return
        self._rows = self._need_rig().report(self.filters(state.time), datetime.now()).rows
        self.log_table.setRowCount(len(self._rows))
        for row, entry in enumerate(self._rows):
            cells = [
                entry.time[11:],
                entry.door,
                entry.card,
                entry.decision.value,
                entry.reason.value,
                "photo" if entry.frame is not None else "",
            ]
            for column, text in enumerate(cells):
                self.log_table.setItem(row, column, _item(text))
        self.log_status.setText(f"{len(self._rows)} entries")

    # --- actions ----------------------------------------------------------------------------

    def _attempt(self, errors: QLabel, action: Callable[[], object]) -> bool:
        try:
            action()
        except ValueError as exc:
            errors.setText(str(exc))
            return False
        errors.clear()
        return True

    def _toggle_emergency(self) -> None:
        self._need_rig().set_emergency(not self._need_state().emergency)
        self._refresh()

    def _add_card(self) -> None:
        rig = self._need_rig()
        role = Role(self.role_combo.currentData())
        door_id = None if role is Role.ADMIN else int(self.door_combo.currentData())
        uid, label = self.uid_edit.text(), self.label_edit.text()
        if self._attempt(self.cards_error, lambda: rig.add_card(uid, label, role, door_id)):
            self.uid_edit.clear()
            self.label_edit.clear()
        self._refresh()

    def _revoke(self) -> None:
        rig, uid = self._need_rig(), self._selected_uid()
        if uid is None:
            self.cards_error.setText("Select a card first.")
            return
        self._attempt(self.cards_error, lambda: rig.revoke_card(uid))
        self._refresh()

    def _move(self) -> None:
        rig, uid = self._need_rig(), self._selected_uid()
        if uid is None:
            self.cards_error.setText("Select a card first.")
            return
        door_id = int(self.move_combo.currentData())
        self._attempt(self.cards_error, lambda: rig.assign_card(uid, door_id))
        self._refresh()

    def _selected_uid(self) -> str | None:
        row = self.cards_table.currentRow()
        if row < 0:
            return None
        return str(self.cards_table.item(row, 0).data(Qt.ItemDataRole.UserRole))

    def _door_renamed(self, item: QTableWidgetItem) -> None:
        if self._filling or item.column() != 0:
            return
        rig, name = self._need_rig(), item.text()
        door_id = int(item.data(Qt.ItemDataRole.UserRole))
        self._attempt(self.doors_error, lambda: rig.rename_door(door_id, name))
        self._keys.pop("doors", None)
        self._keys.pop("names", None)

    def _card_renamed(self, item: QTableWidgetItem) -> None:
        if self._filling or item.column() != 1:
            return
        rig, uid, label = self._need_rig(), str(item.data(Qt.ItemDataRole.UserRole)), item.text()
        self._attempt(self.cards_error, lambda: rig.rename_card(uid, label))
        self._keys.pop("cards", None)

    def _filters_changed(self, _index: int) -> None:
        self._keys.pop("log", None)
        if self._state is not None:
            self._show_log(self._state)

    def _show_photo(self, row: int, _column: int, _old_row: int, _old_column: int) -> None:
        entry = self._rows[row] if 0 <= row < len(self._rows) else None
        if entry is None or entry.frame is None:
            self.photo.setText("No photo for this entry.")
            return
        self.photo.setPixmap(QPixmap.fromImage(draw_frame(entry.frame, entry.time)))

    def _export(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "Export access log", "access-log.pdf", "PDF files (*.pdf)"
        )
        if path:
            self.export_to(Path(path))

    def _refresh(self) -> None:
        self.show_state(self._need_rig().state())

    def _need_rig(self) -> Rig:
        if self._rig is None:
            raise RuntimeError("set_rig() first")
        return self._rig

    def _need_state(self) -> RigState:
        if self._state is None:
            raise RuntimeError("set_rig() first")
        return self._state
```

- [ ] **Step 6: Run tests, lint and types**

Run: `.venv\Scripts\python -m pytest tests/ui/test_app_view.py -v; .venv\Scripts\python -m ruff check .; .venv\Scripts\python -m mypy`
Expected: 10 passed; ruff and mypy clean.

- [ ] **Step 7: Check the PDF by eye**

Run (opens the PDF in the default viewer):
```
.venv\Scripts\python -c "import os, sys; from datetime import datetime; from pathlib import Path; from PySide6.QtWidgets import QApplication; from keycardsim.model.pins import Wiring; from keycardsim.model.report import ReportFilters; from keycardsim.model.rig import Rig; from keycardsim.ui.pdf_export import export_pdf; app = QApplication(sys.argv); rig = Rig(2, Wiring.DIRECT); rig.tap('DEADBEEF', 2); rig.advance(1); rig.tap('3E640E07', 1); rig.advance(1); export_pdf(rig.report(ReportFilters(), datetime.now()), Path('check.pdf')); os.startfile('check.pdf')"
```
Expected:
- an A4 page with the title, system line and summary;
- the entries table, with a small camera picture on the unknown-card row;
- a page number at the bottom.

Then delete `check.pdf`.

- [ ] **Step 8: Commit**

```
git add keycardsim/ui/frame_image.py keycardsim/ui/pdf_export.py keycardsim/ui/app_view.py tests/ui/test_app_view.py
git commit -m "Add the built-in hotel app with doors, cards, log and PDF export"
```

---

### Task 12: Electrical panel

**Files:**
- Create: `keycardsim/ui/electrical_view.py`
- Test: `tests/ui/test_electrical_view.py`

**Interfaces:**
- Consumes: `Rig`, `RigState` (Task 9); `Check`, `Status`, `release`, `release_current`, `release_stop_seconds` (Task 7); `parts` (Task 7); `DiodeMode` (Task 5).
- Produces:
  - `ReleaseChart(QWidget)` with `mode` and `set_mode(mode)`.
  - `ElectricalView(QWidget)`:
    - methods: `set_rig(rig)`, `show_state(state)`
    - attributes: `bars: dict[str, QProgressBar]` (keys `"12 V"`, `"5 V"`, `"3.3 V"`), `radios: dict[DiodeMode, QRadioButton]`, `chart`, `explanation`, `checks_table`

- [ ] **Step 1: Write the failing tests**

`tests/ui/test_electrical_view.py`:
```python
from pytestqt.qtbot import QtBot

from keycardsim.model.devices import DiodeMode
from keycardsim.model.pins import Wiring
from keycardsim.model.rig import Rig
from keycardsim.ui.electrical_view import ElectricalView


def make_view(qtbot: QtBot) -> tuple[ElectricalView, Rig]:
    view = ElectricalView()
    qtbot.addWidget(view)
    rig = Rig(2, Wiring.DIRECT)
    view.set_rig(rig)
    return view, rig


def test_choosing_a_diode_mode(qtbot: QtBot) -> None:
    view, rig = make_view(qtbot)
    view.radios[DiodeMode.BACKWARDS].click()
    assert rig.state().diode is DiodeMode.BACKWARDS
    assert view.chart.mode is DiodeMode.BACKWARDS
    assert "short" in view.explanation.text()


def test_checks_table_lists_every_check(qtbot: QtBot) -> None:
    view, rig = make_view(qtbot)
    view.show_state(rig.state())
    assert view.checks_table.rowCount() == len(rig.state().electrical.checks)
    assert view.checks_table.item(2, 0).text() == "12 V supply"
    assert view.checks_table.item(2, 1).text() == "flagged"


def test_bars_show_now_and_worst(qtbot: QtBot) -> None:
    view, rig = make_view(qtbot)
    rig.tap("3E640E07", 1)
    rig.advance(0.1)
    view.show_state(rig.state())
    text = view.bars["12 V"].format()
    assert "0.80 A now" in text and "1.60 A worst" in text


def test_the_chart_paints_in_every_mode(qtbot: QtBot) -> None:
    view, _ = make_view(qtbot)
    view.chart.resize(320, 160)
    for mode in DiodeMode:
        view.chart.set_mode(mode)
        assert not view.chart.grab().isNull()
```

- [ ] **Step 2: Run the tests to see them fail**

Run: `.venv\Scripts\python -m pytest tests/ui/test_electrical_view.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'keycardsim.ui.electrical_view'`.

- [ ] **Step 3: Write the electrical panel**

`keycardsim/ui/electrical_view.py`:
```python
"""Electrical panel: power bars, diode selector with the release-current chart, limit checks."""

from collections.abc import Callable

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPaintEvent, QPen
from PySide6.QtWidgets import (
    QButtonGroup,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QRadioButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from keycardsim.model import parts
from keycardsim.model.devices import DiodeMode
from keycardsim.model.electrical import (
    Check,
    Status,
    release,
    release_current,
    release_stop_seconds,
)
from keycardsim.model.rig import Rig, RigState

DIODE_LABELS = {
    DiodeMode.CORRECT: "Correct (stripe to +12 V)",
    DiodeMode.MISSING: "Missing",
    DiodeMode.BACKWARDS: "Backwards",
}
STATUS_COLORS = {Status.OK: "#3ddc84", Status.FLAGGED: "#ff6b6b", Status.NOTE: "#9aa4b5"}
CHART_MS = 12.0
CHART_TEXT = {
    DiodeMode.MISSING: "Arcs over: the current stops in microseconds",
    DiodeMode.BACKWARDS: "Short circuit: no lock current at all",
}


class ReleaseChart(QWidget):
    """Lock current after the relay opens, with the diode fitted correctly."""

    def __init__(self) -> None:
        super().__init__()
        self.mode = DiodeMode.CORRECT
        self.setMinimumHeight(150)

    def set_mode(self, mode: DiodeMode) -> None:
        self.mode = mode
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#151a22"))
        area = QRectF(self.rect()).adjusted(44, 12, -12, -28)
        painter.setPen(QPen(QColor("#596273"), 1))
        painter.drawRect(area)
        painter.setPen(QColor("#e8ecf2"))
        painter.drawText(QPointF(4, area.top() + 10), f"{parts.LOCK_AMPS:.1f} A")
        painter.drawText(QPointF(4, area.bottom()), "0 A")
        painter.drawText(QPointF(area.left(), area.bottom() + 18), "0 ms")
        painter.drawText(QPointF(area.right() - 40, area.bottom() + 18), f"{CHART_MS:.0f} ms")
        if self.mode is not DiodeMode.CORRECT:
            painter.setPen(QColor("#ff6b6b"))
            painter.drawText(area, Qt.AlignmentFlag.AlignCenter, CHART_TEXT[self.mode])
            painter.end()
            return
        path = QPainterPath()
        for step in range(101):
            t = CHART_MS / 1000 * step / 100
            x = area.left() + area.width() * step / 100
            y = area.bottom() - area.height() * release_current(t) / parts.LOCK_AMPS
            if step == 0:
                path.moveTo(x, y)
            else:
                path.lineTo(x, y)
        painter.setPen(QPen(QColor("#ff8c1a"), 2))
        painter.drawPath(path)
        stop_ms = release_stop_seconds() * 1000
        stop_x = area.left() + area.width() * stop_ms / CHART_MS
        painter.setPen(QPen(QColor("#9aa4b5"), 1, Qt.PenStyle.DashLine))
        painter.drawLine(QPointF(stop_x, area.top()), QPointF(stop_x, area.bottom()))
        painter.drawText(QPointF(stop_x + 4, area.top() + 24), f"{stop_ms:.1f} ms")
        painter.end()


class ElectricalView(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self._rig: Rig | None = None
        self._checks_key: tuple[Check, ...] | None = None
        self._styles: dict[str, str] = {}
        self.bars: dict[str, QProgressBar] = {}
        for name in ("12 V", "5 V", "3.3 V"):
            bar = QProgressBar()
            bar.setRange(0, 1000)
            bar.setTextVisible(True)
            self.bars[name] = bar
        self.radios: dict[DiodeMode, QRadioButton] = {}
        group = QButtonGroup(self)
        diode_row = QHBoxLayout()
        diode_row.addWidget(QLabel("Flyback diodes:"))
        for mode in DiodeMode:
            radio = QRadioButton(DIODE_LABELS[mode])
            group.addButton(radio)
            radio.toggled.connect(self._diode_slot(mode))
            diode_row.addWidget(radio)
            self.radios[mode] = radio
        diode_row.addStretch()
        self.chart = ReleaseChart()
        self.explanation = QLabel()
        self.explanation.setWordWrap(True)
        self.checks_table = QTableWidget(0, 5)
        self.checks_table.setHorizontalHeaderLabels(
            ["Check", "Status", "Now", "Worst case", "Why / what to do"]
        )
        self.checks_table.verticalHeader().setVisible(False)
        self.checks_table.horizontalHeader().setStretchLastSection(True)
        title = QLabel("Electrical")
        title.setStyleSheet("font-weight: 700; font-size: 14px;")
        layout = QVBoxLayout(self)
        layout.addWidget(title)
        for bar in self.bars.values():
            layout.addWidget(bar)
        layout.addLayout(diode_row)
        layout.addWidget(self.chart)
        layout.addWidget(self.explanation)
        layout.addWidget(self.checks_table, 1)

    def set_rig(self, rig: Rig) -> None:
        self._rig = rig
        self._checks_key = None
        state = rig.state()
        self.radios[state.diode].setChecked(True)
        self.chart.set_mode(state.diode)
        self.explanation.setText(release(state.diode).summary)
        self.show_state(state)

    def show_state(self, state: RigState) -> None:
        report = state.electrical
        found = {check.name: check for check in report.checks}
        now, worst = report.now, report.worst
        self._set_bar(
            "12 V", now.amps_12v, worst.amps_12v, parts.ADAPTER_12V_AMPS, "A",
            found["12 V supply"],
        )  # fmt: skip
        self._set_bar(
            "5 V", now.amps_5v, worst.amps_5v, parts.PI_SUPPLY_AMPS, "A", found["5 V supply"]
        )
        self._set_bar(
            "3.3 V", now.ma_3v3, worst.ma_3v3, parts.RAIL_3V3_LIMIT_MA, "mA",
            found["3.3 V rail"],
        )  # fmt: skip
        key = tuple(report.checks)
        if key != self._checks_key:
            self._checks_key = key
            self._fill_checks(report.checks)

    def _set_bar(
        self, name: str, now: float, worst: float, limit: float, unit: str, check: Check
    ) -> None:
        bar = self.bars[name]
        bar.setValue(round(min(now / limit, 1.0) * 1000))
        bar.setFormat(
            f"{name}: {now:.2f} {unit} now · {worst:.2f} {unit} worst · limit {limit:g} {unit}"
        )
        style = f"QProgressBar::chunk {{ background: {STATUS_COLORS[check.status]}; }}"
        if self._styles.get(name) != style:
            self._styles[name] = style
            bar.setStyleSheet(style)

    def _fill_checks(self, checks: list[Check]) -> None:
        self.checks_table.setRowCount(len(checks))
        for row, check in enumerate(checks):
            advice = check.reason
            if check.suggestion:
                advice = f"{check.reason}. {check.suggestion}."
            cells = [check.name, check.status.value, check.now, check.worst, advice]
            for column, text in enumerate(cells):
                item = QTableWidgetItem(text)
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                if column == 1:
                    item.setForeground(QColor(STATUS_COLORS[check.status]))
                self.checks_table.setItem(row, column, item)

    def _diode_slot(self, mode: DiodeMode) -> Callable[[bool], None]:
        def chosen(checked: bool) -> None:
            if checked:
                self._choose_diode(mode)

        return chosen

    def _choose_diode(self, mode: DiodeMode) -> None:
        if self._rig is None:
            return  # set_rig() checks the radio before any rig action is needed
        self._rig.set_diode(mode)
        self.chart.set_mode(mode)
        self.explanation.setText(release(mode).summary)
```

- [ ] **Step 4: Run tests, lint and types**

Run: `.venv\Scripts\python -m pytest tests/ui/test_electrical_view.py -v; .venv\Scripts\python -m ruff check .; .venv\Scripts\python -m mypy`
Expected: 4 passed; ruff and mypy clean.

- [ ] **Step 5: Commit**

```
git add keycardsim/ui/electrical_view.py tests/ui/test_electrical_view.py
git commit -m "Add the electrical panel: power bars, diode selector and limit checks"
```

---

### Task 13: Main window, icon and launcher

**Files:**
- Create: `keycardsim/ui/icon.py`, `keycardsim/ui/main_window.py`, `keycardsim/__main__.py`
- Test: `tests/ui/test_main_window.py`

**Interfaces:**
- Consumes: Tasks 3 and 8 to 12.
- Produces:
  - `icon_image(size: int = 256) -> QImage`; `make_icon() -> QIcon`; `python -m keycardsim.ui.icon <path.ico>` writes the icon file.
  - `MainWindow(rooms: int = 2, live: bool = True)`:
    - attributes: `rig: Rig`, `rooms: QSpinBox`, `wiring: QComboBox`, `interference: QCheckBox`, `reinit_fix: QCheckBox`, `reset_button`, `notice: QLabel`, `rig_view`, `tray`, `app_view`, `electrical_view`
    - methods: `rebuild()`, `tick(seconds)`, `refresh()`
  - `keycardsim/__main__.py`: `parse_args(argv: list[str]) -> argparse.Namespace`; `main() -> int`.

- [ ] **Step 1: Write the failing tests**

`tests/ui/test_main_window.py`:
```python
from pathlib import Path

from pytestqt.qtbot import QtBot

from keycardsim.__main__ import parse_args
from keycardsim.model.pins import Wiring
from keycardsim.model.records import Role
from keycardsim.ui.icon import icon_image, make_icon
from keycardsim.ui.main_window import MainWindow


def make_window(qtbot: QtBot, rooms: int = 2) -> MainWindow:
    window = MainWindow(rooms, live=False)
    qtbot.addWidget(window)
    return window


def test_45_rooms_simulate_system_1_with_20_doors(qtbot: QtBot) -> None:
    window = make_window(qtbot, 45)
    assert "3 systems" in window.notice.text()
    assert not window.notice.isHidden()
    assert len(window.rig.state().doors) == 20
    assert window.rig.plan.wiring is Wiring.EXPANDER
    assert not window.wiring.isEnabled()


def test_changing_the_room_count_rebuilds_the_rig(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    window.rooms.setValue(4)
    assert sorted(window.rig_view.drawing().units) == [1, 2, 3, 4]
    assert window.wiring.isEnabled()
    assert window.notice.isHidden()


def test_tick_runs_the_simulation_and_redraws(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    window.rig.tap("3E640E07", 1)
    window.tick(0.1)
    assert window.rig.state().doors[0].lock_open
    assert window.rig_view.drawing().units[1].green.lit


def test_a_card_added_in_the_app_appears_in_the_tray(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    app = window.app_view
    app.uid_edit.setText("C0FFEE01")
    app.label_edit.setText("Spare")
    app.role_combo.setCurrentIndex(app.role_combo.findData(Role.GUEST))
    app.add_button.click()
    window.tick(0.05)
    assert "C0FFEE01" in window.tray.uids()


def test_interference_switches_reach_the_rig(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    window.interference.setChecked(True)
    window.reinit_fix.setChecked(False)
    window.rig.tap("3E640E07", 1)
    window.tick(0.1)
    assert window.rig.state().doors[1].reader_deaf


def test_reset_starts_a_fresh_rig(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    window.rig.tap("3E640E07", 1)
    window.tick(0.1)
    window.reset_button.click()
    assert window.rig.state().log == []


def test_icon(qtbot: QtBot, tmp_path: Path) -> None:
    assert not make_icon().isNull()
    path = tmp_path / "icon.ico"
    assert icon_image().save(str(path), "ICO")
    assert path.stat().st_size > 0


def test_parse_args() -> None:
    assert parse_args([]).rooms == 2
    assert parse_args(["--rooms", "45"]).rooms == 45
```

- [ ] **Step 2: Run the tests to see them fail**

Run: `.venv\Scripts\python -m pytest tests/ui/test_main_window.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'keycardsim.ui.icon'`.

- [ ] **Step 3: Write the icon**

`keycardsim/ui/icon.py`:
```python
"""App icon drawn with Qt: a key card in front of a lock. Run as a module to write the .ico."""

import sys

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QIcon, QImage, QPainter, QPen, QPixmap


def icon_image(size: int = 256) -> QImage:
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    s = size / 256
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(QColor("#e8ecf2"), 18 * s))
    painter.drawArc(QRectF(78 * s, 24 * s, 100 * s, 110 * s), 0, 180 * 16)  # shackle
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#3ddc84"))
    painter.drawRoundedRect(QRectF(56 * s, 78 * s, 144 * s, 118 * s), 18 * s, 18 * s)
    painter.setBrush(QColor("#1e4fa3"))
    painter.drawRoundedRect(QRectF(20 * s, 132 * s, 156 * s, 100 * s), 14 * s, 14 * s)
    painter.setBrush(QColor("#ffd84d"))
    painter.drawRoundedRect(QRectF(40 * s, 162 * s, 40 * s, 30 * s), 5 * s, 5 * s)  # chip
    painter.end()
    return image


def make_icon() -> QIcon:
    return QIcon(QPixmap.fromImage(icon_image()))


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: python -m keycardsim.ui.icon <path.ico>")
        return 2
    _app = QGuiApplication(argv[:1])  # Qt painting needs an application object
    if not icon_image().save(argv[1], "ICO"):
        print(f"could not write {argv[1]}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
```

- [ ] **Step 4: Write the main window**

`keycardsim/ui/main_window.py`:
```python
"""Main window: top bar, drawn rig with card tray, hotel app and electrical panel."""

from PySide6.QtCore import QElapsedTimer, Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QSpinBox,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from keycardsim.model.limits import plan_systems, systems_notice
from keycardsim.model.pins import MAX_DIRECT_DOORS, WIRING_LABELS, Wiring, effective_wiring
from keycardsim.model.report import format_time
from keycardsim.model.rig import Rig
from keycardsim.ui.app_view import AppView
from keycardsim.ui.card_tray import CardTray
from keycardsim.ui.electrical_view import ElectricalView
from keycardsim.ui.icon import make_icon
from keycardsim.ui.rig_view import RigView

TITLE = "Smart Hotel Key Card Simulator"
TICK_MS = 50
MAX_TICK_SECONDS = 0.5  # after a stall (window dragged), do not jump far ahead
MAX_ROOMS = 9999


class MainWindow(QMainWindow):
    def __init__(self, rooms: int = 2, live: bool = True) -> None:
        super().__init__()
        self.setWindowTitle(TITLE)
        self.setWindowIcon(make_icon())
        self.rooms = QSpinBox()
        self.rooms.setRange(1, MAX_ROOMS)
        self.rooms.setValue(rooms)
        self.wiring = QComboBox()
        for wiring in Wiring:
            self.wiring.addItem(WIRING_LABELS[wiring], wiring)
        self.interference = QCheckBox("Reader interference")
        self.reinit_fix = QCheckBox("Re-init fix")
        self.reinit_fix.setChecked(True)
        self.reset_button = QPushButton("Reset")
        self.clock_label = QLabel()
        self.notice = QLabel()
        self.notice.setStyleSheet("color: #ffb347; font-weight: 700;")
        self.rig_view = RigView()
        self.tray = CardTray()
        self.app_view = AppView()
        self.electrical_view = ElectricalView()
        self.setCentralWidget(self._layout())
        self.rig: Rig
        self.rebuild()
        self.rooms.valueChanged.connect(self.rebuild)
        self.wiring.currentIndexChanged.connect(self.rebuild)
        self.reset_button.clicked.connect(self.rebuild)
        self.interference.toggled.connect(self._interference_changed)
        self.reinit_fix.toggled.connect(self._reinit_fix_changed)
        self._elapsed = QElapsedTimer()
        self._timer = QTimer(self)
        self._timer.setInterval(TICK_MS)
        self._timer.timeout.connect(self._on_timer)
        if live:
            self._elapsed.start()
            self._timer.start()

    def rebuild(self) -> None:
        systems = plan_systems(self.rooms.value())
        doors = systems[0]
        self.notice.setText(systems_notice(systems))
        self.notice.setVisible(len(systems) > 1)
        if doors > MAX_DIRECT_DOORS:
            self.wiring.blockSignals(True)
            self.wiring.setCurrentIndex(self.wiring.findData(Wiring.EXPANDER))
            self.wiring.blockSignals(False)
        self.wiring.setEnabled(3 <= doors <= MAX_DIRECT_DOORS)
        self.rig = Rig(doors, effective_wiring(doors, Wiring(self.wiring.currentData())))
        self.rig.set_interference(self.interference.isChecked())
        self.rig.set_reinit_fix(self.reinit_fix.isChecked())
        self.rig_view.set_rig(self.rig)
        self.app_view.set_rig(self.rig)
        self.electrical_view.set_rig(self.rig)
        self.refresh()

    def tick(self, seconds: float) -> None:
        self.rig.advance(seconds)
        self.refresh()

    def refresh(self) -> None:
        state = self.rig.state()
        self.rig_view.show_state(state)
        self.tray.set_cards(state.cards)
        self.app_view.show_state(state)
        self.electrical_view.show_state(state)
        self.clock_label.setText(f"Simulated {format_time(state.started_at, state.time)[11:]}")

    def _layout(self) -> QWidget:
        top = QHBoxLayout()
        for widget in (
            QLabel("Rooms"),
            self.rooms,
            QLabel("Wiring"),
            self.wiring,
            self.interference,
            self.reinit_fix,
            self.reset_button,
        ):
            top.addWidget(widget)
        top.addStretch()
        top.addWidget(self.clock_label)
        left = QWidget()
        left_box = QVBoxLayout(left)
        left_box.setContentsMargins(0, 0, 0, 0)
        left_box.addWidget(self.rig_view, 1)
        left_box.addWidget(QLabel("Card tray: drag a card onto a reader"))
        self.tray.setMaximumHeight(130)
        left_box.addWidget(self.tray)
        right = QSplitter(Qt.Orientation.Vertical)
        right.addWidget(self.app_view)
        right.addWidget(self.electrical_view)
        main = QSplitter(Qt.Orientation.Horizontal)
        main.addWidget(left)
        main.addWidget(right)
        main.setStretchFactor(0, 3)
        main.setStretchFactor(1, 2)
        central = QWidget()
        box = QVBoxLayout(central)
        box.addLayout(top)
        box.addWidget(self.notice)
        box.addWidget(main, 1)
        return central

    def _interference_changed(self, on: bool) -> None:
        self.rig.set_interference(on)

    def _reinit_fix_changed(self, on: bool) -> None:
        self.rig.set_reinit_fix(on)

    def _on_timer(self) -> None:
        self.tick(min(self._elapsed.restart() / 1000, MAX_TICK_SECONDS))
```

- [ ] **Step 5: Write the launcher**

`keycardsim/__main__.py`:
```python
"""python -m keycardsim [--rooms N]: start the simulator."""

import argparse
import sys

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

from keycardsim.ui.main_window import MainWindow

PALETTE = {
    QPalette.ColorRole.Window: "#161b22",
    QPalette.ColorRole.WindowText: "#e8ecf2",
    QPalette.ColorRole.Base: "#0f1318",
    QPalette.ColorRole.AlternateBase: "#1b2029",
    QPalette.ColorRole.Text: "#e8ecf2",
    QPalette.ColorRole.Button: "#232a35",
    QPalette.ColorRole.ButtonText: "#e8ecf2",
    QPalette.ColorRole.Highlight: "#1e4fa3",
    QPalette.ColorRole.HighlightedText: "#ffffff",
    QPalette.ColorRole.ToolTipBase: "#232a35",
    QPalette.ColorRole.ToolTipText: "#e8ecf2",
    QPalette.ColorRole.PlaceholderText: "#7d8696",
}


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="keycardsim", description="Smart Hotel Key Card simulator"
    )
    parser.add_argument("--rooms", type=int, default=2, help="rooms to start with (default 2)")
    args = parser.parse_args(argv)
    if args.rooms < 1:
        parser.error("--rooms must be at least 1")
    return args


def dark_palette() -> QPalette:
    palette = QPalette()
    for role, color in PALETTE.items():
        palette.setColor(role, QColor(color))
    return palette


def main() -> int:
    args = parse_args(sys.argv[1:])
    app = QApplication(sys.argv[:1])
    app.setStyle("Fusion")
    app.setPalette(dark_palette())
    window = MainWindow(args.rooms)
    window.resize(1600, 950)
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 6: Run the full suite, lint and types**

Run: `.venv\Scripts\python -m pytest -v; .venv\Scripts\python -m ruff check .; .venv\Scripts\python -m mypy`
Expected: every test passes; ruff and mypy clean.

- [ ] **Step 7: Run it and walk through the demo**

Run: `.venv\Scripts\python -m keycardsim`
Check, in order:
1. Drag "Room 101" onto reader 1:
   - the lock opens for 3 s with moving current dots;
   - the green LED and header pin 29 light;
   - pin 11 goes dark (low);
   - the Doors tab shows "open".
2. Drag "Room 102" onto reader 1: the red LED lights for 2 s, and the Log tab shows `wrong_door` with "photo". Select that row to see the frame.
3. Click the red button: the banner shows, both locks open, and they close after 15 s. Click it again: the banner goes.
4. Tick "Reader interference" and untick "Re-init fix", then tap a card. The readers show "disturbed: not reading" and further taps do nothing. Tick the fix back on, click Reset, and tap again: the readers show "re-initialised" and keep working.
5. Choose "Backwards" in the diode selector and tap a card: the supply shows SHORT CIRCUIT and the lock stays LOCKED. Choose "Missing" and tap: "arc!" flashes at the release.
6. Set Rooms to 45: the notice says 3 systems, 20 doors are drawn with 5 MCP23017 chips, and the checks table flags 12 V, 5 V, 3.3 V and USB.
7. Log tab, **Export PDF…**: save, then open the PDF.

- [ ] **Step 8: Commit**

```
git add keycardsim/ui/icon.py keycardsim/ui/main_window.py keycardsim/__main__.py tests/ui/test_main_window.py
git commit -m "Add the main window, app icon and launcher"
```

---

### Task 14: Windows executable

**Files:**
- Create: `build-exe.cmd`

**Interfaces:**
- Consumes: `keycardsim/__main__.py` and `python -m keycardsim.ui.icon` (Task 13).
- Produces: `dist\KeycardSim.exe` (git-ignored).

- [ ] **Step 1: Write the build script**

`build-exe.cmd`:
```bat
@echo off
rem Builds dist\KeycardSim.exe: one file, no console window. Run from the KeycardSim folder.
cd /d "%~dp0"
if not exist assets mkdir assets
.venv\Scripts\python -m keycardsim.ui.icon assets\keycardsim.ico || exit /b 1
.venv\Scripts\pyinstaller --noconfirm --clean --onefile --windowed --name KeycardSim ^
  --icon assets\keycardsim.ico --paths . keycardsim\__main__.py || exit /b 1
echo Built dist\KeycardSim.exe
```

- [ ] **Step 2: Build**

Run: `PS C:\Users\Deniz\Desktop\KeycardSim> .\build-exe.cmd`
Expected: PyInstaller finishes and prints `Built dist\KeycardSim.exe`; the file exists and shows the key-card icon in Explorer.

- [ ] **Step 3: Smoke-check the executable**

Run:
```
PS C:\Users\Deniz\Desktop\KeycardSim> $p = Start-Process .\dist\KeycardSim.exe -PassThru; Start-Sleep -Seconds 10; $p.HasExited
```
Expected: `False`. The simulator window is open with the 2-door rig and no console window. Close it by hand, or run `Stop-Process $p`.

- [ ] **Step 4: Final checks**

Run: `.venv\Scripts\python -m pytest; .venv\Scripts\python -m ruff check .; .venv\Scripts\python -m mypy; git status --short`
Expected:
- every test passes;
- ruff and mypy are clean;
- `git status` lists only `build-exe.cmd` (`build/`, `dist/`, `assets/` and `*.spec` are ignored).

- [ ] **Step 5: Commit**

```
git add build-exe.cmd
git commit -m "Add the Windows executable build"
```
