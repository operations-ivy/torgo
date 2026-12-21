"""torgo-face's state for Prometheus, next to the PiSugar's battery readings.

brick-cicd-config's pisugar/ kit runs node-exporter with a textfile directory
on tmpfs and vmagent to ship it; this writes torgo.prom there, so the
battery's drain can be split by what torgo was doing. It writes when the
state changes and every 30 s otherwise. With no textfile directory (the kit
not installed, or a laptop), it does nothing.
"""

import logging
import os
from pathlib import Path

from torgo.face import State

log = logging.getLogger(__name__)

TEXTFILE = Path("/run/node-exporter-textfile/torgo.prom")
EVERY = 30.0


def render(state: State, backlight: int, bubble: bool) -> str:
    lines = [
        "# HELP torgo_face_state 1 for the state torgo's face is in.",
        "# TYPE torgo_face_state gauge",
        *(f'torgo_face_state{{state="{each.value}"}} {int(each is state)}' for each in State),
        "# HELP torgo_face_backlight_percent The Whisplay's backlight.",
        "# TYPE torgo_face_backlight_percent gauge",
        f"torgo_face_backlight_percent {backlight}",
        "# HELP torgo_bubble_connected 1 while the speech bubble is plugged in and answering.",
        "# TYPE torgo_bubble_connected gauge",
        f"torgo_bubble_connected {int(bubble)}",
    ]
    return "\n".join(lines) + "\n"


class Textfile:
    """torgo.prom: rewritten on a change and every `every` seconds; after one failed write, left alone."""

    def __init__(self, path: Path = TEXTFILE, every: float = EVERY) -> None:
        self.path = path
        self.every = every
        self._written: tuple[State, int, bool] | None = None
        self._written_at = 0.0
        self._broken = False

    def update(self, state: State, backlight: int, bubble: bool, now: float) -> None:
        current = (state, backlight, bubble)
        if self._broken or not self.path.parent.is_dir():
            return
        if current == self._written and now - self._written_at < self.every:
            return
        partial = self.path.with_name(f".{self.path.name}.partial")
        try:
            partial.write_text(render(*current))
            partial.chmod(0o644)
            os.replace(partial, self.path)
        except OSError as error:  # not in node-textfile yet: once, then quiet
            log.warning("metrics: can't write %s (%s); not trying again", self.path, error)
            self._broken = True
            return
        self._written = current
        self._written_at = now
