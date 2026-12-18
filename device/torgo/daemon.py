"""torgo's face daemon: the face on the Whisplay from boot, with the button.

    python3 -m torgo.daemon      (from device/; systemd/torgo-face.service)

Ten frames a second while awake, two while asleep. The button drives the
mood (`mood.py`); SIGTERM or Ctrl-C turns the LED and backlight off and
exits.
"""

import logging
import queue
import signal
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import yaml
from PIL import Image

from torgo import face
from torgo.face import State
from torgo.mood import Mood

log = logging.getLogger("torgo")

AWAKE_FPS = 10
ASLEEP_FPS = 2


class Display(Protocol):
    button_events: "queue.SimpleQueue[bool]"

    def show(self, image: Image.Image) -> None: ...
    def led(self, color: tuple[int, int, int] | None) -> None: ...
    def backlight(self, level: int) -> None: ...
    def close(self) -> None: ...


@dataclass(frozen=True)
class DaemonSettings:
    whisplay_runtime: Path = Path("~/Whisplay/runtime")
    sleep_after_minutes: float = 10.0
    backlight: int = 80
    asleep_backlight: int = 10


def load_settings(path: Path = face.SETTINGS_PATH) -> DaemonSettings:
    section = (yaml.safe_load(path.read_text()) or {}).get("daemon") or {}
    if not isinstance(section, dict):
        raise ValueError(f"{path}: 'daemon' must be a mapping")
    defaults = DaemonSettings()
    return DaemonSettings(
        whisplay_runtime=Path(section.get("whisplay_runtime", defaults.whisplay_runtime)).expanduser(),
        sleep_after_minutes=float(section.get("sleep_after_minutes", defaults.sleep_after_minutes)),
        backlight=int(section.get("backlight", defaults.backlight)),
        asleep_backlight=int(section.get("asleep_backlight", defaults.asleep_backlight)),
    )


def run(
    display: Display,
    mood: Mood,
    screen: face.Screen,
    *,
    stopping: Callable[[], bool],
    clock: Callable[[], float] = time.monotonic,
    pause: Callable[[float], None] = time.sleep,
) -> None:
    """Draw frames until `stopping()` says so."""
    mood.start(clock())
    tick = 0
    shown = None
    while not stopping():
        started = clock()
        while True:
            try:
                pressed = display.button_events.get_nowait()
            except queue.Empty:
                break
            (mood.button_down if pressed else mood.button_up)(started)
        mood.update(started)
        if mood.state is not shown:
            log.info("face: %s", mood.state.value)
            shown = mood.state
        frame = face.expression(mood.state, tick, blinking=mood.blinking(started))
        display.show(screen.draw(frame))
        display.led(mood.led())
        display.backlight(mood.backlight())
        tick += 1
        frame_time = 1 / (ASLEEP_FPS if mood.state is State.SLEEPING else AWAKE_FPS)
        pause(max(0.0, frame_time - (clock() - started)))


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    settings = load_settings()
    stop = False

    def request_stop(*_) -> None:
        nonlocal stop
        stop = True

    signal.signal(signal.SIGTERM, request_stop)
    signal.signal(signal.SIGINT, request_stop)

    from torgo.display import Whisplay

    display = Whisplay(settings.whisplay_runtime)
    mood = Mood(
        sleep_after=settings.sleep_after_minutes * 60,
        awake_backlight=settings.backlight,
        asleep_backlight=settings.asleep_backlight,
    )
    log.info("torgo's face is up")
    try:
        run(display, mood, face.Screen(face.load_settings()), stopping=lambda: stop)
    finally:
        display.close()
        log.info("torgo's face is down")


if __name__ == "__main__":
    main()
