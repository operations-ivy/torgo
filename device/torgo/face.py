"""torgo's pixel face on the Whisplay's 240x280 screen.

The face is a 12x14 grid of 20 px cells: two eyes and a mouth, drawn as
blocks in the homelab's Retro CRT colors. `expression()` turns torgo's state
(plus the animation tick, the voice's loudness and where it's looking) into
blocks; `render()` draws them. The face never shows text: the answer goes to
the ESP32's speech bubble.

Grid coordinates are in cells, counted from the top left; halves are
allowed, so three thinking dots can sit centred under two eyes. The face's
centre line is column 6. The eyes sit in rows 4-6, the mouth from row 10 down,
which keeps the screen's lower-right corner (covered by the ESP32 board;
`keep_clear` in settings.yaml) free of anything that moves.
"""

import enum
import functools
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

import yaml
from PIL import Image, ImageChops, ImageDraw, ImageFilter

WIDTH = 240
HEIGHT = 280
CELL = 20
COLUMNS = WIDTH // CELL
ROWS = HEIGHT // CELL
# Each cell is drawn 2 px smaller than its slot, so the blocks read as pixels.
CELL_GAP = 2

# The Retro CRT palette (homelab-context docs/theme.md).
BACKGROUND = "#111318"
TEXT = "#93b3d7"
DIM = "#5a6a80"
BLUE = "#3e9fe1"
VIOLET = "#9b60e4"
WARN = "#cfd2a8"
ERROR = "#c25f73"

# Where each eye's top-left cell sits when looking straight ahead; eyes are
# two cells wide and three tall.
LEFT_EYE = (3.0, 4.0)
RIGHT_EYE = (7.0, 4.0)
MOUTH_ROW = 10.0

SETTINGS_PATH = Path(__file__).resolve().parent.parent / "settings.yaml"


class Box(NamedTuple):
    """A rectangle in pixels; right and bottom are exclusive."""

    left: float
    top: float
    right: float
    bottom: float

    def overlaps(self, other: "Box") -> bool:
        return (
            self.left < other.right
            and other.left < self.right
            and self.top < other.bottom
            and other.top < self.bottom
        )


class State(enum.StrEnum):
    IDLE = "idle"
    LISTENING = "listening"
    THINKING = "thinking"
    SPEAKING = "speaking"
    ERROR = "error"
    LOW_BATTERY = "low_battery"
    SLEEPING = "sleeping"
    DIZZY = "dizzy"
    SURPRISED = "surprised"


@dataclass(frozen=True)
class Block:
    """A rectangle of cells: its top-left cell and its size, in cells."""

    column: float
    row: float
    width: float = 1.0
    height: float = 1.0

    def cells(self) -> list[tuple[float, float]]:
        """The top-left corner of each cell in the block."""
        return [
            (self.column + across, self.row + down)
            for down in range(round(self.height))
            for across in range(round(self.width))
        ]

    def pixel_box(self) -> Box:
        """The block's outer edges in pixels."""
        return Box(
            self.column * CELL,
            self.row * CELL,
            (self.column + self.width) * CELL,
            (self.row + self.height) * CELL,
        )


@dataclass(frozen=True)
class Expression:
    """What the face shows in one frame."""

    eyes: tuple[Block, ...]
    mouth: tuple[Block, ...]
    eye_color: str = TEXT
    mouth_color: str = TEXT

    def blocks(self) -> tuple[Block, ...]:
        return self.eyes + self.mouth


@dataclass(frozen=True)
class FaceSettings:
    keep_clear: Box = Box(160, 200, 240, 280)
    glow: bool = True


def load_settings(path: Path = SETTINGS_PATH) -> FaceSettings:
    face = (yaml.safe_load(path.read_text()) or {}).get("face") or {}
    if not isinstance(face, dict):
        raise ValueError(f"{path}: 'face' must be a mapping")
    defaults = FaceSettings()
    keep_clear = face.get("keep_clear", defaults.keep_clear)
    if len(keep_clear) != 4:
        raise ValueError(f"{path}: keep_clear is [left, top, right, bottom]")
    return FaceSettings(
        keep_clear=Box(*keep_clear),
        glow=bool(face.get("glow", defaults.glow)),
    )


# Eye shapes, relative to the eye's top-left cell.


def _open_eye(column: float, row: float) -> tuple[Block, ...]:
    return (Block(column, row, 2, 3),)


def _wide_eye(column: float, row: float) -> tuple[Block, ...]:
    return (Block(column, row - 1, 2, 4),)


def _closed_eye(column: float, row: float) -> tuple[Block, ...]:
    return (Block(column, row + 1, 2, 1),)


def _half_eye(column: float, row: float) -> tuple[Block, ...]:
    return (Block(column, row + 1, 2, 2),)


def _x_eye(column: float, row: float) -> tuple[Block, ...]:
    # A 3x3 X centred on the 2-wide eye.
    left = column - 0.5
    corners = ((0, 0), (2, 0), (1, 1), (0, 2), (2, 2))
    return tuple(Block(left + across, row + down) for across, down in corners)


# The 3x3 ring around a spiral eye's centre, clockwise from the top left.
_RING = ((0, 0), (1, 0), (2, 0), (2, 1), (2, 2), (1, 2), (0, 2), (0, 1))


def _spiral_eye(column: float, row: float, tick: int) -> tuple[Block, ...]:
    # A hollow ring with a two-cell gap that moves round each frame: it spins.
    left = column - 0.5
    gap = {tick % len(_RING), (tick + 1) % len(_RING)}
    return tuple(
        Block(left + across, row + down)
        for position, (across, down) in enumerate(_RING)
        if position not in gap
    )


EyeShape = Callable[[float, float], tuple[Block, ...]]


def _both_eyes(shape: EyeShape, gaze: tuple[int, int] = (0, 0)) -> tuple[Block, ...]:
    look_across, look_down = gaze
    return tuple(
        block
        for column, row in (LEFT_EYE, RIGHT_EYE)
        for block in shape(column + look_across, row + look_down)
    )


# Mouth shapes; all stay in columns 4-7 so the lower-right corner stays clear.


def _smile() -> tuple[Block, ...]:
    return (
        Block(4, MOUTH_ROW),
        Block(5, MOUTH_ROW + 1, 2, 1),
        Block(7, MOUTH_ROW),
    )


def _small_o() -> tuple[Block, ...]:
    return (Block(5, MOUTH_ROW, 2, 2),)


def _big_o() -> tuple[Block, ...]:
    return (Block(5, MOUTH_ROW, 2, 3),)


def _flat(width: int = 4) -> tuple[Block, ...]:
    return (Block(6 - width / 2, MOUTH_ROW, width, 1),)


def _talking(level: float) -> tuple[Block, ...]:
    # One to three rows open, with the voice's loudness (0 to 1).
    opening = 1 + round(max(0.0, min(1.0, level)) * 2)
    return (Block(4, MOUTH_ROW, 4, opening),)


def _dots(tick: int) -> tuple[Block, ...]:
    # Three dots centred under the face, appearing one at a time; spaced a
    # cell and a half apart so the third stays out of the covered corner.
    showing = tick % 4
    return tuple(Block(4 + 1.5 * place, MOUTH_ROW) for place in range(showing))


def _wavy(tick: int) -> tuple[Block, ...]:
    return tuple(
        Block(column, MOUTH_ROW + (column + tick) % 2) for column in range(4, 8)
    )


def _clamp_gaze(gaze: tuple[int, int]) -> tuple[int, int]:
    look_across, look_down = gaze
    return (max(-1, min(1, look_across)), max(-1, min(1, look_down)))


def expression(
    state: State,
    tick: int = 0,
    *,
    level: float = 0.0,
    gaze: tuple[int, int] = (0, 0),
    blinking: bool = False,
) -> Expression:
    """The face for a state.

    `tick` drives the animations (dots, spiral, wobble), `level` is the
    voice's loudness while speaking, `gaze` is where the eyes look in whole
    cells (-1 to 1 each way: the tilt, or thinking's look up), and
    `blinking` closes the eyes for a frame.
    """
    look = _clamp_gaze(gaze)
    eyes = _both_eyes(_closed_eye if blinking else _open_eye, look)
    match state:
        case State.IDLE:
            return Expression(eyes, _smile())
        case State.LISTENING:
            wide = eyes if blinking else _both_eyes(_wide_eye, look)
            return Expression(wide, _small_o(), eye_color=BLUE)
        case State.THINKING:
            looking_up = _both_eyes(_open_eye, (1, -1))
            return Expression(looking_up, _dots(tick), mouth_color=VIOLET)
        case State.SPEAKING:
            return Expression(eyes, _talking(level))
        case State.ERROR:
            return Expression(
                _both_eyes(_x_eye), _wavy(tick), eye_color=ERROR, mouth_color=ERROR
            )
        case State.LOW_BATTERY:
            return Expression(
                _both_eyes(_half_eye, look), _flat(), eye_color=WARN, mouth_color=WARN
            )
        case State.SLEEPING:
            return Expression(
                _both_eyes(_closed_eye), _flat(2), eye_color=DIM, mouth_color=DIM
            )
        case State.DIZZY:
            return Expression(_both_eyes(functools.partial(_spiral_eye, tick=tick)), _wavy(tick))
        case State.SURPRISED:
            return Expression(_both_eyes(_wide_eye, look), _big_o())
    raise ValueError(f"no face for {state!r}")


@functools.cache
def _scanlines() -> Image.Image:
    """A mask that darkens every other pixel row by 15%, like a CRT.

    Cached and shared between frames: only ever read, never drawn on.
    """
    mask = Image.new("RGB", (WIDTH, HEIGHT), "white")
    draw = ImageDraw.Draw(mask)
    for row in range(1, HEIGHT, 2):
        draw.line([(0, row), (WIDTH, row)], fill=(217, 217, 217))
    return mask


def _draw_blocks(face: Expression) -> Image.Image:
    image = Image.new("RGB", (WIDTH, HEIGHT), BACKGROUND)
    draw = ImageDraw.Draw(image)
    for blocks, color in ((face.eyes, face.eye_color), (face.mouth, face.mouth_color)):
        for block in blocks:
            for column, row in block.cells():
                left = round(column * CELL) + CELL_GAP // 2
                top = round(row * CELL) + CELL_GAP // 2
                draw.rectangle(
                    [left, top, left + CELL - CELL_GAP - 1, top + CELL - CELL_GAP - 1],
                    fill=color,
                )
    return image


def render(face: Expression, settings: FaceSettings | None = None) -> Image.Image:
    """Draw a frame: the blocks, a soft glow around them, then scanlines."""
    settings = settings or FaceSettings()
    image = _draw_blocks(face)
    if settings.glow:
        halo = image.filter(ImageFilter.GaussianBlur(6))
        halo = Image.blend(Image.new("RGB", image.size, BACKGROUND), halo, 0.6)
        image = ImageChops.lighter(image, halo)
    return ImageChops.multiply(image, _scanlines())
