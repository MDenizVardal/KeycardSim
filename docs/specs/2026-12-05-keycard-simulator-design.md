# Smart Hotel Key Card: Simulator Design

Date: 2026-12-05. Status: design approved in conversation; waiting for the written spec to be reviewed.

## 1. Purpose and decisions

The thesis supervisor asked for a simulation that includes the Raspberry Pi, all the circuits and the app.
This is a standalone PySide6 desktop program that simulates the Pi 4 running its door program, the wired
circuits (readers, relay board, locks with flyback diodes, LEDs, button, cameras, 12 V supply) and a built-in
hotel app. It is also a design tool: it scales to 5 doors and shows where the Pi 4 and the power supply hit
their limits.

Decisions taken with Deniz:

| Topic | Decision |
|---|---|
| Tool | Self-made simulation; no Proteus, Wokwi or similar |
| Separation | Fully standalone. Imports nothing from the `SmartKeycard` repo and changes nothing in it. The real server and desktop app stay as they are for the real hardware |
| Location | Its own git repo at `Desktop\KeycardSim` |
| Technology | Python 3.13, PySide6 |
| What it shows | Behaviour (digital twin) and the electrical side, in one window |
| Electrical detail | Live values, current path, 12 V budget, diode selector (correct, missing, backwards) with the release curve |
| Doors | 1 to 5. Door N is "Room 10N" by default and can be renamed |
| Extra doors | A wiring choice: direct GPIO, with the limits checked, or an MCP23017 I/O expander |
| Emergency button | Toggles emergency on and off (as `door_demo.py` on the Pi) |
| Reader interference | Can be switched on, along with the 0.3 s re-init fix, to show the bug and the fix |
| Real code | Nothing in `SmartKeycard` changes. The toggle and re-init behaviour exist only in the simulator |
| Delivery | A Windows executable (`KeycardSim.exe`) once the simulator is finished |

Out of scope: emulating the Pi 4 or Raspberry Pi OS; real GPIO, network or camera access; saving data between
runs; connecting to the real desktop app.

## 2. Repo layout

```
KeycardSim/
  keycardsim/
    __main__.py         python -m keycardsim
    model/              plain Python, no Qt
      clock.py
      pins.py
      devices.py
      rules.py
      store.py
      pi.py
      electrical.py
      parts.py          electrical constants, each with its source or "assumed"
      rig.py
    ui/
      main_window.py
      rig_view.py
      app_view.py
      electrical_view.py
  tests/
    model/
    ui/
  reference/            handoff material, read-only (HANDOFF.md, netlist.py, falstad/, ...)
  docs/specs/
  build-exe.cmd         builds dist\KeycardSim.exe (see §6)
  pyproject.toml
```

Rules: `model/` never imports Qt. The UI only reads `Rig.state()` and calls `Rig` actions. No file over 500
lines; one job per function; a bad precondition raises (for example a door count outside 1 to 5).

## 3. Model

### 3.1 Clock (`clock.py`)
Simulated time in seconds. `now`, `call_later(delay, fn) -> Timer`, `Timer.cancel()`, and `advance(seconds)`,
which runs due callbacks in time order. In the app, a 50 ms Qt timer advances it by the real elapsed time.
Tests advance it by hand.

### 3.2 Pin plan and pin levels (`pins.py`)
`build_pin_plan(doors: int, wiring: Wiring) -> PinPlan`. `Wiring` is `DIRECT` or `EXPANDER`. Each door gets
`DoorPins(cs, rst, relay, green, red)`. An output is either `Gpio(n)` or `ExpanderPin(n)`. `PinPlan` also maps
physical header pins to GPIO numbers (standard 40-pin header) and lists the free GPIOs.

Doors 1 and 2: the verified plan, exactly as built (`reference/HANDOFF.md` §3, `reference/netlist.py`).

| Net | Door 1 | Door 2 |
|---|---|---|
| Reader CS (SDA) | GPIO8 CE0 (pin 24) | GPIO7 CE1 (pin 26) |
| Reader RST | GPIO25 (pin 22) | GPIO24 (pin 18) |
| Relay IN (active low) | GPIO17 (pin 11) | GPIO27 (pin 13) |
| Green LED | GPIO5 (pin 29) | GPIO12 (pin 32) |
| Red LED | GPIO6 (pin 31) | GPIO16 (pin 36) |

Shared: SPI SCK GPIO11 (pin 23), MOSI GPIO10 (pin 19), MISO GPIO9 (pin 21); button GPIO22 (pin 15) with a
pull-up, other terminal to GND; 3V3 pin 1, 5V pin 2 (relay JD-VCC), GND pin 6.

Readers 3 to 5 share reader 1's reset line (GPIO25) in both wiring modes, because the re-init resets every
reader anyway.

Direct GPIO, doors 3 to 5:

| Door | Reader CS | Relay | Green | Red |
|---|---|---|---|---|
| 3 | GPIO4 (pin 7) | GPIO23 (pin 16) | GPIO13 (pin 33) | GPIO19 (pin 35) |
| 4 | GPIO18 (pin 12) | GPIO26 (pin 37) | GPIO20 (pin 38) | GPIO21 (pin 40) |
| 5 | GPIO14 (pin 8) | GPIO15 (pin 10) | GPIO2 (pin 3) | GPIO3 (pin 5) |

4 doors use exactly the 8 plain free GPIOs. Door 5 uses the UART pins (the serial console must be off) and the
I2C pins (they have the board's 1.8 kΩ pull-ups). The pin check flags both.

Expander, doors 3 to 5: an MCP23017 at address 0x20 on I2C (SDA GPIO2 pin 3, SCL GPIO3 pin 5, 3.3 V supply).
Port A outputs GPA0 to GPA7 then GPB0: door 3 relay, green, red; door 4 relay, green, red; door 5 relay, green,
red. Reader chip selects stay on GPIO: door 3 GPIO4, door 4 GPIO18, door 5 GPIO23.

Relay board size: 2-channel for up to 2 doors, 4-channel for up to 4, 8-channel for 5.

`PinLevels` holds the level of every GPIO and expander output. Only the Pi program sets outputs; only
devices set inputs (GPIO22). The model raises if either side writes the other's pins.

### 3.3 Devices (`devices.py`)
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
- **MCP23017:** holds its output levels and counts I2C writes, with the time of the last write, so the SDA/SCL
  wires can flash.

### 3.4 Rules (`rules.py`)
`decide(card, door_id, emergency) -> Verdict(decision, reason, photo)`. First match wins:

1. Emergency active: unlock (`emergency`).
2. Unknown card: deny (`unknown_card`), photo.
3. Revoked card: deny (`revoked`).
4. Admin card: unlock (`admin`).
5. Card assigned to this door: unlock (`granted`).
6. Otherwise: deny (`wrong_door`), photo.

### 3.5 Store (`store.py`)
In memory, rebuilt on Reset and whenever the door count or wiring changes. It holds doors (id, name), cards
(uid, label, role guest/admin, door id or None, active) and the log (time, door, uid, decision, reason, frame).
Cards can be added, revoked, reassigned and renamed; doors can be renamed. Bad input raises (duplicate UID,
unknown door, empty name).

Starting cards (guest cards only for doors that exist):

| UID | Label | Role | Door | Active |
|---|---|---|---|---|
| 3E640E07 | Room 101 | guest | 1 | yes |
| 5A641007 | Room 102 | guest | 2 | yes |
| A1000103 | Room 103 | guest | 3 | yes |
| A1000104 | Room 104 | guest | 4 | yes |
| A1000105 | Room 105 | guest | 5 | yes |
| AD000001 | Admin | admin | none | yes |
| 0BAD0001 | Revoked guest | guest | 1 | no |

The tray also always has an unknown card, `DEADBEEF`.

### 3.6 Pi program (`pi.py`)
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
- **Interference:** when interference is on, every relay change calls `disturb()` on every reader. When the
  re-init fix is on, every relay change (re)starts a 0.3 s timer that calls `reinit()` on every reader. With
  the fix off, the readers stay deaf until Reset. The fix switch only acts while interference is on.
- **Expander doors:** outputs on `ExpanderPin`s are written through the MCP23017 (one write per change).

### 3.7 Electrical model (`electrical.py`, `parts.py`)
`compute(state) -> ElectricalReport`: per-part current and voltage, rail totals, budget figures and a list of
limit checks (`ok` or `flagged`, each with a one-line reason). `release(mode) -> Release`: for the diode
selector.

Constants in `parts.py`, each with a source:

| Constant | Value | Source |
|---|---|---|
| Lock current | 0.8 A at 12 V (15 Ω) | seller listing maximum (9.6 W) |
| Lock inductance | 50 mH | assumed (same as the Falstad files) |
| 12 V adapter | 1.5 A | adapter label |
| Diode drop, rating | 0.9 V, 1 A | 1N4007 typical |
| LED drop | green 2.1 V, red 2.0 V | assumed typical |
| LED resistor | 220 Ω | as built |
| GPIO pin limit | 8 mA | assumed default drive strength |
| Relay coil | 72 mA at 5 V | SRD-05VDC typical |
| Relay input | (3.3 V − 1.2 V) / 1 kΩ ≈ 2.1 mA | assumed optocoupler drop and resistor |
| Reader | 13.5 mA at 3.3 V | NXP MFRC522 datasheet, typical |
| 3.3 V rail limit | 50 mA | eLinux figure, disputed; shown as assumed |
| MCP23017 | 1 mA | datasheet typical |
| USB ports | 4 | Pi 4 |

Values shown:
- **LED:** (3.3 − Vf) / 220 Ω, about 5.5 mA green and 5.9 mA red.
- **12 V load:** energized locks × 0.8 A against the 1.5 A adapter.
- **3.3 V load:** readers + relay inputs + MCP23017.
- **5 V coil load:** energized coils × 72 mA.

Limit checks:
- GPIO pins used and free; flagged if the UART or I2C pins are used for doors.
- 12 V now, and worst case with every lock energized (an emergency).
- Cameras against the USB ports; more than 4 is flagged ("needs a powered USB hub").
- 3.3 V rail against the assumed limit.
- Per-pin current against 8 mA.
- Diode rating against the lock current.

Diode modes (default `correct`):
- **correct:** the current falls through the diode to zero in t0 = (L/R)·ln(1 + I0·R/Vf), about 9 ms. The
  opening contact sees 12 + 0.9 = 12.9 V. `Release` holds the current curve
  i(t) = (I0 + Vf/R)·e^(−tR/L) − Vf/R for the chart.
- **missing:** no path for the current. The voltage rises until the contact arcs (air breaks down near
  300 V). The lock still works; each release flashes an arc mark at the contact.
- **backwards:** the diode shorts the adapter the moment the relay closes. The 12 V supply is marked shorted,
  no lock energizes, and the door stays shut while the Pi believes it is unlocked. Flagged.

### 3.8 Rig (`rig.py`)
`Rig(doors, wiring)` builds the clock, pin plan, devices, store, Pi program and electrical model. It is the
only object the UI uses:

- **Actions:** `advance(seconds)`, `tap(uid, door_id)` (card on the reader for 0.5 s), `click_button()`,
  `set_emergency(active)`, `set_interference(on)`, `set_reinit_fix(on)`, `set_diode(mode)`.
- **App actions:** add, revoke, reassign and rename cards; rename doors.
- **Read:** `state() -> RigState`, an immutable snapshot of pin levels, device states, doors, cards, log,
  emergency, 12 V state, electrical report and I2C activity.

Changing the door count or wiring means building a new `Rig`.

## 4. UI

One main window. A Qt timer calls `rig.advance` every 50 ms, then redraws from `rig.state()`.

**Top bar**
- Door count (1 to 5).
- Wiring (Direct GPIO or I/O expander), enabled when there are more than 2 doors.
- Reader interference and Re-init fix switches.
- Reset.

**Left: the rig drawing (`rig_view.py`, a QGraphicsScene that zooms and scrolls)**
- **Pi 4:** the 40-pin header with each pin lit when high.
- **Breadboard:** the LEDs and 220 Ω resistors.
- **Per door:** one reader labelled with its door name.
- **Relay board:** 2, 4 or 8 channels.
- **Per lock:** the lock with its diode, drawn the way the diode mode says.
- **12 V supply:** with its socket.
- **Button and cameras.**
- **MCP23017:** in expander mode.
- **Wires:** signal wires light when active. SPI wires are drawn as a shared bus. SDA/SCL flash on I2C writes.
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
- **Log tab:** newest first: time, door, card, decision, reason. A denial with a photo shows the drawn frame.

**Right bottom: the electrical panel (`electrical_view.py`)**
- Live values.
- A 12 V budget bar (now and worst case) against 1.5 A.
- The diode selector with the release-current chart (QPainter) and a one-line explanation per mode.
- The limit checks list, `ok` or `flagged` with the reason.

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
- **Pins:** for every door count 1 to 5 in both wiring modes:
  - no GPIO or expander pin is used twice;
  - doors 1 and 2 match the table in §3.2, cross-checked against `reference/netlist.py` data copied into the
    test;
  - outputs are driven to the right levels during unlock and deny, on GPIO and on the expander;
  - the relay input is active low.
- **Store:** starting cards per door count; add, revoke and rename; bad input raises.
- **Electrical:**
  - LED currents.
  - 12 V now and worst case. 1 lock is ok; 2 locks (1.6 A) is flagged.
  - Release time about 9 ms in `correct`.
  - `backwards` shorts the supply and no lock energizes.
  - USB is flagged above 4 cameras.
  - The UART/I2C pin flag appears at 5 doors in direct wiring and not in expander wiring.

**UI tests** (pytest-qt, `QT_QPA_PLATFORM=offscreen`)
- Dragging a card onto a reader adds a log entry and lights the door's LED in the drawing.
- Clicking the button toggles the emergency banner.
- Changing the door count rebuilds the drawing with that many readers and locks.
- A card added in the app appears in the tray.
- Choosing a diode mode updates the chart.

**Checks:** `python -m pytest`, `ruff check .`, `mypy --strict` on `keycardsim`. Dependencies: PySide6;
dev: pytest, pytest-qt, ruff, mypy, pyinstaller.

## 6. Running and the executable

During development, from `PS C:\Users\Deniz\Desktop\KeycardSim>`: `python -m keycardsim`. A `--doors N` flag
sets the starting door count (default 2).

When the simulator is finished, it ships as a Windows desktop app:
- **Build:** `build-exe.cmd` runs PyInstaller (dev dependency) in one-file, windowed mode, so no console
  window opens.
- **Output:** `dist\KeycardSim.exe` with its own icon. It runs on a Windows PC without Python installed.
- **Check:** the build is checked by starting the .exe once and closing it.
- **Git:** `build/` and `dist/` are git-ignored.
