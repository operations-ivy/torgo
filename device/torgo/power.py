"""The power menu, on the speech bubble: torgo's own buttons are covered.

Three quick taps on the bubble open it: POWER OFF and RESTART, a band each.
A tap on one asks again (that action, or CANCEL), and a second tap on it does
it. Five seconds with no tap closes the menu; so does CANCEL. While it's open
the bubble's touches are the menu's, not the talk button's.

The menu only decides; `act` does the deed (systemctl, allowed for torgo's
user by the polkit rule install.sh puts in place).
"""

import enum
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field

TAPS = 3
TAP_LONGEST = 0.35  # a touch held longer is the talk button, not a tap
TAPS_WITHIN = 1.5  # from the first tap's touch to the last's
IDLE_CLOSES = 5.0


class Action(enum.StrEnum):
    POWER_OFF = "poweroff"
    RESTART = "reboot"


LABELS = {Action.POWER_OFF: "POWER OFF", Action.RESTART: "RESTART"}
CHOICES = (Action.POWER_OFF, Action.RESTART)
CANCEL = "CANCEL"


def systemctl(action: Action) -> None:
    """Power off or restart the Pi. Not waited on: it's going down."""
    subprocess.Popen(["systemctl", action.value], stdin=subprocess.DEVNULL)


@dataclass
class PowerMenu:
    show: Callable[[list[str]], None]  # the bubble's menu: its items, or [] to close it
    act: Callable[[Action], None] = systemctl
    _downs: list[float] = field(default_factory=list, init=False)  # recent taps' touch-down times
    _down_at: float | None = field(default=None, init=False)
    _open_since: float | None = field(default=None, init=False)
    _asking: Action | None = field(default=None, init=False)
    done: Action | None = None  # what it did: torgo is going down

    @property
    def open(self) -> bool:
        return self._open_since is not None

    def press(self, down: bool, now: float) -> bool:
        """A touch on the bubble while the menu is closed; True if it opened it."""
        if down:
            self._down_at = now
            return False
        if self._down_at is None or now - self._down_at > TAP_LONGEST:
            self._down_at = None
            self._downs.clear()  # a hold breaks the run
            return False
        tapped_at, self._down_at = self._down_at, None
        self._downs = [earlier for earlier in self._downs if tapped_at - earlier <= TAPS_WITHIN]
        self._downs.append(tapped_at)
        if len(self._downs) < TAPS:
            return False
        self._downs.clear()
        self._open_since = now
        self._asking = None
        self.show([LABELS[choice] for choice in CHOICES])
        return True

    def choose(self, item: int, now: float) -> None:
        """A tap on the menu's band `item`."""
        if not self.open:
            return
        self._open_since = now
        if self._asking is None:
            if 0 <= item < len(CHOICES):
                self._asking = CHOICES[item]
                self.show([f"TAP: {LABELS[self._asking]}", CANCEL])
            return
        if item == 0:
            action, self._asking = self._asking, None
            self.done = action
            self.show([f"{LABELS[action]}..."])
            self.act(action)
            return
        self.close()

    def tick(self, now: float) -> None:
        """Close the menu once it has sat untouched long enough."""
        if self._open_since is not None and self.done is None and now - self._open_since >= IDLE_CLOSES:
            self.close()

    def close(self) -> None:
        self._open_since = None
        self._asking = None
        self.show([])
