"""The Whisplay HAT through PiSugar's driver: its screen, RGB LED, backlight
and button.

PiSugar's Python runtime isn't packaged; it lives in their repo's clone
(`whisplay_runtime` in settings.yaml), installed with the driver.
"""

import queue
import sys
from pathlib import Path

from PIL import Image

Color = tuple[int, int, int]


class Whisplay:
    def __init__(self, runtime: Path) -> None:
        if str(runtime) not in sys.path:
            sys.path.insert(0, str(runtime))
        # PiSugar's modules, importable only once their folder is on the path.
        from pillow_compat import image_to_rgb565_bytes
        from whisplay import WhisplayBoard

        self._to_rgb565 = image_to_rgb565_bytes
        self._board = WhisplayBoard()
        self._led: Color | None = None
        self._backlight: int | None = None
        # The driver calls back on its own thread; the daemon reads these
        # from its loop: True for pressed, False for released.
        self.button_events: queue.SimpleQueue[bool] = queue.SimpleQueue()
        self._board.on_button_press(lambda *_: self.button_events.put(True))
        self._board.on_button_release(lambda *_: self.button_events.put(False))

    def show(self, image: Image.Image) -> None:
        self._board.draw_image(0, 0, image.width, image.height, self._to_rgb565(image))

    def led(self, color: Color | None) -> None:
        """Set the RGB LED; None turns it off."""
        if color != self._led:
            self._board.set_rgb(*(color or (0, 0, 0)))
            self._led = color

    def backlight(self, level: int) -> None:
        if level != self._backlight:
            self._board.set_backlight(level)
            self._backlight = level

    def close(self) -> None:
        self.led(None)
        self.backlight(0)
        self._board.cleanup()
