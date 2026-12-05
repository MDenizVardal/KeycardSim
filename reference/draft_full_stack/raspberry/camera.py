"""One USB webcam per door.

A thread keeps the latest frame of each camera, so a snapshot on a denied scan has no warm-up delay.
"""

import threading
import time
from typing import Protocol

import cv2
import numpy as np

FIRST_FRAME_TIMEOUT = 5.0


class Camera(Protocol):
    def start(self) -> None: ...

    def stop(self) -> None: ...

    def snapshot(self, door_id: int) -> bytes:
        """The latest frame as a JPEG."""
        ...


def _jpeg(frame: np.ndarray) -> bytes:
    ok, buffer = cv2.imencode(".jpg", frame)
    if not ok:
        raise RuntimeError("could not encode the frame as JPEG")
    return buffer.tobytes()


class WebcamCamera:
    def __init__(self, devices: dict[int, str]):
        """devices maps door_id to a video device path such as /dev/video0."""
        self._devices = devices
        self._frames: dict[int, np.ndarray] = {}
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []

    def start(self) -> None:
        captures = {}
        for door_id, device in self._devices.items():
            cap = cv2.VideoCapture(device, cv2.CAP_V4L2)
            if not cap.isOpened():
                raise RuntimeError(f"cannot open camera {device} for door {door_id}")
            # MJPG keeps two webcams within the Pi's USB bandwidth.
            cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter.fourcc(*"MJPG"))
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
            captures[door_id] = cap
        for door_id, cap in captures.items():
            thread = threading.Thread(target=self._run, args=(door_id, cap), daemon=True)
            thread.start()
            self._threads.append(thread)
        deadline = time.monotonic() + FIRST_FRAME_TIMEOUT
        while len(self._frames) < len(self._devices):
            if time.monotonic() > deadline:
                raise RuntimeError("a camera produced no frame within 5 s")
            time.sleep(0.05)

    def stop(self) -> None:
        self._stop.set()
        for thread in self._threads:
            thread.join()

    def snapshot(self, door_id: int) -> bytes:
        with self._lock:
            frame = self._frames[door_id]
        return _jpeg(frame)

    def _run(self, door_id: int, cap: cv2.VideoCapture) -> None:
        try:
            while not self._stop.is_set():
                ok, frame = cap.read()
                if not ok:
                    raise RuntimeError(f"camera for door {door_id} stopped delivering frames")
                with self._lock:
                    self._frames[door_id] = frame
        finally:
            cap.release()


class FakeCamera:
    def start(self) -> None:
        pass

    def stop(self) -> None:
        pass

    def snapshot(self, door_id: int) -> bytes:
        frame = np.full((240, 320, 3), 70, np.uint8)
        text = f"FAKE camera, door {door_id}"
        cv2.putText(frame, text, (20, 125), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
        return _jpeg(frame)
