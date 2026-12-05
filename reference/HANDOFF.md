# Handoff: Smart Hotel Key Card Security System — simulation

Written 2026-12-05 from the claude.ai session where the hardware was built and tested.
Read this whole file first. Then confirm the plan in "The task" with Deniz before writing code.

---

## 1. The task

The thesis supervisor reviewed the working prototype and asked for improvements. One of them:
**a simulation that includes the Raspberry Pi, all the circuits, and the app itself.**

The supervisor's exact expectation is not written down. Before building, ask Deniz:
1. Did the supervisor name a tool (for example Proteus, Tinkercad, Wokwi, Fritzing), or is a self-made software simulation fine?
2. Is the goal to show the system working without the hardware (a "digital twin" demo), to show the electrical behaviour (voltages, currents, the flyback diode), or both?
3. Should it run on Deniz's Windows laptop only?

### Recommended approach (if a self-made simulation is acceptable)

One simulator, built on the code that already exists, so the simulation runs the *real* logic:

- **Simulated Pi.** The drafted Pi server (`draft_full_stack/raspberry/`) already has a fake hardware mode
  (`HARDWARE=fake`): gpiozero `MockFactory` pins, `FakeReader`, `FakeCamera`. The server, access rules,
  database and API run unchanged; only the hardware boundary is simulated.
- **Rig window (new).** A PySide6 window that draws the Pi header, breadboard, both RC522 readers, the relay
  board, both locks with their diodes, the 12 V supply, the four LEDs, the button and the two cameras, wired as
  in the pin plan below. It shows live state (LEDs lit, relay contacts closed, lock energized, current path
  highlighted) and lets the user act (drag or click a card onto a reader, press the emergency button).
  It talks to the simulated Pi through dev-only endpoints (the server already has `POST /dev/scan`;
  it will need a way to read pin states and to press the button — for example `GET /dev/pins` plus a
  `pins` WebSocket message, and `POST /dev/button`).
- **The real desktop app** (`draft_full_stack/desktop/`) connects to the simulated Pi exactly as it would to
  the real one. That shows "the app itself" in the simulation with no special code.
- **Electrical behaviour** is not visible at pin level. Two references exist: the Falstad circuit files
  (`reference/falstad/`, lock with diode, without diode, and diode backwards) and an earlier browser simulator
  with an electrical check (`reference/browser_simulator/index.html`). Decide with Deniz whether to show
  currents and voltages inside the rig window (Ohm's-law values from the part specs below) or keep them separate.
- Optional, good for the thesis: a toggle that simulates the reader/lock interference found on the real rig
  (section 5) and shows the re-init fix recovering from it.

**Do not** try to emulate the whole Pi 4 (for example QEMU running Raspberry Pi OS): it cannot model the
RC522 readers on SPI, the relays or the GPIO pins in a useful way. Simulate at the pin and device level.

---

## 2. Who and how to work

- Deniz Vardal, BA IT student, Collegium Da Vinci, Poznań. Four-person thesis team; Deniz's role is
  deployment, software and hardware. Delivery mid-January 2027. The thesis includes photos and maybe a video.
- His standing preferences:
  - Simple beats complex. No fallbacks, one way to do things, clarity over backward compatibility, fail fast,
    no backups. One job per function.
  - Surgical, minimal changes. Fix root causes, not symptoms.
  - **Detective method:** form a theory, collect evidence, fix only after the evidence proves it.
    Add minimal, targeted logging. Never apply a nice theory that is not backed by evidence.
  - Work with him to find the most efficient solution. Explanations only when he asks to learn something.
  - **No Claude co-author lines** (no `Co-Authored-By: Claude`, no "Generated with Claude Code") in any
    commit or PR made for him. This overrides any default attribution.
- He sometimes runs Pi commands in Windows PowerShell by mistake. Always say where a command runs:
  laptop PowerShell (`PS C:\...>`) or the Pi (`<user>@<pi>:~ $`).

---

## 3. The system

- One Raspberry Pi 4 is the server. The desktop app (PySide6, native, not a web app) runs on the laptop and talks
  to the Pi over REST `/api/v1` (JSON, `X-API-Key` header) and a WebSocket `/ws`.
- **Access rules, `decide()`, first match wins:**
  1. Emergency active → unlock.
  2. Unknown card → deny, take a photo.
  3. Revoked card → deny.
  4. Admin card → unlock any door.
  5. Card assigned to this door → unlock.
  6. Otherwise → `wrong_door`, deny, take a photo.
- **Timing:** unlock pulse 3 s. Same card on the same reader within 2 s is ignored (a card held on the reader
  counts once). Red LED 2 s on deny. Emergency energizes both locks for at most 15 s (lock limit) and stays
  active until reset.

### Pin plan (physical header pin → net). Verified on the real hardware.

| Pin | GPIO | Goes to |
|---|---|---|
| 1 | 3V3 | breadboard left red rail: readers 3.3V, relay board VCC (4-pin header) |
| 2 | 5V | relay board JD-VCC (3-pin header; blue jumper cap removed) |
| 6 | GND | breadboard left blue rail: readers GND, relay GND, button, LED ground (via right blue rail) |
| 11 | GPIO17 | relay IN1 (active low) |
| 13 | GPIO27 | relay IN2 (active low) |
| 15 | GPIO22 | emergency button terminal A (other terminal to GND), internal pull-up |
| 18 | GPIO24 | reader 2 RST |
| 19 | GPIO10 MOSI | breadboard row 4 (both readers) |
| 21 | GPIO9 MISO | breadboard row 6 (both readers) |
| 22 | GPIO25 | reader 1 RST |
| 23 | GPIO11 SCK | breadboard row 2 (both readers) |
| 24 | GPIO8 CE0 | reader 1 SDA |
| 26 | GPIO7 CE1 | reader 2 SDA |
| 29 | GPIO5 | door 1 green LED, row 14 |
| 31 | GPIO6 | door 1 red LED, row 17 |
| 32 | GPIO12 | door 2 green LED, row 20 |
| 36 | GPIO16 | door 2 red LED, row 23 |

- Each LED: Pi pin → column a → 220 Ω resistor e→f across the gap → LED long leg in column j → short leg into
  the right blue rail, which is jumpered to the left blue rail.
- Fan (pins 4 and 20) is not fitted.
- `reference/netlist.py` is the machine-readable version of this wiring.

### 12 V side (separate from the Pi; 12 V − is NOT tied to Pi GND)

- 12 V adapter → female DC socket with screw terminals.
- Socket + → relay 1 COM (relay 2 COM is to be linked to relay 1 COM).
- Relay NO → lock red wire, together with the 1N4007 diode's **stripe** leg.
- Lock blue wire, together with the diode's **plain** leg → socket −.
- On the product photo of the relay board, relay 1 is the lower relay (screws 4–6 from the top: NO, COM, NC).

### Part facts

| Part | Facts |
|---|---|
| Raspberry Pi | Pi 4 Model B Rev 1.5, 2 GB |
| Card readers | RC522 clones; version register reads `0x82` (not the usual 0x91/0x92); both read cards fine |
| Cards | `3E640E07` = Room 101, guest, door 1. `5A641007` = Room 102, guest, door 2 |
| Locks | 12 V (inferred from 9.6 W / 0.8 A), 0.6 A rated, 0.8 A max, power-to-open, max 15 s on. Red = +, blue = −, 2-pin JST plug |
| 12 V adapter | 12.0 V, **1.5 A** (18 W). One lock is fine; both together may draw up to 1.6 A |
| Diodes | 1N4007 |
| Relay board | 2-channel, SRD-05VDC-SL-C relays (10 A contacts), active-low inputs |
| Button | 16 mm metal momentary, screw terminals |
| Cameras | two USB webcams at `/dev/video0` and `/dev/video2`, 640×480 works, both can capture at once |

---

## 4. Current state

### Hardware (tested on the real rig)

| Part | Status |
|---|---|
| Both readers | Working |
| Relay board (both channels) | Working, no clicks at boot (boot pin states set in config.txt) |
| 4 LEDs | Working |
| Emergency button | Working |
| Both webcams | Working |
| Lock 1 | Working on relay 1 |
| Lock 2 | **Not wired yet** |
| Current of both locks together | **Not measured yet**; decides whether the 1.5 A adapter is enough |
| Admin and revoked cards | Rules exist; **not tested on hardware yet** |

Test evidence (2026-11-27, 00:08–00:10): one continuous run of `door_demo.py`, 24 scans across both readers and
both cards with the lock switching each time, plus 3 emergency on/reset cycles — all correct, no reader dropout.
Photos are in `~/snapshots/` and the log in `~/access_log.csv` on the Pi.

### Software

- **What runs on the Pi now:** `pi_now/door_demo.py` — a standalone single-file program (RPi.GPIO + mfrc522,
  cards hard-coded in the file, CSV log, photos via `fswebcam`). It is a demo, not the planned architecture.
- **The planned full stack:** `draft_full_stack/` — written in the claude.ai session, **not yet installed on the
  Pi or Deniz's laptop**.
  - `raspberry/`: FastAPI server, SQLite (SQLModel), access controller, real and fake hardware classes.
  - `desktop/`: PySide6 app with four pages (dashboard, cards, access log, security) and a connection indicator
    and emergency banner.
  - `tests/`: 30 tests (unit, the whole server on fake hardware, and the desktop app driven against a live fake
    server). **All 30 pass**, ruff and mypy clean (checked 2026-12-05, Python 3.13, versions in requirements.txt).
  - Run tests: `QT_QPA_PLATFORM=offscreen python -m pytest -q` from `draft_full_stack/`.
  - Run the server on a laptop: `HARDWARE=fake SMARTDOOR_API_KEY=dev python raspberry/main.py`, then
    `SMARTDOOR_URL=http://127.0.0.1:8000 SMARTDOOR_API_KEY=dev python desktop/main.py`.

### Differences between the Pi demo and the drafted stack (port these before the stack goes on the Pi)

1. **Reader re-init after lock switching** exists only in `door_demo.py` (`REINIT_DELAY`, `MFRC522_Init()` 0.3 s
   after any relay changes state). The drafted `rfid_reader.py`/`access.py` lack it. See section 5.
2. **Emergency button behaviour:** the demo toggles on/off with the button. The plan (and the drafted server)
   turns emergency *on* with the button and *off* only from the app. Agree which one with Deniz.
3. **Camera:** the demo calls `fswebcam` per photo; the drafted server keeps both cameras open with OpenCV.
4. **Cards:** hard-coded in the demo; in the SQLite database (managed from the app) in the drafted stack.

---

## 5. Lessons from the real hardware (keep these)

- **Lock switching disturbs the RC522 readers.** After the lock moved, the readers stopped reading until the
  program restarted. Evidence: with the 12 V adapter unplugged (relay clicks, lock does not move), five scans in a
  row all read; with the lock moving, reading stopped after the first unlock. Fix: re-initialise both readers
  0.3 s after any lock switches on or off. Verified by the 24-scan run. Also keep 12 V wires away from the readers.
- **Only one program may use the GPIO/SPI at a time.** A second copy of the demo left running gave `GPIO busy`
  and likely caused an earlier reader-2 dropout. Stop with Ctrl+C; check with `pgrep -af python`.
- **gpiozero button thread:** a script that exits while a `Button` is open can crash at interpreter shutdown.
  Close devices before exit.
- **RPi.GPIO on this Pi is the lgpio-based shim** (Debian trixie). Install `mfrc522` with `--no-deps`
  into a venv created with `--system-site-packages` (`~/venv`); otherwise pip replaces the system GPIO library.
- **Boot pin states** are set in `/boot/firmware/config.txt`:
  `gpio=5,6,12,16=op,dl` (LEDs off) and `gpio=17,27=op,dh` (relays off). Without it, GPIO6's default pull-up
  makes the door 1 red LED glow at boot.
- The earlier SD card write failures on Windows were stale partitions; `diskpart` → `clean` fixed them.

---

## 6. Access to the Pi

- Hostname and user name: kept private. Raspberry Pi OS Lite 64-bit (Debian trixie).
- Network address: kept private; log in with `ssh <user>@<pi-address>`.
- Fallback: Ethernet cable to the laptop with Windows Internet Connection Sharing; the Pi then appears as
  `192.168.137.x` in `arp -a`.
- Installed: `python3-spidev`, `python3-gpiozero`, `fswebcam`, SPI enabled. `~/venv` has `mfrc522`.
- On the Pi: `~/door_demo.py`, test scripts in `~/tests/` (copies in `pi_now/`).
- Passwords are not in this file; ask Deniz.

---

## 7. Files in this folder

| Path | What |
|---|---|
| `HANDOFF.md` | This file |
| `pi_now/door_demo.py` | The program running on the Pi now (exact copy) |
| `pi_now/tests/` | Hardware test scripts on the Pi: `rc522_check.py`, `led_button_test.py`, `relay_test.py`, `lock_test.py`, `read_card.py`, `read_card2.py` |
| `draft_full_stack/` | Planned server + desktop app + 30 passing tests, `requirements.txt`, `pyproject.toml` |
| `reference/netlist.py` | Wiring as data; also checks the pins against `hw_guide.txt` |
| `reference/hw_guide.txt` | The hardware build guide as plain text |
| `reference/browser_simulator/index.html` | Earlier browser rig simulator with an electrical check (single file, open in a browser) |
| `reference/falstad/` | Falstad circuit files and screenshots: lock with diode, without, and diode backwards |

Online documents (open in claude.ai, Deniz's account):
- Master plan: https://claude.ai/artifact/VZM6qCT8Y9YyBRKQVykuwr
- Hardware build guide: https://claude.ai/artifact/LfV87nqZhykZUQf7Nkhnfk
- Earlier rig simulator: https://claude.ai/artifact/KnegPpdSoDjBGrHvSoTPkk
- Wiring schematic: https://claude.ai/artifact/8ntahi3A8Q4QM1oBdJrKEK
- Textbook-style circuit schematic: https://claude.ai/artifact/P6w1DnrfvEt1kTsKiNZsAE
- Assembly steps (TR/EN): https://claude.ai/artifact/NVHSNdrRcJMcVCQQuZGEtT

Note: the planning documents were written before the build; where they disagree with section 3–5 of this file
(for example LED rows, relay 1 position, the reader fix), this file reflects what was actually built and tested.
