"""Starts the Pi server: python main.py

Environment:
  SMARTDOOR_API_KEY   required
  HARDWARE            "real" or "fake" (fake runs on any laptop with mock GPIO pins)
  SMARTDOOR_DATA      data folder for the database and snapshots (default ./data)
  SMARTDOOR_CAMERAS   real hardware only: the two webcam devices, door 1 first,
                      for example /dev/video0,/dev/video2
"""

import asyncio
import os
import threading
import traceback
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import access
import database
import uvicorn
from access import AccessController
from camera import Camera, FakeCamera, WebcamCamera
from door_control import DoorControl
from fastapi import FastAPI
from gpiozero.pins.mock import MockFactory
from rfid_reader import CardReader, FakeReader, Rc522Reader
from server import EventHub, Services, create_app

DAY_SECONDS = 86400


def build(hardware: str, data_dir: Path, api_key: str, cameras: str = "") -> FastAPI:
    if hardware not in ("real", "fake"):
        raise ValueError(f'HARDWARE must be "real" or "fake", got {hardware!r}')
    if not api_key:
        raise ValueError("SMARTDOOR_API_KEY is empty")
    if hardware == "real" and cameras.count(",") != 1:
        raise ValueError("SMARTDOOR_CAMERAS must name two devices, like /dev/video0,/dev/video2")

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        loop = asyncio.get_running_loop()
        snapshot_dir = data_dir / "snapshots"
        snapshot_dir.mkdir(parents=True, exist_ok=True)
        engine = database.open_database(data_dir / "smartdoor.db")
        hub = EventHub()

        def door_changed(door_id: int, unlocked: bool) -> None:
            hub.publish({"type": "door_state", "door_id": door_id, "unlocked": unlocked})

        camera: Camera
        readers: list[CardReader]
        fake_readers: dict[int, FakeReader] = {}
        if hardware == "fake":
            doors = DoorControl(door_changed, MockFactory())
            camera = FakeCamera()
            fake_readers = {1: FakeReader(1), 2: FakeReader(2)}
            readers = list(fake_readers.values())
        else:
            device_1, device_2 = cameras.split(",")
            doors = DoorControl(door_changed)
            camera = WebcamCamera({1: device_1, 2: device_2})
            readers = [
                Rc522Reader(1, spi_device=0, reset_gpio=25),
                Rc522Reader(2, spi_device=1, reset_gpio=24),
            ]

        controller = AccessController(engine, doors, camera, hub.publish, snapshot_dir)
        doors.on_emergency_button(lambda: controller.set_emergency(True, actor="button"))
        with database.session(engine) as s:
            database.add_system_event(s, "startup", "server")
            database.delete_old_snapshots(s, access.SNAPSHOT_KEEP_DAYS)

        async def clean_snapshots_daily() -> None:
            while True:
                await asyncio.sleep(DAY_SECONDS)
                with database.session(engine) as s:
                    database.delete_old_snapshots(s, access.SNAPSHOT_KEEP_DAYS)

        camera.start()

        def hand_over_scan(door_id: int, uid: str) -> None:  # called from a reader thread
            loop.call_soon_threadsafe(controller.on_scan, door_id, uid)

        for reader in readers:
            reader.start(hand_over_scan)
        cleaner = loop.create_task(clean_snapshots_daily())
        app.state.services = Services(hardware, engine, controller, doors, hub, fake_readers)
        yield
        cleaner.cancel()
        for reader in readers:
            reader.stop()
        camera.stop()
        doors.close()

    return create_app(api_key, hardware, lifespan)


def exit_when_a_thread_dies(args: threading.ExceptHookArgs) -> None:
    """A dead reader or camera thread would leave the door deaf. Exit so systemd restarts us."""
    traceback.print_exception(args.exc_type, args.exc_value, args.exc_traceback)
    os._exit(1)


if __name__ == "__main__":
    threading.excepthook = exit_when_a_thread_dies
    app = build(
        hardware=os.environ["HARDWARE"],
        data_dir=Path(os.environ.get("SMARTDOOR_DATA", "data")),
        api_key=os.environ["SMARTDOOR_API_KEY"],
        cameras=os.environ.get("SMARTDOOR_CAMERAS", ""),
    )
    uvicorn.run(app, host="0.0.0.0", port=8000, workers=1)
