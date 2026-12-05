"""RC522 card readers on the shared SPI bus, one per door.

A real reader polls in its own thread and calls on_scan(door_id, uid) on every read, so a card
that stays on the reader keeps reporting. AccessController ignores the repeats.
"""

import threading
from collections.abc import Callable
from typing import Protocol

POLL_SECONDS = 0.1

OnScan = Callable[[int, str], None]


class CardReader(Protocol):
    door_id: int

    def start(self, on_scan: OnScan) -> None: ...

    def stop(self) -> None: ...


class Rc522Reader:
    def __init__(self, door_id: int, spi_device: int, reset_gpio: int):
        # Imported here because the package only works on the Pi.
        from mfrc522 import MFRC522

        self.door_id = door_id
        # pin_mode 11 is BCM numbering. CE0 and CE1 belong to the SPI driver.
        self._rc522 = MFRC522(bus=0, device=spi_device, pin_mode=11, pin_rst=reset_gpio)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self, on_scan: OnScan) -> None:
        self._thread = threading.Thread(target=self._run, args=(on_scan,), daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join()
        self._rc522.spi.close()  # not Close_MFRC522(): it would clean up the other reader's pins

    def _run(self, on_scan: OnScan) -> None:
        while not self._stop.is_set():
            uid = self._read_uid()
            if uid:
                on_scan(self.door_id, uid)
            self._stop.wait(POLL_SECONDS)

    def _read_uid(self) -> str | None:
        rc522 = self._rc522
        status, _ = rc522.MFRC522_Request(rc522.PICC_REQIDL)
        if status != rc522.MI_OK:
            return None
        status, data = rc522.MFRC522_Anticoll()
        if status != rc522.MI_OK:
            return None
        return bytes(data[:4]).hex().upper()


class FakeReader:
    def __init__(self, door_id: int):
        self.door_id = door_id
        self._on_scan: OnScan | None = None

    def start(self, on_scan: OnScan) -> None:
        self._on_scan = on_scan

    def stop(self) -> None:
        self._on_scan = None

    def scan(self, uid: str) -> None:
        if self._on_scan is None:
            raise RuntimeError(f"fake reader {self.door_id} is not started")
        self._on_scan(self.door_id, uid)
