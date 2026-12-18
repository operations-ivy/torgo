"""What torgo's face is doing, as a state machine with no hardware in it.

The daemon feeds it the button and the clock; it answers with the face's
state, whether the eyes are mid-blink, and what the LED and backlight should
be. Until the gateway exists, a press and release plays out listening, then
a short spell of thinking, then back to idle.
"""

import random
from dataclasses import dataclass, field

from torgo.face import State

# How long the placeholder "thinking" lasts after the button is let go, until
# the gateway answers for real.
THINKING_SECONDS = 2.0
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
}
# The states whose eyes show, so they blink.
EYES_SHOW = {State.LISTENING, State.SURPRISED}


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

    def update(self, now: float) -> None:
        """Move on whatever the clock says should move on."""
        if self.state is State.THINKING and now - self._since >= THINKING_SECONDS:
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
        self._schedule_blink(now)

    def _schedule_blink(self, now: float) -> None:
        self._next_blink = now + self.chooser.uniform(*BLINK_EVERY)
