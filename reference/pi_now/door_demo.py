"""Key card door demo: readers, relays, LEDs, button and cameras in one loop.
Run: ~/venv/bin/python ~/door_demo.py    Stop: Ctrl+C
"""
import csv
import subprocess
import time
from datetime import datetime
from pathlib import Path

import RPi.GPIO as GPIO
from mfrc522 import MFRC522

# Registered cards: UID -> (label, role, door). Role "admin" opens every door (door = None).
CARDS = {
    "3E640E07": ("Room 101", "guest", 1),
    "5A641007": ("Room 102", "guest", 2),
}
REVOKED = set()  # UIDs that are blocked, for example {"3E640E07"}

UNLOCK_SECONDS = 3
RED_SECONDS = 2
EMERGENCY_SECONDS = 15
SAME_CARD_SECONDS = 2
REINIT_DELAY = 0.3  # the lock switching scrambles the readers; set them up again after it

RELAY = {1: 17, 2: 27}  # active-low: LOW switches the relay on
GREEN = {1: 5, 2: 12}
RED = {1: 6, 2: 16}
BUTTON = 22
CAMERA = {1: "/dev/video0", 2: "/dev/video2"}

PHOTOS = Path.home() / "snapshots"
LOG = Path.home() / "access_log.csv"


def decide(uid, door, emergency):
    """First match wins."""
    if emergency:
        return True, "emergency"
    if uid not in CARDS:
        return False, "unknown_card"
    if uid in REVOKED:
        return False, "revoked"
    _, role, card_door = CARDS[uid]
    if role == "admin":
        return True, "admin"
    if card_door == door:
        return True, "granted"
    return False, "wrong_door"


def read_uid(reader):
    status, _ = reader.MFRC522_Request(reader.PICC_REQIDL)
    if status != reader.MI_OK:
        return None
    status, data = reader.MFRC522_Anticoll()
    if status != reader.MI_OK:
        return None
    return bytes(data[:4]).hex().upper()


def snapshot(door, uid):
    path = PHOTOS / f"{datetime.now():%Y%m%d_%H%M%S}_door{door}_{uid}.jpg"
    subprocess.Popen(["fswebcam", "-q", "-d", CAMERA[door], "-S", "5",
                      "--no-banner", "-r", "640x480", str(path)])
    return path.name


def log(door, uid, unlock, reason, photo=""):
    new_file = not LOG.exists()
    stamp = f"{datetime.now():%Y-%m-%d %H:%M:%S}"
    decision = "unlock" if unlock else "deny"
    with LOG.open("a", newline="") as f:
        writer = csv.writer(f)
        if new_file:
            writer.writerow(["time", "door", "card", "decision", "reason", "photo"])
        writer.writerow([stamp, door, uid, decision, reason, photo])
    print(f"{stamp}  door {door}  {uid}  {decision.upper()}  {reason}  {photo}")


def main():
    GPIO.setwarnings(False)
    GPIO.setmode(GPIO.BCM)
    for door in (1, 2):
        GPIO.setup(RELAY[door], GPIO.OUT, initial=GPIO.HIGH)  # relay off
        GPIO.setup(GREEN[door], GPIO.OUT, initial=GPIO.LOW)
        GPIO.setup(RED[door], GPIO.OUT, initial=GPIO.LOW)
    GPIO.setup(BUTTON, GPIO.IN, pull_up_down=GPIO.PUD_UP)
    readers = {1: MFRC522(bus=0, device=0, pin_mode=GPIO.BCM, pin_rst=25),
               2: MFRC522(bus=0, device=1, pin_mode=GPIO.BCM, pin_rst=24)}
    PHOTOS.mkdir(exist_ok=True)

    unlock_until = {1: 0.0, 2: 0.0}
    red_until = {1: 0.0, 2: 0.0}
    was_open = {1: False, 2: False}
    reinit_at = None
    last_seen = {}
    emergency = False
    button_was_down = False
    last_toggle = 0.0
    print("Ready. Scan a card. Button = emergency on/off. Ctrl+C = stop.")
    try:
        while True:
            now = time.monotonic()

            if reinit_at is not None and now >= reinit_at:
                for reader in readers.values():
                    reader.MFRC522_Init()
                reinit_at = None

            for door, reader in readers.items():
                uid = read_uid(reader)
                if uid is None:
                    continue
                last = last_seen.get((door, uid))
                last_seen[(door, uid)] = now  # a card held on the reader keeps this fresh
                if last is not None and now - last < SAME_CARD_SECONDS:
                    continue
                unlock, reason = decide(uid, door, emergency)
                photo = ""
                if unlock:
                    unlock_until[door] = max(unlock_until[door], now + UNLOCK_SECONDS)
                else:
                    red_until[door] = now + RED_SECONDS
                    if reason in ("unknown_card", "wrong_door"):
                        photo = snapshot(door, uid)
                log(door, uid, unlock, reason, photo)

            button_down = GPIO.input(BUTTON) == GPIO.LOW
            if button_down and not button_was_down and now - last_toggle > 1:
                last_toggle = now
                emergency = not emergency
                for door in (1, 2):
                    unlock_until[door] = now + EMERGENCY_SECONDS if emergency else 0.0
                print("EMERGENCY ON: both doors open, any card unlocks. Press again to reset."
                      if emergency else "Emergency reset.")
            button_was_down = button_down

            for door in (1, 2):
                is_open = now < unlock_until[door]
                if is_open != was_open[door]:
                    reinit_at = now + REINIT_DELAY  # a lock just switched
                    was_open[door] = is_open
                GPIO.output(RELAY[door], GPIO.LOW if is_open else GPIO.HIGH)
                GPIO.output(GREEN[door], is_open)
                GPIO.output(RED[door], now < red_until[door])
            time.sleep(0.05)
    except KeyboardInterrupt:
        print("Stopping.")
    finally:
        for door in (1, 2):
            GPIO.output(RELAY[door], GPIO.HIGH)
            GPIO.output(GREEN[door], GPIO.LOW)
            GPIO.output(RED[door], GPIO.LOW)
        GPIO.cleanup()


if __name__ == "__main__":
    main()
