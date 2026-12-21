"""torgo's daemon: the face on the Whisplay from boot, and the button that
asks the gateway a question.

    python3 -m torgo.daemon      (from device/; systemd/torgo-face.service)

Ten frames a second while awake, two while asleep. Hold the button and speak;
let go and the recording goes to the gateway, and the answer plays a sentence
at a time (`conversation.py`). The button and the answer drive the mood
(`mood.py`); SIGTERM or Ctrl-C turns the LED and backlight off and exits.

The speech bubble (`bubble.py`) is optional. While it's connected, a finger
on its screen is the button instead (the Whisplay's is ignored), and each
sentence is typed out on it as it plays.
"""

import logging
import queue
import signal
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import yaml
from PIL import Image

from torgo import face
from torgo.bubble import Bubble as SpeechBubble
from torgo.keystrokes import Keystrokes
from torgo.conversation import (
    ENVELOPE_STEP,
    Conversation,
    Event,
    Failed,
    Finished,
    Gateway,
    Missed,
    Player,
    Recorder,
    Speaking,
)
from torgo.face import State
from torgo.mood import Mood
from torgo.battery import Battery, Reading
from torgo.metrics import Textfile
from torgo.power import PowerMenu

log = logging.getLogger("torgo")

AWAKE_FPS = 10
ASLEEP_FPS = 2


class Display(Protocol):
    button_events: queue.SimpleQueue[bool]

    def show(self, image: Image.Image) -> None: ...
    def led(self, color: tuple[int, int, int] | None) -> None: ...
    def backlight(self, level: int) -> None: ...
    def close(self) -> None: ...


class Talk(Protocol):
    events: queue.SimpleQueue[Event]

    def press(self) -> None: ...
    def release(self, held_for: float) -> None: ...


class Bubble(Protocol):
    touches: queue.SimpleQueue[bool]
    choices: queue.SimpleQueue[int]

    def connected(self, now: float) -> bool: ...
    def say(self, text: str, seconds: float) -> None: ...
    def clear(self) -> None: ...
    def menu(self, items: list[str]) -> None: ...
    def show(self, state: str, backlight: int, now: float, battery: Reading | None = None) -> None: ...


@dataclass(frozen=True)
class DaemonSettings:
    whisplay_runtime: Path = Path("~/Whisplay/runtime")
    sleep_after_minutes: float = 10.0
    backlight: int = 80
    asleep_backlight: int = 10
    # The gateway on bricktop, and the Whisplay's sound card: the mic straight
    # from the card at 16 kHz, the speaker through the Whisplay's default
    # device, which resamples any voice to the card's 48 kHz (plughw passes
    # 22050 Hz on, and the codec refuses it).
    gateway_url: str = "https://torgo.brick.nozdormu.cloud"
    audio_device: str = "plughw:CARD=whisplaysound"
    speaker_device: str = "default"
    bubble_rotation: int = 1
    keystroke_volume: int = 8


def load_settings(path: Path = face.SETTINGS_PATH) -> DaemonSettings:
    document = yaml.safe_load(path.read_text()) or {}
    if not isinstance(document, dict):
        raise ValueError(f"{path}: the settings must be a mapping")
    section = document.get("daemon") or {}
    if not isinstance(section, dict):
        raise ValueError(f"{path}: 'daemon' must be a mapping")
    defaults = DaemonSettings()
    try:
        return DaemonSettings(
            whisplay_runtime=Path(section.get("whisplay_runtime", defaults.whisplay_runtime)).expanduser(),
            sleep_after_minutes=float(section.get("sleep_after_minutes", defaults.sleep_after_minutes)),
            backlight=int(section.get("backlight", defaults.backlight)),
            asleep_backlight=int(section.get("asleep_backlight", defaults.asleep_backlight)),
            gateway_url=str(section.get("gateway_url", defaults.gateway_url)),
            audio_device=str(section.get("audio_device", defaults.audio_device)),
            speaker_device=str(section.get("speaker_device", defaults.speaker_device)),
            bubble_rotation=int(section.get("bubble_rotation", defaults.bubble_rotation)) % 4,
            keystroke_volume=max(0, min(100, int(section.get("keystroke_volume", defaults.keystroke_volume)))),
        )
    except (TypeError, ValueError) as error:
        raise ValueError(f"{path}: a 'daemon' setting has the wrong type: {error}") from error


def _drain[Item](events: queue.SimpleQueue[Item]) -> Iterator[Item]:
    """Every button event waiting, without blocking."""
    while True:
        try:
            yield events.get_nowait()
        except queue.Empty:
            return


def _hear_the_answer(talk: Talk | None, mood: Mood, bubble: Bubble | None, now: float) -> None:
    """Pass the answer's news to the mood, and its words to the bubble."""
    if talk is None:
        return
    for event in _drain(talk.events):
        match event:
            case Speaking(text=text, envelope=envelope):
                mood.speaking(envelope, ENVELOPE_STEP, now)
                if bubble is not None:
                    bubble.say(text, len(envelope) * ENVELOPE_STEP)
            case Missed(text=text, envelope=envelope):
                mood.missed(envelope, ENVELOPE_STEP, now)
                if bubble is not None:
                    bubble.say(text, len(envelope) * ENVELOPE_STEP)
            case Finished():
                mood.finished(now)
            case Failed():
                mood.failed(now)


def _press(pressed: bool, pressed_at: float | None, talk: Talk | None, mood: Mood, now: float) -> float | None:
    """One button event; when the button went down, or None once it's up."""
    if pressed:
        mood.button_down(now)
        if talk is not None:
            talk.press()
        return now
    if pressed_at is not None:  # a release with no press seen (at start-up) is ignored
        mood.button_up(now)
        if talk is not None:
            talk.release(now - pressed_at)
    return None


def run(
    display: Display,
    mood: Mood,
    screen: face.Screen,
    talk: Talk | None = None,
    bubble: Bubble | None = None,
    power: PowerMenu | None = None,
    battery: Battery | None = None,
    textfile: Textfile | None = None,
    *,
    stopping: Callable[[], bool],
    clock: Callable[[], float] = time.monotonic,
    pause: Callable[[float], None] = time.sleep,
) -> None:
    """Draw frames until `stopping()` says so."""
    mood.start(clock())
    tick = 0
    shown: State | None = None
    pressed_at: float | None = None
    by_touch = False  # whether the press under way came from the bubble
    while not stopping():
        started = clock()
        # The answer's news first: a press in the same frame then wins.
        _hear_the_answer(talk, mood, bubble, started)
        # Both are read every frame, so neither piles up; one of them counts.
        buttons = list(_drain(display.button_events))
        touches = list(_drain(bubble.touches)) if bubble is not None else []
        touch = bubble is not None and bubble.connected(started)
        if pressed_at is not None and by_touch != touch:
            # The bubble came or went mid-press: that press is over.
            pressed_at = _press(False, pressed_at, talk, mood, started)
        # Menu picks count only while the menu is up: any others are dropped.
        picks = list(_drain(bubble.choices)) if bubble is not None else []
        if power is not None and power.open:
            # The menu has the bubble's touches; the Whisplay's button still talks.
            for item in picks:
                power.choose(item, started)
            power.tick(started)
            touches = []
        for pressed in touches if touch else buttons:
            if pressed and bubble is not None:
                bubble.clear()  # a new question
            pressed_at = _press(pressed, pressed_at, talk, mood, started)
            by_touch = touch
            if touch and power is not None and power.press(pressed, started):
                break  # the menu is open: the rest of these touches are its
        mood.update(started)
        if mood.state is not shown:
            log.info("face: %s", mood.state.value)
            shown = mood.state
        frame = face.expression(
            mood.state, tick, level=mood.level(started), blinking=mood.blinking(started)
        )
        display.show(screen.draw(frame))
        display.led(mood.led())
        display.backlight(mood.backlight())
        if bubble is not None:
            bubble.show(mood.state.value, mood.backlight(), started, battery.reading if battery is not None else None)
        if textfile is not None:
            textfile.update(mood.state, mood.backlight(), touch, started)
        tick += 1
        frame_time = 1 / (ASLEEP_FPS if mood.state is State.SLEEPING else AWAKE_FPS)
        pause(max(0.0, frame_time - (clock() - started)))


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    settings = load_settings()
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())

    # Imported here: it loads PiSugar's driver, which only works on the Pi.
    from torgo.display import Whisplay

    display = Whisplay(settings.whisplay_runtime)
    mood = Mood(
        sleep_after=settings.sleep_after_minutes * 60,
        awake_backlight=settings.backlight,
        asleep_backlight=settings.asleep_backlight,
    )
    bubble = SpeechBubble(rotation=settings.bubble_rotation)
    keystrokes = Keystrokes(settings.keystroke_volume / 100, typing=lambda: bubble.connected(time.monotonic()))
    talk = Conversation(
        Recorder(settings.audio_device), Gateway(settings.gateway_url), Player(settings.speaker_device), keystrokes
    )
    power = PowerMenu(show=bubble.menu)
    battery = Battery()
    battery.start()
    bubble.start()
    log.info("torgo's face is up, asking %s", settings.gateway_url)
    try:
        run(
            display,
            mood,
            face.Screen(face.load_settings()),
            talk,
            bubble,
            power,
            battery,
            Textfile(),
            stopping=stop.is_set,
        )
    finally:
        battery.stop()
        bubble.stop()
        display.close()
        log.info("torgo's face is down")


if __name__ == "__main__":
    main()
