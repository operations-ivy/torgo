"""Render every face state on the laptop, to judge the look before the device.

    poetry run python tools/preview_faces.py [outdir]

Writes `sheet.png` (every state side by side at twice the screen's size,
the covered corner outlined) and `faces.gif` (each state animated for two
seconds at ten frames a second, with the afterglow, as on the device).
"""

import math
import sys
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "device"))

from torgo import face  # noqa: E402
from torgo.face import State  # noqa: E402

SCALE = 2
LABEL_HEIGHT = 24
SHEET_COLUMNS = 5
FRAMES_PER_STATE = 20
FRAME_MS = 100
# A tick in the still sheet that shows each state mid-animation (the idle glint included).
STILL_TICK = 3


def _voice(tick: int) -> float:
    """A made-up loudness that rises and falls, for the speaking preview."""
    return 0.5 + 0.5 * math.sin(tick * 0.9) * math.sin(tick * 0.37)


def _enlarge(image: Image.Image) -> Image.Image:
    return image.resize((face.WIDTH * SCALE, face.HEIGHT * SCALE), Image.Resampling.NEAREST)


def _still(state: State, settings: face.FaceSettings) -> Image.Image:
    """The state at STILL_TICK, with the afterglow of the ticks before it."""
    screen = face.Screen(settings)
    for tick in range(STILL_TICK):
        screen.draw(face.expression(state, tick, level=_voice(tick)))
    return _enlarge(screen.draw(face.expression(state, STILL_TICK, level=_voice(STILL_TICK))))


def build_sheet(settings: face.FaceSettings) -> Image.Image:
    states = list(State)
    rows = math.ceil(len(states) / SHEET_COLUMNS)
    cell_width = face.WIDTH * SCALE
    cell_height = face.HEIGHT * SCALE + LABEL_HEIGHT
    sheet = Image.new("RGB", (SHEET_COLUMNS * cell_width, rows * cell_height), "#000000")
    draw = ImageDraw.Draw(sheet)
    left, top, right, bottom = (edge * SCALE for edge in settings.keep_clear)
    for place, state in enumerate(states):
        row_index, column_index = divmod(place, SHEET_COLUMNS)
        origin_x = column_index * cell_width
        origin_y = row_index * cell_height
        sheet.paste(_still(state, settings), (origin_x, origin_y))
        draw.rectangle(
            [origin_x + left, origin_y + top, origin_x + right - 1, origin_y + bottom - 1],
            outline="#3a4350",
        )
        draw.text((origin_x + 8, origin_y + face.HEIGHT * SCALE + 4), state.value, fill=face.TEXT)
    return sheet


def build_animation(settings: face.FaceSettings) -> list[Image.Image]:
    frames = []
    for state in State:
        # A fresh screen for each state, so one state's afterglow doesn't
        # bleed into the next.
        screen = face.Screen(settings)
        for tick in range(FRAMES_PER_STATE):
            labelled = _enlarge(screen.draw(face.expression(state, tick, level=_voice(tick))))
            ImageDraw.Draw(labelled).text((8, 8), state.value, fill=face.DIM)
            frames.append(labelled)
    return frames


def main() -> None:
    outdir = Path(sys.argv[1] if len(sys.argv) > 1 else "previews")
    outdir.mkdir(parents=True, exist_ok=True)
    settings = face.load_settings()
    build_sheet(settings).save(outdir / "sheet.png")
    first, *rest = build_animation(settings)
    first.save(outdir / "faces.gif", save_all=True, append_images=rest, duration=FRAME_MS, loop=0)
    print(outdir / "sheet.png")
    print(outdir / "faces.gif")


if __name__ == "__main__":
    main()
