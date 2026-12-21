"""The PiSugar 3's battery, for the bubble's gauge.

pisugar-server answers on TCP 8423 ("get battery" -> "battery: 90.6"). It's
asked every 30 s on a thread of its own, so a slow answer never holds up a
frame; `reading` is the last answer, or None before the first or when the
PiSugar can't be reached.
"""

import logging
import socket
import threading
from collections.abc import Callable
from dataclasses import dataclass

log = logging.getLogger(__name__)

ADDRESS = ("127.0.0.1", 8423)
EVERY = 30.0


@dataclass(frozen=True)
class Reading:
    percent: int
    charging: bool


def ask(question: str, address: tuple[str, int] = ADDRESS, timeout: float = 2.0) -> str:
    """One question to pisugar-server; its answer after the colon."""
    with socket.create_connection(address, timeout=timeout) as connection:
        connection.sendall(f"{question}\n".encode())
        answer = connection.recv(256).decode(errors="replace").strip()
    _, _, value = answer.partition(":")
    return value.strip()


def read(asker: Callable[[str], str] = ask) -> Reading | None:
    """The battery now, or None if the PiSugar isn't answering."""
    try:
        percent = float(asker("get battery"))
        charging = asker("get battery_charging") == "true"
    except (OSError, ValueError):  # pisugar-server down, or "I2C not connected"
        return None
    return Reading(round(max(0.0, min(100.0, percent))), charging)


class Battery:
    def __init__(self, reader: Callable[[], Reading | None] = read, every: float = EVERY) -> None:
        self._reader = reader
        self._every = every
        self._stopping = threading.Event()
        self._thread: threading.Thread | None = None
        self.reading: Reading | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._poll, name="battery", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stopping.set()
        if self._thread:
            self._thread.join(timeout=3)

    def _poll(self) -> None:
        while not self._stopping.is_set():
            reading = self._reader()
            if (reading is None) != (self.reading is None):
                if reading is not None:
                    log.info("battery: %d%%", reading.percent)
                else:
                    log.warning("battery: the PiSugar isn't answering")
            self.reading = reading
            self._stopping.wait(self._every)
