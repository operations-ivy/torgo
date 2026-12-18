"""Render every face state to PNGs on the laptop, to judge the look.

    poetry run python tools/preview_faces.py [outdir]

Writes one PNG per state at twice the screen's size, plus `sheet.png` with
all of them side by side. The covered corner (keep_clear) is outlined in
the sheet so the layout can be checked.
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


def main() -> None:
    outdir = Path(sys.argv[1] if len(sys.argv) > 1 else "previews")
    outdir.mkdir(parents=True, exist_ok=True)
    settings = face.load_settings()
    frames = []
    for state in State:
        image = face.render(face.expression(state, tick=2, level=0.6), settings)
        image = image.resize((face.WIDTH * SCALE, face.HEIGHT * SCALE), Image.NEAREST)
        image.save(outdir / f"{state.value}.png")
        frames.append((state, image))

    rows = math.ceil(len(frames) / SHEET_COLUMNS)
    cell_width = face.WIDTH * SCALE
    cell_height = face.HEIGHT * SCALE + LABEL_HEIGHT
    sheet = Image.new("RGB", (SHEET_COLUMNS * cell_width, rows * cell_height), "#000000")
    draw = ImageDraw.Draw(sheet)
    left, top, right, bottom = (edge * SCALE for edge in settings.keep_clear)
    for place, (state, image) in enumerate(frames):
        row_index, column_index = divmod(place, SHEET_COLUMNS)
        origin_x = column_index * cell_width
        origin_y = row_index * cell_height
        sheet.paste(image, (origin_x, origin_y))
        draw.rectangle(
            [origin_x + left, origin_y + top, origin_x + right - 1, origin_y + bottom - 1],
            outline="#3a4350",
        )
        draw.text((origin_x + 8, origin_y + face.HEIGHT * SCALE + 4), state.value, fill=face.TEXT)
    sheet.save(outdir / "sheet.png")
    print(outdir / "sheet.png")


if __name__ == "__main__":
    main()
