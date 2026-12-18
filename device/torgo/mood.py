"""What torgo's face is doing, as a state machine with no hardware in it.

The daemon feeds it the button and the clock; it answers with the face's
state, whether the eyes are mid-blink, and what the LED and backlight should
be. Holding the button listens; letting go thinks until the conversation
(`conversation.py`) says torgo is speaking, finished, or failed. While it
speaks, `level()` follows the sentence's loudness for the mouth.
"""

import random
from dataclasses import dataclass, field

from torgo.face import State

# How long the face shows an error before it goes back to idle.
ERROR_SECONDS = 3.0
# A blink lasts this long, and comes every few seconds when the eyes show.
BLINK_SECONDS = 0.15
BLINK_EVERY = (3.0, 7.0)

# The LED for each state, as red, green, blue (0-255); off where it's None.
LED = {
    State.IDLE: None,
    State.LISTENING: (0, 70, 255),
    State.THINKING: (110, 0, 255),
    State.SPEAKING: (40, 70, 120),
    State.ERROR: (255, 0, 0),
    State.LOW_BATTERY: (180, 140, 0),
    State.SLEEPING: None,
    State.DIZZY: (40, 70, 120),
    State.SURPRISED: (40, 70, 120),
    State.PUZZLED: (40, 150, 100),  # the bubble's mint, as the face
}
# The states whose eyes show, so they blink.
EYES_SHOW = {State.IDLE, State.LISTENING, State.SPEAKING, State.SURPRISED}
# The states an answer's news can move on from; news reaching any other
# state (a new press already listening, say) is stale and ignored.
ANSWERING = {State.THINKING, State.SPEAKING, State.PUZZLED}
# The states whose mouth moves with the voice.
VOICED = {State.SPEAKING, State.PUZZLED}


@dataclass
class Mood:
    """torgo's state over time. Times are seconds from any steady clock."""

    sleep_after: float = 600.0
    awake_backlight: int = 80
    asleep_backlight: int = 10
    chooser: random.Random = field(default_factory=random.Random)
    state: State = State.IDLE
    # Kept between calls; not for callers to set.
    _since: float = field(default=0.0, init=False)
    _last_activity: float = field(default=0.0, init=False)
    _next_blink: float = field(default=0.0, init=False)
    _blink_until: float = field(default=0.0, init=False)
    _envelope: tuple[float, ...] = field(default=(), init=False)
    _envelope_step: float = field(default=0.1, init=False)
    _sentence_started: float = field(default=0.0, init=False)

    def start(self, now: float) -> None:
        self._enter(State.IDLE, now)
        self._last_activity = now

    def button_down(self, now: float) -> None:
        self._last_activity = now
        self._enter(State.LISTENING, now)

    def button_up(self, now: float) -> None:
        self._last_activity = now
        if self.state is State.LISTENING:
            self._enter(State.THINKING, now)

    def speaking(self, envelope: tuple[float, ...], step: float, now: float) -> None:
        """A sentence starts to play; `envelope` is its loudness every `step` seconds."""
        self._voice(State.SPEAKING, envelope, step, now)

    def missed(self, envelope: tuple[float, ...], step: float, now: float) -> None:
        """Nothing was heard, and torgo says so; `envelope` as for `speaking`."""
        self._voice(State.PUZZLED, envelope, step, now)

    def _voice(self, state: State, envelope: tuple[float, ...], step: float, now: float) -> None:
        """Play a sentence with this face; one face carries on over sentences."""
        if self.state not in ANSWERING:
            return
        self._last_activity = now
        if self.state is not state:
            self._enter(state, now)
        self._envelope = envelope
        self._envelope_step = step
        self._sentence_started = now

    def finished(self, now: float) -> None:
        if self.state in ANSWERING:
            self._last_activity = now
            self._enter(State.IDLE, now)

    def failed(self, now: float) -> None:
        if self.state in ANSWERING:
            self._last_activity = now
            self._enter(State.ERROR, now)

    def level(self, now: float) -> float:
        """How loud the voice is now, 0 to 1; 0 unless the mouth is moving."""
        if self.state not in VOICED:
            return 0.0
        index = int((now - self._sentence_started) / self._envelope_step)
        return self._envelope[index] if 0 <= index < len(self._envelope) else 0.0

    def update(self, now: float) -> None:
        """Move on whatever the clock says should move on."""
        if self.state is State.ERROR and now - self._since >= ERROR_SECONDS:
            self._last_activity = now
            self._enter(State.IDLE, now)
        if self.state is State.IDLE and now - self._last_activity >= self.sleep_after:
            self._enter(State.SLEEPING, now)
        if self.state in EYES_SHOW and now >= self._next_blink:
            self._blink_until = now + BLINK_SECONDS
            self._schedule_blink(now)

    def blinking(self, now: float) -> bool:
        return self.state in EYES_SHOW and now < self._blink_until

    def led(self) -> tuple[int, int, int] | None:
        return LED[self.state]

    def backlight(self) -> int:
        return self.asleep_backlight if self.state is State.SLEEPING else self.awake_backlight

    def _enter(self, state: State, now: float) -> None:
        self.state = state
        self._since = now
        self._blink_until = 0.0
        self._envelope = ()
        self._schedule_blink(now)

    def _schedule_blink(self, now: float) -> None:
        self._next_blink = now + self.chooser.uniform(*BLINK_EVERY)
