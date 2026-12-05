# Smart Hotel Key Card: Simulator Design

Date: 2026-12-05. Status: design agreed in conversation; waiting for the written spec to be reviewed.

## 1. Purpose and decisions

The thesis supervisor asked for a simulation that includes the Raspberry Pi, all the circuits and the app.
This is a standalone PySide6 desktop program. It simulates the Pi 4 running its door program, the wired
circuits (readers, relay boards, locks with flyback diodes, LEDs, button, cameras, power supplies) and a
built-in hotel app with a PDF log report. It is also a design tool: it scales up to 20 doors on one Pi and
shows where the Pi 4 and the power supplies reach their limits. Past 20 doors, it suggests adding more systems.

Decisions taken with Deniz:

| Topic | Decision |
|---|---|
| Tool | Self-made simulation; no Proteus, Wokwi or similar |
| Separation | Fully standalone. Imports nothing from the `SmartKeycard` repo and changes nothing in it. The real server and desktop app stay as they are for the real hardware |
| Location | Its own git repo at `Desktop\KeycardSim` |
| Technology | Python 3.13, PySide6 |
| What it shows | Behaviour (digital twin) and the electrical side, in one window |
| Electrical detail | Live values, current path, power budgets, diode selector (correct, missing, backwards) with the release curve |
| Rooms | Any number can be entered; one system takes up to 20 doors (§3.2). Door N is "Room 1NN" (101 to 120) by default and can be renamed |
| More than 20 rooms | The simulator says how many systems are needed and simulates system 1 with 20 doors |
| Extra doors | Wiring choice for 3 to 5 doors: direct GPIO or MCP23017 I/O expanders. Above 5 doors, expanders only |
| Emergency button | Toggles emergency on and off (as `door_demo.py` on the Pi) |
| Reader interference | Can be switched on, along with the 0.3 s re-init fix, to show the bug and the fix |
| Log report | The built-in app exports the access log as a PDF |
| Real code | Nothing in `SmartKeycard` changes. The toggle and re-init behaviour exist only in the simulator |
| Delivery | A Windows executable (`KeycardSim.exe`) once the simulator is finished |

Out of scope: emulating the Pi 4 or Raspberry Pi OS; real GPIO, network or camera access; saving data between
runs; connecting to the real desktop app; simulating more than one system at once.

## 2. Repo layout

```
KeycardSim/
  keycardsim/
    __main__.py         python -m keycardsim
    model/              plain Python, no Qt
      records.py        Door, Card, Frame, LogEntry and the enums they use
      clock.py
      pins.py
      devices.py
      rules.py
      store.py
      pi.py
      electrical.py
      limits.py         system size, per-system limit, systems needed
      parts.py          electrical constants, each with its source or "assumed"
      report.py         log report data (filters, rows, summary) for the PDF
      rig.py
    ui/
      main_window.py
      rig_view.py       the zoomable view, card drops, button clicks
      drawing.py        the scene items of the rig and how they change with RigState
      card_tray.py
      app_view.py
      frame_image.py    draws a camera Frame as an image
      pdf_export.py     draws a LogReport into a PDF (QPdfWriter)
      electrical_view.py
      icon.py           the app icon; also writes the .ico for the build
  tests/
    model/
    ui/
  reference/            handoff material, read-only (HANDOFF.md, netlist.py, falstad/, ...)
  docs/specs/
  build-exe.cmd         builds dist\KeycardSim.exe (see §6)
  pyproject.toml
```

Rules:
- `model/` never imports Qt.
- The UI only reads `Rig.state()` and calls `Rig` actions.
- No file over 500 lines; one job per function.
- A bad precondition raises, for example a door count outside 1 to 20 reaching `Rig`.

## 3. Model

### 3.1 Clock (`clock.py`)
Simulated time in seconds:
- `now`
- `call_later(delay, fn) -> Timer` and `Timer.cancel()`
- `advance(seconds)`, which runs due callbacks in time order

In the app, a 50 ms Qt timer advances it by the real elapsed time. Tests advance it by hand.

### 3.2 System size and limits (`limits.py`)
`MAX_DOORS = 20` per system. `plan_systems(rooms) -> list[int]` splits a room count into systems of at most 20
doors (45 → [20, 20, 5]); fewer than 1 room raises. The UI builds `Rig` with the first system's size.

Why 20, from the Pi 4's limits (sources in §7):

| Limit | Figure | Effect |
|---|---|---|
| GPIO pins | about 12 spare after doors 1 and 2 | direct wiring stops at 5 doors |
| I2C expanders | 8 × MCP23017 (0x20 to 0x27) = 128 outputs, 4 per door | hard ceiling about 34 doors |
| Reader polling | about 5 ms per reader, assumed | 20 readers = 100 ms per round; a 0.5 s tap is still seen several times |
| USB cameras | 3 to 4 streaming at once in practice | more need powered hubs and one-at-a-time capture |
| Reader wiring | RC522 over SPI fails on wires of 1 to 2 m | a bench model; a real hotel needs a controller at each door |

20 leaves margin under the 34-door ceiling for polling, cameras and power. The simulator models the
one-at-a-time capture: a camera is opened only to take a photo.

### 3.3 Pin plan and pin levels (`pins.py`)
`build_pin_plan(doors: int, wiring: Wiring) -> PinPlan`:
- `Wiring` is `DIRECT` (3 to 5 doors only; raises above 5) or `EXPANDER`. For 1 or 2 doors the wiring makes
  no difference.
- Each door gets `DoorPins(cs, rst, relay, green, red)`. An output is either `Gpio(n)` or
  `ExpanderPin(chip, n)`.
- `PinPlan` also maps physical header pins to GPIO numbers (standard 40-pin header) and lists the free GPIOs.

Doors 1 and 2: the verified plan, exactly as built (`reference/HANDOFF.md` §3, `reference/netlist.py`).

| Net | Door 1 | Door 2 |
|---|---|---|
| Reader CS (SDA) | GPIO8 CE0 (pin 24) | GPIO7 CE1 (pin 26) |
| Reader RST | GPIO25 (pin 22) | GPIO24 (pin 18) |
| Relay IN (active low) | GPIO17 (pin 11) | GPIO27 (pin 13) |
| Green LED | GPIO5 (pin 29) | GPIO12 (pin 32) |
| Red LED | GPIO6 (pin 31) | GPIO16 (pin 36) |

Shared:
- SPI: SCK GPIO11 (pin 23), MOSI GPIO10 (pin 19), MISO GPIO9 (pin 21).
- Button: GPIO22 (pin 15) with a pull-up, other terminal to GND.
- Power: 3V3 pin 1, 5V pin 2 (relay JD-VCC), GND pin 6.

Readers 3 and up share reader 1's reset line (GPIO25) in both wiring modes, because the re-init resets every
reader anyway.

Direct GPIO, doors 3 to 5:

| Door | Reader CS | Relay | Green | Red |
|---|---|---|---|---|
| 3 | GPIO4 (pin 7) | GPIO23 (pin 16) | GPIO13 (pin 33) | GPIO19 (pin 35) |
| 4 | GPIO18 (pin 12) | GPIO26 (pin 37) | GPIO20 (pin 38) | GPIO21 (pin 40) |
| 5 | GPIO14 (pin 8) | GPIO15 (pin 10) | GPIO2 (pin 3) | GPIO3 (pin 5) |

4 doors use exactly the 8 plain free GPIOs. Door 5 uses the UART pins (the serial console must be off) and the
I2C pins (they have the board's 1.8 kΩ pull-ups). The pin check flags both.

Expander, doors 3 and up:
- MCP23017 chips on I2C (SDA GPIO2 pin 3, SCL GPIO3 pin 5, 3.3 V supply) at 0x20, 0x21 and so on.
- Each chip serves 4 doors: outputs 0 to 15 are CS, relay, green, red for its first door, then the next door,
  and so on. Door d (3 and up) is on chip (d − 3) // 4, outputs 4·((d − 3) % 4) to +3.
- 20 doors use 5 chips (0x20 to 0x24).
- Chip select through an expander is slower than CE0/CE1, but fine for polling. A real build would drive
  these readers with software chip select; this is noted in the drawing's tooltip.

Relay boards:
- up to 2 doors: one 2-channel board;
- up to 4 doors: one 4-channel board;
- above 4: 8-channel boards, ceil(doors / 8) of them.

`PinLevels` holds the level of every GPIO and expander output. Only the Pi program sets outputs; only devices
set inputs (GPIO22). The model raises if either side writes the other's pins.

### 3.4 Devices (`devices.py`)
- **Reader (RC522):** `place(uid, seconds)` puts a card on it. `read_uid()` returns the UID while a card is
  present and the reader is not deaf, otherwise None. `disturb()` makes it deaf. `reinit()` clears that and
  records the time, so the drawing can show "re-initialised".
- **Relay channel:** energized when its input is low (active low) and JD-VCC has 5 V. When energized, the
  contact joins COM to NO.
- **Lock:** energized when its relay contact is closed and the 12 V supply is not shorted.
- **LED:** lit when its output is high.
- **Button:** `press()` pulls GPIO22 low; `release()` lets the pull-up take it high again. A UI click presses,
  then releases 0.2 s later.
- **Camera:** `capture(door, time, uid) -> Frame`. A frame is data (door name, time, UID); the UI draws it.
  The model makes no images.
- **MCP23017:** counts I2C writes, with the time of the last write, so the SDA/SCL wires can flash. The levels
  of its 16 outputs live in `PinLevels` with every other pin.

### 3.5 Rules (`rules.py`)
`decide(card, door_id, emergency) -> Verdict(decision, reason, photo)`. First match wins:

1. Emergency active: unlock (`emergency`).
2. Unknown card: deny (`unknown_card`), photo.
3. Revoked card: deny (`revoked`).
4. Admin card: unlock (`admin`).
5. Card assigned to this door: unlock (`granted`).
6. Otherwise: deny (`wrong_door`), photo.

### 3.6 Store (`store.py`)
In memory, rebuilt on Reset and whenever the door count or wiring changes. It holds:
- doors: id, name;
- cards: uid, label, role guest/admin, door id or None, active;
- the log: time, door, uid, decision, reason, frame.

Cards can be added, revoked, reassigned and renamed; doors can be renamed. Bad input raises (duplicate UID,
unknown door, empty name).

Starting cards (guest cards only for doors that exist):

| UID | Label | Role | Door | Active |
|---|---|---|---|---|
| 3E640E07 | Room 101 | guest | 1 | yes |
| 5A641007 | Room 102 | guest | 2 | yes |
| A1000103 to A1000120 | Room 103 to Room 120 | guest | 3 to 20 | yes |
| AD000001 | Admin | admin | none | yes |
| 0BAD0001 | Revoked guest | guest | 1 | no |

The card for door d ≥ 3 has UID `A1` followed by 100 + d as six digits (door 7 → `A1000107`). The tray also
always has an unknown card, `DEADBEEF`.

### 3.7 Pi program (`pi.py`)
It talks to the devices only through pin levels and the reader and expander interfaces, the way the real
program does. `step()` runs every 50 ms of simulated time as a repeating clock timer, so a long `advance()`
still runs every step in order.

- **Reading:** poll every reader. A card is ignored if the same card was seen on the same reader less than
  2 s ago. Every read refreshes that time, so a card held on the reader counts once.
- **Unlock:** drive the relay input low and the green LED high for 3 s. Another unlock during the pulse moves
  the end time later, never earlier.
- **Deny:** red LED high for 2 s; a new deny restarts the 2 s.
- **Photo:** on `unknown_card` and `wrong_door`, `camera.capture(...)`, attached to the log entry.
- **Button:** a falling edge on GPIO22 toggles emergency. Edges within 50 ms of the previous one are ignored.
- **Emergency on:** energize every lock for at most 15 s, then release them; emergency stays active. Every scan
  unlocks for 3 s (rule 1).
- **Emergency off:** release every lock now. The app's switch calls the same `set_emergency(active, actor)`.
- **Interference:** when interference is on, every relay change calls `disturb()` on every reader.
- **Re-init fix:** when the fix is on, every relay change (re)starts a 0.3 s timer that calls `reinit()` on
  every reader, as the real program does, whether or not interference is on. With interference on and the fix
  off, the readers stay deaf until Reset.
- **Expander doors:** outputs on `ExpanderPin`s, chip selects included, are written through their MCP23017
  (one I2C write per change).

### 3.8 Electrical model (`electrical.py`, `parts.py`)
`compute(state) -> ElectricalReport`: per-part current and voltage, rail totals, budget figures, and a list of
limit checks. Each check is `ok` or `flagged`, with a one-line reason and, when flagged, a suggestion.
`release(mode) -> Release` serves the diode selector.

Constants in `parts.py`, each with a source:

| Constant | Value | Source |
|---|---|---|
| Lock current | 0.8 A at 12 V (15 Ω) | seller listing maximum (9.6 W) |
| Lock inductance | 50 mH | assumed (same as the Falstad files) |
| 12 V adapter | 1.5 A | adapter label |
| Diode drop, rating | 0.9 V, 1 A | 1N4007 typical |
| LED drop | green 2.1 V, red 2.0 V | assumed typical |
| LED resistor | 220 Ω | as built |
| GPIO limits | 16 mA per pin, 50 mA all pins together | Raspberry Pi GPIO documentation |
| MCP23017 limits | 25 mA per pin, 150 mA per chip | Microchip MCP23017 datasheet |
| Relay coil | 72 mA at 5 V | SRD-05VDC typical |
| Relay input | (3.3 V − 1.2 V) / 1 kΩ ≈ 2.1 mA | assumed optocoupler drop and resistor |
| Reader | 13.5 mA at 3.3 V | NXP MFRC522 datasheet, typical |
| 3.3 V rail limit | 50 mA | eLinux figure, disputed; shown as assumed |
| Pi 4 supply | 3.0 A at 5 V | official power supply |
| Pi 4 own use | 1.2 A | assumed, under load |
| USB camera | 0.2 A each | assumed |
| USB ports | 4; 3 cameras streaming at once in practice | Pi 4; forum reports |
| Reader poll time | 5 ms per reader | assumed |

Values shown:
- **LED:** (3.3 − Vf) / 220 Ω, about 5.5 mA green and 5.9 mA red.
- **12 V load:** energized locks × 0.8 A against the 1.5 A adapter.
- **5 V load:** Pi + energized relay coils (72 mA each) + cameras on the Pi's own USB ports, against 3.0 A.
- **3.3 V load:** readers + relay inputs + MCP23017s.
- **GPIO load:** the sum of currents on GPIO outputs.

Limit checks. Each is shown "now" and "worst case": an emergency with every lock and relay energized, plus
every green LED. Each flagged check has a suggestion:

| Check | Flagged when | Suggestion |
|---|---|---|
| GPIO pins | UART or I2C pins are used for doors | use the expander wiring |
| GPIO current | over 16 mA on a pin or 50 mA in total | move the loads to expanders |
| 12 V | above 1.5 A | a 12 V supply of at least X A, X = 0.8 A × doors, rounded up to a standard size |
| 5 V | above 3.0 A | a separate 5 V supply for the relay boards' JD-VCC |
| 3.3 V rail | above 50 mA (assumed) | a separate 3.3 V regulator for the readers |
| Expander current | over 25 mA per pin or 150 mA per chip | (none expected; shown for completeness) |
| USB cameras | more than 4 (the Pi's ports) | a powered USB hub. Photos are taken one camera at a time, which avoids the 3 to 4 streaming limit |
| Poll round | doors × 5 ms above 250 ms | not reachable at 20 doors; shown for completeness |
| Reader wiring | always shown as a note | readers must sit within about 1 m of the Pi; a real hotel needs a controller per door |

Diode modes (default `correct`):
- **correct:** the current falls through the diode to zero in t0 = (L/R)·ln(1 + I0·R/Vf), about 9 ms. The
  opening contact sees 12 + 0.9 = 12.9 V. `Release` holds the current curve
  i(t) = (I0 + Vf/R)·e^(−tR/L) − Vf/R for the chart.
- **missing:** no path for the current. The voltage rises until the contact arcs (air breaks down near
  300 V). The lock still works; each release flashes an arc mark at the contact.
- **backwards:** the diode shorts the adapter the moment the relay closes. The 12 V supply is marked shorted,
  no lock energizes, and the door stays shut while the Pi believes it is unlocked. Flagged.

The diode mode applies to every lock at once.

### 3.9 Log report (`report.py`)
`build_report(store, filters, generated_at) -> LogReport`. `filters` are door (one or all), decision (unlock,
deny or all) and a time range within the session.

`LogReport` holds:
- a title;
- system info: door count, wiring, generated time;
- a summary: total entries, unlocks, denials by reason, entries per door, emergency on/off times;
- rows, newest first: time, door name, card label or "unknown", UID, decision, reason, and the frame when
  there is a photo.

It is pure data, so the content is unit-tested without Qt.

### 3.10 Rig (`rig.py`)
`Rig(doors, wiring)` builds the clock, pin plan, devices, store, Pi program and electrical model. It is the
only object the UI uses:

- **Actions:** `advance(seconds)`, `tap(uid, door_id)` (card on the reader for 0.5 s), `click_button()`,
  `set_emergency(active)`, `set_interference(on)`, `set_reinit_fix(on)`, `set_diode(mode)`.
- **App actions:** add, revoke, reassign and rename cards; rename doors.
- **Read:** `state() -> RigState`, an immutable snapshot of pin levels, device states, doors, cards, log,
  emergency, power-supply state, electrical report and I2C activity; `report(filters) -> LogReport`.

Changing the door count or wiring means building a new `Rig`.

## 4. UI

One main window. A Qt timer calls `rig.advance` every 50 ms, then redraws from `rig.state()`.

**Top bar**
- **Rooms:** any whole number from 1 up. Above 20, a notice names the split, for example "45 rooms need
  3 systems: 20 + 20 + 5. Simulating system 1 (20 doors)."
- **Wiring:** Direct GPIO or I/O expander. Enabled for 3 to 5 doors; fixed to expander above 5.
- **Switches:** reader interference and re-init fix.
- **Reset.**

**Left: the rig drawing (`rig_view.py`, a QGraphicsScene that zooms and scrolls)**
- **Pi 4:** the 40-pin header with each pin lit when high.
- **Door units in a grid:** each has its reader (labelled with the door name), LEDs with 220 Ω resistors,
  relay channel, and lock with its diode drawn the way the diode mode says.
- **Expander chips:** each MCP23017 is drawn with its 16 outputs.
- **Shared parts:** relay boards, the 12 V supply, the button, the cameras (a USB hub drawn when there are
  more than 4).
- **Wires:**
  - Wires that lead to doors 1 and 2 are drawn in full.
  - For larger systems, wires are bundled into labelled buses (SPI, I2C, 12 V, 5 V), so 20 doors stay readable.
  - Signal wires light when active.
  - SDA/SCL flash on I2C writes.
- **12 V loop:** when a lock is energized, supply +, relay contact, lock, supply − is highlighted with moving
  current dots. In backwards mode the short path is shown in red.
- **Reader badges:** "disturbed" or "re-initialised".
- **Hover:** a pin or wire shows its net, GPIO or expander pin, level and current.
- **Card tray:** one chip per card, plus the unknown card. Dragging a chip onto a reader calls
  `rig.tap(uid, door_id)`. Clicking the button calls `rig.click_button()`.

**Right top: the hotel app (`app_view.py`)**
- **Emergency:** a banner while active, plus an on/off switch.
- **Doors tab:** name (editable), locked or unlocked, last activity.
- **Cards tab:** list; add (UID, label, role, door), revoke, change door.
- **Log tab:**
  - Filters: door, decision, time range.
  - Entries, newest first: time, door, card, decision, reason. A denial with a photo shows the drawn frame.
  - An **Export PDF…** button opens a save dialog, builds `rig.report(filters)`, and writes the PDF through
    `pdf_export.py`. It uses QPdfWriter and a QTextDocument, with no extra dependency. Pages are A4 with a
    title and summary, then the table with small photo thumbnails, and page numbers.

**Right bottom: the electrical panel (`electrical_view.py`)**
- Live values.
- Power bars for 12 V, 5 V and 3.3 V, each showing now and worst case against its limit.
- The diode selector with the release-current chart (QPainter) and a one-line explanation per mode.
- The limit checks table: `ok` or `flagged`, the reason and the suggestion.

## 5. Testing

Tests never touch real hardware; there is none to touch.

**Model tests**
- **Rules:** each of the six rules, and first match wins.
- **Timing** (simulated clock):
  - 3 s pulse, and extending it.
  - 2 s debounce, including a held card counting once.
  - 2 s red LED.
  - Button toggle with the 50 ms edge debounce.
  - Emergency 15 s cap while emergency stays active.
  - Emergency off releases at once.
- **Interference:** a relay change makes the readers deaf. With the fix, they read again 0.3 s later. Without
  it, they stay deaf.
- **Systems:** `plan_systems`: 1 → [1], 20 → [20], 21 → [20, 1], 45 → [20, 20, 5], and 0 raises.
- **Pins:**
  - For every door count 1 to 20 in every allowed wiring, no GPIO or expander output is used twice.
  - Doors 1 and 2 match the table in §3.3, cross-checked against `reference/netlist.py` data copied into the
    test.
  - `DIRECT` above 5 doors raises.
  - The expander count is ceil((doors − 2) / 4).
  - Outputs are driven to the right levels during unlock and deny, on GPIO and on expanders.
  - The relay input is active low.
- **Store:** starting cards per door count; add, revoke and rename; bad input raises.
- **Electrical:**
  - LED currents.
  - 12 V now and worst case. 1 lock is ok; 2 locks (1.6 A) is flagged with a supply suggestion.
  - 5 V and 3.3 V flags appear at the door counts the constants predict.
  - Release time about 9 ms in `correct`.
  - `backwards` shorts the supply and no lock energizes.
  - USB is flagged above 4 cameras.
  - The UART/I2C pin flag appears at 5 doors in direct wiring and not in expander wiring.
- **Report:** filters by door, decision and time; summary counts; row order; frames attached to denials.

**UI tests** (pytest-qt, `QT_QPA_PLATFORM=offscreen`)
- Dragging a card onto a reader adds a log entry and lights the door's LED in the drawing.
- Clicking the button toggles the emergency banner.
- Entering 45 rooms shows the 3-system notice and builds 20 doors.
- Changing the door count rebuilds the drawing with that many readers and locks.
- A card added in the app appears in the tray.
- Choosing a diode mode updates the chart.
- Exporting the log writes a file to a temp path that starts with `%PDF` and has at least one page.

**Checks:** `python -m pytest`, `ruff check .`, `mypy --strict` on `keycardsim`. Dependencies: PySide6;
dev: pytest, pytest-qt, ruff, mypy, pyinstaller.

## 6. Running and the executable

During development, from `PS C:\Users\Deniz\Desktop\KeycardSim>`: `python -m keycardsim`. A `--rooms N` flag
sets the starting room count (default 2).

When the simulator is finished, it ships as a Windows desktop app:
- **Build:** `build-exe.cmd` runs PyInstaller (dev dependency) in one-file, windowed mode, so no console
  window opens.
- **Output:** `dist\KeycardSim.exe` with its own icon. It runs on a Windows PC without Python installed.
- **Check:** the build is checked by starting the .exe once and closing it.
- **Git:** `build/` and `dist/` are git-ignored.

## 7. Sources for the Pi 4 limits

- GPIO current, 16 mA per pin and 50 mA in total: [Raspberry Pi GPIO documentation](https://www.raspberrypi.com/documentation/hardware/raspberrypi/gpio)
- 3.3 V pin, 50 mA (disputed): [element14 thread quoting eLinux](https://community.element14.com/products/raspberry-pi/f/forum/19282/is-maximum-current-from-3-3v-pin-really-50ma/23642)
- USB cameras, 3 to 4 at once in practice and bandwidth errors: [raspberrypi/linux issue 3962](https://github.com/raspberrypi/linux/issues/3962), [GStreamer forum](https://discourse.gstreamer.org/t/multiple-cameras-work-better-on-a-rpi-than-a-gaming-pc/367)
- RC522 cable length and many readers: [Arduino forum, 1 m cable](https://forum.arduino.cc/t/rc522-not-working-after-using-1-meter-cable/1220335), [playfultechnology MFRC522 notes](https://github.com/playfultechnology/arduino-rfid-MFRC522)
- MCP23017: 8 addresses (0x20 to 0x27), 25 mA per pin, 150 mA per chip: Microchip MCP23017 datasheet
