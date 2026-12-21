"""The speech bubble on torgo's USB, if it's there (bubble/README.md).

The bubble is a nice-to-have, never a need (the user, 2026-12-18): torgo
works the same without it, with the face, the voice and the Whisplay's
button. This finds the bubble's serial port and opens it, looks again every
few seconds when it's missing or unplugged, and never blocks or raises to
the daemon: a message for a bubble that isn't there is dropped.

While the bubble is connected (heard from in the last LINK_LOST seconds), a
finger held on its screen is the talk button: `touches` gets True when one
goes down and False when it lifts.

While Jenkins flashes it (brick-cicd-config's jenkins-gate flash-bubble),
the gate keeps FLASHING in place, and this lets go of the port: two readers
on one serial port would split esptool's bytes between them.
"""

import glob
import json
import logging
import os
import queue
import select
import termios
import threading
import time
import tty
import unicodedata
from collections.abc import Callable
from pathlib import Path
from typing import Any

from torgo.battery import Reading

log = logging.getLogger("torgo")

# The ESP32-C6's own USB serial port: one, whatever its serial number.
PORTS = "/dev/serial/by-id/usb-Espressif_USB_JTAG_serial_debug_unit_*-if00"
LINK_LOST = 6.0  # seconds without a word from the bubble: it's gone
BEAT_EVERY = 2.0
RETRY_EVERY = 2.0
LONGEST_LINE = 4096
FLASHING = Path.home() / ".cache/torgo/bubble-flashing"
FLASHING_STALE = 600.0  # a marker older than this was left by a flash that died

# What Claude writes that ASCII has a plain stand-in for; the rest of
# anything outside ASCII loses its accents (NFKD) or goes.
STAND_INS = str.maketrans({
    "‘": "'", "’": "'", "“": '"', "”": '"',
    "–": "-", "—": "-", "…": "...", " ": " ",
})


def ascii_text(text: str) -> str:
    """`text` with only the characters the bubble has glyphs for."""
    folded = unicodedata.normalize("NFKD", text.translate(STAND_INS))
    return folded.encode("ascii", "ignore").decode("ascii")


def being_flashed(marker: Path = FLASHING) -> bool:
    try:
        return time.time() - marker.stat().st_mtime < FLASHING_STALE
    except OSError:
        return False


def open_port(pattern: str = PORTS) -> int | None:
    """The bubble's serial port, opened raw; None if it isn't plugged in."""
    ports = sorted(glob.glob(pattern))
    if not ports:
        return None
    descriptor = os.open(ports[0], os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
    try:
        tty.setraw(descriptor)  # no echo or line editing: the bytes as they are
    except termios.error as error:
        os.close(descriptor)
        raise OSError(f"{ports[0]}: {error}") from error
    return descriptor


class Bubble:
    def __init__(
        self,
        opener: Callable[[], int | None] = open_port,
        clock: Callable[[], float] = time.monotonic,
        retry_every: float = RETRY_EVERY,
        rotation: int = 1,
        flashing: Callable[[], bool] = being_flashed,
    ) -> None:
        self._flashing = flashing
        self.touches: queue.SimpleQueue[bool] = queue.SimpleQueue()
        # While a menu is up: the band each touch landed in (power.py).
        self.choices: queue.SimpleQueue[int] = queue.SimpleQueue()
        self._rotation = rotation
        self._opener = opener
        self._clock = clock
        self._retry_every = retry_every
        # Held while the port is written, opened or closed, from either thread.
        self._lock = threading.Lock()
        self._descriptor: int | None = None
        self._heard_at: float | None = None
        self._fresh = False  # a new link: send the status again
        self._shown: dict[str, Any] = {}
        self._beats = 0
        self._last_beat: float | None = None
        self._stopping = threading.Event()
        self._reader: threading.Thread | None = None
        self._said_missing = False

    def start(self) -> None:
        self._reader = threading.Thread(target=self._read, name="bubble", daemon=True)
        self._reader.start()

    def stop(self) -> None:
        self._stopping.set()
        if self._reader:
            self._reader.join(timeout=2)
        self._lost(quietly=True)

    def connected(self, now: float) -> bool:
        with self._lock:
            return (
                self._descriptor is not None
                and self._heard_at is not None
                and now - self._heard_at < LINK_LOST
            )

    def say(self, text: str, seconds: float) -> None:
        """Type a sentence out over the time it takes to say."""
        self._send({"bubble": ascii_text(text), "ms": round(seconds * 1000)})

    def clear(self) -> None:
        self._send({"clear": True})

    def menu(self, items: list[str]) -> None:
        """A menu in place of the text, a band an item; [] puts the text back."""
        self._send({"menu": [ascii_text(item) for item in items]})

    def show(self, state: str, backlight: int, now: float, battery: Reading | None = None) -> None:
        """The face's state, the backlight, which way up the screen is and the
        battery, when they change or the bubble is new; and torgo's heartbeat."""
        status: dict[str, Any] = {"state": state, "backlight": backlight, "rotation": self._rotation}
        if battery is not None:
            status |= {"battery": battery.percent, "charging": battery.charging}
        with self._lock:
            fresh, self._fresh = self._fresh, False
        if fresh or status != self._shown:
            self._shown = status
            self._send(status)
        if self._last_beat is None or now - self._last_beat >= BEAT_EVERY:
            self._last_beat = now
            self._beats += 1
            self._send({"beat": self._beats})

    def _send(self, message: dict[str, Any]) -> None:
        line = (json.dumps(message, separators=(",", ":")) + "\n").encode()
        with self._lock:
            if self._descriptor is None:
                return
            try:
                os.write(self._descriptor, line)
            except OSError:
                # Not keeping up, or unplugged: this one's dropped. Only the
                # reader closes the port, so it never waits on a closed one.
                pass

    def _read(self) -> None:
        pending = b""
        while not self._stopping.is_set():
            if self._flashing():
                self._lost(why="being flashed; letting go of its port")
                self._stopping.wait(self._retry_every)
                continue
            with self._lock:
                descriptor = self._descriptor
            if descriptor is None:
                descriptor = self._connect()
                pending = b""
                if descriptor is None:
                    self._stopping.wait(self._retry_every)
                    continue
            try:
                ready, _, _ = select.select([descriptor], [], [], 0.5)
                if not ready:
                    continue
                chunk = os.read(descriptor, 1024)
            except BlockingIOError:
                continue
            except (OSError, ValueError):  # unplugged, or closed under us
                self._lost()
                continue
            if not chunk:
                self._lost()
                continue
            *lines, pending = (pending + chunk).split(b"\n")
            if len(pending) > LONGEST_LINE:
                pending = b""
            for line in lines:
                self._hear(line)

    def _connect(self) -> int | None:
        try:
            descriptor = self._opener()
        except OSError as error:
            descriptor = None
            if not self._said_missing:
                log.warning("bubble: can't open it: %s", error)
        if descriptor is None:
            self._said_missing = True
            return None
        with self._lock:
            self._descriptor = descriptor
            self._heard_at = None
            self._fresh = True
        self._said_missing = False
        log.info("bubble: plugged in")
        self._send({"hello": True})
        return descriptor

    def _hear(self, line: bytes) -> None:
        try:
            message = json.loads(line)
        except ValueError:
            return  # the board's boot chatter, or half a line
        if not isinstance(message, dict):
            return
        with self._lock:
            self._heard_at = self._clock()
        if isinstance(hello := message.get("hello"), dict):
            log.info("bubble: firmware %s, %s", hello.get("firmware"), ", ".join(map(str, hello.get("has", []))))
        match message.get("touch"):
            case "down":
                self.touches.put(True)
                if isinstance(item := message.get("item"), int):
                    self.choices.put(item)
            case "up":
                self.touches.put(False)

    def _lost(self, quietly: bool = False, why: str = "gone; carrying on without it") -> None:
        with self._lock:
            was_open = self._descriptor is not None
            self._close_locked()
        if was_open and not quietly:
            log.info("bubble: %s", why)

    def _close_locked(self) -> None:
        if self._descriptor is not None:
            try:
                os.close(self._descriptor)
            except OSError:
                pass
        self._descriptor = None
        self._heard_at = None
