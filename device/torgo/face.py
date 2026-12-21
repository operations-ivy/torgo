"""torgo's face on the Whisplay's 240x280 screen: a pixel-art floating head.

Torgo is a small caretaker who keeps an eye on the place while the Master is
away, and he happens to look like a certain gold-skinned android. The screen
shows just his head, drawn as chunky 8-bit pixels on torgo's dark Retro-CRT
background, hovering with a gentle up-and-down bob as if it floats in the
glass. There are no shoulders and no text: the answer goes to the ESP32's
speech bubble.

One mood a state. Idle hovers and blinks; listening and thinking tint the
eyes (ice, then violet) and the gaze follows the tilt or scans; speaking opens
the mouth with the voice; an error crosses the eyes; low battery goes heavy
lidded and dim; asleep shuts the eyes and drifts a Z or two; dizzy rolls the
eyes and sways; surprised throws the eyes wide; puzzled squints one eye.

`expression()` turns torgo's state (plus the animation tick, the voice's
loudness, where it is looking, and a blink) into an `Expression`: a composed
grid of art-pixels and where it floats. `Screen.draw()` renders that to the
screen, scaled with no smoothing and finished with a soft CRT glow, an optional
faint afterglow and a tube vignette.
"""

import dataclasses
import enum
import functools
import math
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

import yaml
from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter

WIDTH = 240
HEIGHT = 280

# The head is authored as a grid of art-pixels and blown up CELL screen pixels
# each, with no smoothing, so it stays blocky. 24 x 26 at CELL 9 is 216 x 234:
# the head fills most of the 240 x 280 screen, with room to bob.
CELL = 9
GRID_COLUMNS = 24
GRID_ROWS = 26
HEAD_WIDTH = GRID_COLUMNS * CELL
HEAD_HEIGHT = GRID_ROWS * CELL
# Where the head floats at rest: centred across, a little high so the bob and
# the drifting Zs have room above it.
HEAD_LEFT = (WIDTH - HEAD_WIDTH) // 2
HEAD_TOP = (HEIGHT - HEAD_HEIGHT) // 2

# The bob: a gentle hover, a few screen pixels each way, once every BOB_TICKS
# frames (about five seconds at ten frames a second). Kept small and slow: the
# head is redrawn only on frames where it moves a whole pixel, and with no
# tearing sync on the panel each of those can show a tear.
BOB_PIXELS = 3.0
BOB_TICKS = 50
# Asleep, the head sinks a little and drifts on its own slow, shallow bob.
SLEEP_BOB_PIXELS = 3.0
SLEEP_BOB_TICKS = 50
SLEEP_SINK = 3.0

# The palette. The background is torgo's Retro-CRT tint (homelab-context
# docs/theme.md), matching the ESP32 bubble; on it sit Data's colours: pale
# gold skin, near-black swept hair, and gold eyes. 'Y' is the iris: it is left
# to the renderer, which fills it with the state's accent colour.
BACKGROUND = "#0c1018"
HAIR = "#181822"
HAIR_LIGHT = "#2e2e3a"
SKIN = "#ddc68a"
SKIN_SHADOW = "#b89e65"
SKIN_EDGE = "#967e4e"
BROW = "#4a3a28"
SCLERA = "#f4eed6"
PUPIL = "#1e1c18"
GLINT = "#fff8d2"
MOUTH = "#8a5750"

# Accents, reused for the iris and the glow, from the bubble's Retro-CRT
# palette. Gold is the resting eye; the rest mark the mood.
GOLD = "#e8c45a"
ICE = "#8adcf5"
VIOLET = "#9b60e4"
MINT = "#8fd4bd"
PINK = "#e07a90"
BRIGHT = "#d4e3f5"
DIM = "#5a5a52"

PALETTE: dict[str, str | None] = {
    "K": HAIR,
    "k": HAIR_LIGHT,
    "S": SKIN,
    "s": SKIN_SHADOW,
    "o": SKIN_EDGE,
    "B": BROW,
    "W": SCLERA,
    "P": PUPIL,
    "g": GLINT,
    "M": MOUTH,
    "Y": None,  # the iris: filled with the frame's accent
}

SETTINGS_PATH = Path(__file__).resolve().parent.parent / "settings.yaml"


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
    PUZZLED = "puzzled"


Point = tuple[float, float]


class Glyph(NamedTuple):
    """A small sprite drawn over the head, in screen pixels (the drifting Zs)."""

    rows: tuple[str, ...]
    left: int
    top: int
    color: str
    cell: int


@dataclass(frozen=True)
class Expression:
    """What the face shows in one frame: the head grid and where it floats."""

    grid: tuple[str, ...] = ()
    accent: str = GOLD
    bob: float = 0.0  # vertical offset of the head, in screen pixels
    sway: float = 0.0  # horizontal offset of the head, in screen pixels
    brightness: float = 1.0  # dims the head for low battery and sleep
    glyphs: tuple[Glyph, ...] = ()


@dataclass(frozen=True)
class FaceSettings:
    glow: bool = True
    # Off by default: each frame then depends only on its Expression, so
    # finished frames can be cached (the Zero 2 W can't render ten a second).
    afterglow: bool = False


def load_settings(path: Path = SETTINGS_PATH) -> FaceSettings:
    section = (yaml.safe_load(path.read_text()) or {}).get("face") or {}
    if not isinstance(section, dict):
        raise ValueError(f"{path}: 'face' must be a mapping")
    defaults = FaceSettings()
    return FaceSettings(
        glow=bool(section.get("glow", defaults.glow)),
        afterglow=bool(section.get("afterglow", defaults.afterglow)),
    )


# The head, at rest, with no eyes or mouth: those are painted on per state so
# one base serves every mood. Hair swept back off a high forehead with a faint
# widow's peak and receded temples; a gold face narrowing to a floating chin.
_HEAD_BLANK: tuple[str, ...] = (
    "........KKKKKKKK........",  # 0
    "......KKKKKKKKKKKK......",  # 1
    ".....KKKKKKKKKKKKKK.....",  # 2
    "....KKKKKKKKKKKKKKKK....",  # 3
    "...KKKKKKKKKKKKKKKKKK...",  # 4
    "..KKKKKKKKKKKKKKKKKKKK..",  # 5
    "..KKKKKKKKKKKKKKKKKKKK..",  # 6
    "..KKKSSSSSKKKKSSSSSKKK..",  # 7  receded temples, centre peak
    "..KKSSSSSSSKKSSSSSSSKK..",  # 8
    "..KKSSSSSSSSSSSSSSSSKK..",  # 9
    "..KKSSSSSSSSSSSSSSSSKK..",  # 10
    "..KKsSSSSSSSSSSSSSSsKK..",  # 11
    "..KKSSBBBBSSSSBBBBSSKK..",  # 12  brows
    "..KKSSSSSSSSSSSSSSSSKK..",  # 13
    "..KKSSSSSSSSSSSSSSSSKK..",  # 14  eye rows 14-16
    "..KKSSSSSSSSSSSSSSSSKK..",  # 15
    "..KKSSSSSSSSSSSSSSSSKK..",  # 16
    "..KKKSSSSSSSoSSSSSSKKK..",  # 17  nose tip
    "..KKKSSSSSSSsSSSSSSKKK..",  # 18  nose base
    "..KKKSSSSSSSSSSSSSSKKK..",  # 19  mouth rows 19-21
    "...KSSSSSSSSSSSSSSSK....",  # 20
    "...KsSSSSSSSSSSSSSsK....",  # 21
    "....oSSSSSSSSSSSSSo.....",  # 22  jaw
    ".....oSSSSSSSSSSo.......",  # 23
    ".......oSSSSSSo.........",  # 24  chin
    "........oSSSSo..........",  # 25
)

# Each eye is a 4-wide, 3-tall sprite; the two sit at these left columns, with
# their top at EYE_TOP. The mouth is painted on row MOUTH_ROW.
EYE_TOP = 14
LEFT_EYE_COLUMN = 6
RIGHT_EYE_COLUMN = 14
MOUTH_ROW = 20
MOUTH_LEFT = 9
MOUTH_RIGHT = 14  # inclusive


class EyeStyle(enum.Enum):
    OPEN = enum.auto()  # gold iris, pupil, glint; the gaze moves the pupil
    SHUT = enum.auto()  # a blink or sleep: a lid line across
    TIRED = enum.auto()  # a heavy lid, half the eye under it
    WIDE = enum.auto()  # iris thrown open, brows up
    CROSS = enum.auto()  # an x, for an error


def _blank_grid() -> list[list[str]]:
    return [list(row) for row in _HEAD_BLANK]


def _put(grid: list[list[str]], column: int, row: int, char: str) -> None:
    if 0 <= row < GRID_ROWS and 0 <= column < GRID_COLUMNS:
        grid[row][column] = char


def _paint_eye(
    grid: list[list[str]],
    left_column: int,
    style: EyeStyle,
    gaze: Point,
) -> None:
    """Draw one 4x3 eye at left_column, EYE_TOP, in the given style."""
    top = EYE_TOP
    if style is EyeStyle.SHUT:
        for column in range(4):
            _put(grid, left_column + column, top + 1, "B")
        return
    if style is EyeStyle.CROSS:
        for offset in range(3):
            _put(grid, left_column + offset, top + offset, "K")
            _put(grid, left_column + 3 - offset, top + offset, "K")
        return
    if style is EyeStyle.TIRED:
        for column in range(4):
            _put(grid, left_column + column, top, "B")  # heavy lid
        _put(grid, left_column + 1, top + 1, "Y")
        _put(grid, left_column + 2, top + 1, "Y")
        _put(grid, left_column + 1, top + 2, "W")
        _put(grid, left_column + 2, top + 2, "W")
        return
    # OPEN and WIDE: sclera box, a two-pixel iris, a pupil and a glint. The
    # gaze slides the pupil within the eye (-1..1 each way).
    for column, char in enumerate("WWWW" if style is EyeStyle.WIDE else "SWWS"):
        _put(grid, left_column + column, top, char)
    for column, char in enumerate("WYYW"):
        _put(grid, left_column + column, top + 1, char)
    pupil_column = left_column + 1 + round(max(-1.0, min(1.0, gaze[0])))
    pupil_column = max(left_column, min(left_column + 2, pupil_column))
    for column in range(4):
        _put(grid, left_column + column, top + 2, "W")
    if style is EyeStyle.WIDE:
        _put(grid, left_column + 1, top + 2, "P")
        _put(grid, left_column + 2, top + 2, "P")
    else:
        _put(grid, pupil_column, top + 2, "P")
        _put(grid, pupil_column + 1, top + 2, "g")


def _paint_eyes(grid: list[list[str]], style: EyeStyle, gaze: Point = (0.0, 0.0)) -> None:
    _paint_eye(grid, LEFT_EYE_COLUMN, style, gaze)
    _paint_eye(grid, RIGHT_EYE_COLUMN, style, gaze)


def _paint_mouth(grid: list[list[str]], open_level: float = 0.0) -> None:
    """A level mouth, or (open_level > 0) one that drops open with the voice."""
    height = 1 + round(2.0 * max(0.0, min(1.0, open_level)))
    for step in range(height):
        for column in range(MOUTH_LEFT, MOUTH_RIGHT + 1):
            _put(grid, column, MOUTH_ROW + step, "M")


def _bob(tick: int, pixels: float = BOB_PIXELS, ticks: int = BOB_TICKS) -> float:
    """The hover: a slow sine, a few pixels each way."""
    return -pixels * math.sin(2 * math.pi * (tick % ticks) / ticks)


_Z = ("ZZZZ", "..Z.", ".Z..", "ZZZZ")


def _snooze(tick: int) -> tuple[Glyph, ...]:
    """A Z or two drifting up and to the right of the head, over and over."""
    glyphs = []
    for place in range(2):
        step = (tick // 3 + place * 7) % 14
        left = HEAD_LEFT + HEAD_WIDTH - 40 + 5 * step
        top = HEAD_TOP + 44 - 7 * step - 24 * place
        glyphs.append(Glyph(_Z, left, top, ICE, 3 + place))
    return tuple(glyphs)


def expression(
    state: State,
    tick: int = 0,
    *,
    level: float = 0.0,
    gaze: Point = (0.0, 0.0),
    blinking: bool = False,
) -> Expression:
    """The face for a state.

    `tick` drives the animations (about ten a second), `level` is the voice's
    loudness while speaking (0 to 1), `gaze` is where the eyes look (-1 to 1
    each way, from the tilt), and `blinking` shuts open eyes for a frame.
    """
    grid = _blank_grid()
    bob = _bob(tick)
    match state:
        case State.IDLE:
            _paint_eyes(grid, EyeStyle.SHUT if blinking else EyeStyle.OPEN, gaze)
            _paint_mouth(grid)
            accent = GOLD
        case State.LISTENING:
            _paint_eyes(grid, EyeStyle.SHUT if blinking else EyeStyle.OPEN, gaze)
            _paint_mouth(grid)
            accent = ICE
        case State.THINKING:
            # The eyes scan: the pupil slides side to side as it thinks.
            scan = (math.sin(tick * 0.6), -0.4)
            _paint_eyes(grid, EyeStyle.OPEN, scan)
            _paint_mouth(grid)
            accent = VIOLET
        case State.SPEAKING:
            _paint_eyes(grid, EyeStyle.SHUT if blinking else EyeStyle.OPEN, gaze)
            _paint_mouth(grid, open_level=level)
            accent = GOLD
        case State.ERROR:
            _paint_eyes(grid, EyeStyle.CROSS)
            _paint_mouth(grid)
            accent = PINK
        case State.LOW_BATTERY:
            _paint_eyes(grid, EyeStyle.TIRED)
            _paint_mouth(grid)
            return Expression(_freeze(grid), MINT, bob=_bob(tick, pixels=2.0), brightness=0.55)
        case State.SLEEPING:
            _paint_eyes(grid, EyeStyle.SHUT)
            _paint_mouth(grid)
            return Expression(
                _freeze(grid),
                DIM,
                bob=_bob(tick, pixels=SLEEP_BOB_PIXELS, ticks=SLEEP_BOB_TICKS) + SLEEP_SINK,
                brightness=0.6,
                glyphs=_snooze(tick),
            )
        case State.DIZZY:
            # The eyes roll: the pupil goes round, and the head sways.
            angle = tick * 0.8
            _paint_eyes(grid, EyeStyle.OPEN, (math.cos(angle), math.sin(angle)))
            _paint_mouth(grid, open_level=0.3)
            return Expression(_freeze(grid), GOLD, bob=bob, sway=4.0 * math.sin(angle))
        case State.SURPRISED:
            _paint_eyes(grid, EyeStyle.WIDE)
            _paint_mouth(grid, open_level=1.0)
            return Expression(_freeze(grid), BRIGHT, bob=bob - 3.0)
        case State.PUZZLED:
            # One eye open, one squinting: it did not quite catch that.
            _paint_eye(grid, LEFT_EYE_COLUMN, EyeStyle.OPEN, gaze)
            _paint_eye(grid, RIGHT_EYE_COLUMN, EyeStyle.TIRED, gaze)
            _paint_mouth(grid)
            return Expression(_freeze(grid), MINT, bob=bob, sway=2.0)
        case _:
            raise ValueError(f"no face for {state!r}")
    return Expression(_freeze(grid), accent, bob=bob)


def _freeze(grid: list[list[str]]) -> tuple[str, ...]:
    return tuple("".join(row) for row in grid)


# Rendering. The head grid becomes an image at art resolution, scaled up with
# no smoothing, floated onto the background, then finished like a CRT tube.


def _head_image(grid: tuple[str, ...], accent: str, brightness: float) -> Image.Image:
    """The head at art resolution (one pixel a cell), transparent behind it."""
    image = Image.new("RGBA", (GRID_COLUMNS, GRID_ROWS), (0, 0, 0, 0))
    pixels = image.load()
    for row_index, row in enumerate(grid):
        for column_index, char in enumerate(row):
            if char == ".":
                continue
            color = accent if char == "Y" else PALETTE.get(char)
            if color is None:
                continue
            red, green, blue = _rgb(color)
            if brightness != 1.0:
                red = round(red * brightness)
                green = round(green * brightness)
                blue = round(blue * brightness)
            pixels[column_index, row_index] = (red, green, blue, 255)
    return image.resize((HEAD_WIDTH, HEAD_HEIGHT), Image.Resampling.NEAREST)


@functools.cache
def _rgb(color: str) -> tuple[int, int, int]:
    value = color.lstrip("#")
    red, green, blue = (int(value[index : index + 2], 16) for index in (0, 2, 4))
    return red, green, blue


def _stamp_glyph(canvas: Image.Image, glyph: Glyph) -> None:
    draw = ImageDraw.Draw(canvas)
    red, green, blue = _rgb(glyph.color)
    for row_index, row in enumerate(glyph.rows):
        for column_index, char in enumerate(row):
            if char in " .":
                continue
            left = glyph.left + column_index * glyph.cell
            top = glyph.top + row_index * glyph.cell
            draw.rectangle(
                (left, top, left + glyph.cell - 1, top + glyph.cell - 1),
                fill=(red, green, blue),
            )


@functools.cache
def _vignette() -> Image.Image:
    """Darkens the corners a little, like a tube's curved glass. Read only."""
    gradient = Image.radial_gradient("L").resize((WIDTH, HEIGHT))
    shade = gradient.point(lambda value: round(255 - max(0, value - 150) * 0.7))
    return Image.merge("RGB", (shade, shade, shade))


# The glow: a soft halo in the frame's accent colour, so the pixel head still
# reads as lit phosphor without losing its blocky edges.
GLOW_RADIUS = CELL * 0.5
GLOW_STRENGTH = 0.45


def _glow(lit: Image.Image, accent: str) -> Image.Image:
    """A soft accent-tinted bloom around whatever is lit this frame."""
    halo = lit.convert("L").filter(ImageFilter.GaussianBlur(GLOW_RADIUS))
    red, green, blue = _rgb(accent)
    tint = ImageChops.multiply(
        Image.merge("RGB", (halo, halo, halo)),
        Image.new("RGB", lit.size, (red, green, blue)),
    )
    return ImageChops.screen(lit, ImageEnhance.Brightness(tint).enhance(GLOW_STRENGTH))


class Screen:
    """Draws frames, each keeping a faded copy of the last: the phosphor's afterglow.

    With no afterglow a frame depends only on its Expression, and the face
    cycles through a small set of them (bob positions times moods), so
    finished frames are cached: after the first lap a frame costs nothing.
    """

    AFTERGLOW = 0.12  # a faint trail, kept low so the moving head does not smear
    CACHE_FRAMES = 128  # about 26 MB at most (200 KB a frame); the face uses fewer

    def __init__(self, settings: FaceSettings | None = None) -> None:
        self.settings = settings or FaceSettings()
        self._last_lit: Image.Image | None = None
        self._finished: OrderedDict[Expression, Image.Image] = OrderedDict()

    def _lit(self, frame: Expression) -> Image.Image:
        """Everything the screen lights this frame, on black: head and glyphs."""
        lit = Image.new("RGB", (WIDTH, HEIGHT), "black")
        if frame.grid:
            head = _head_image(frame.grid, frame.accent, frame.brightness)
            left = HEAD_LEFT + round(frame.sway)
            top = HEAD_TOP + round(frame.bob)
            lit.paste(head, (left, top), head)
        for glyph in frame.glyphs:
            _stamp_glyph(lit, glyph)
        return lit

    def _finish(self, shown: Image.Image, accent: str) -> Image.Image:
        if self.settings.glow:
            shown = _glow(shown, accent)
        image = ImageChops.screen(Image.new("RGB", (WIDTH, HEIGHT), BACKGROUND), shown)
        return ImageChops.multiply(image, _vignette())

    def draw(self, frame: Expression) -> Image.Image:
        """The frame as the screen shows it. Read only: it may be cached."""
        if not self.settings.afterglow:
            # The screen shows offsets in whole pixels: key on those.
            frame = dataclasses.replace(frame, bob=round(frame.bob), sway=round(frame.sway))
            cached = self._finished.get(frame)
            if cached is None:
                cached = self._finish(self._lit(frame), frame.accent)
                self._finished[frame] = cached
                if len(self._finished) > self.CACHE_FRAMES:
                    self._finished.popitem(last=False)
            else:
                self._finished.move_to_end(frame)
            return cached
        lit = self._lit(frame)
        shown = lit
        if self._last_lit is not None:
            fading = ImageEnhance.Brightness(self._last_lit).enhance(self.AFTERGLOW)
            shown = ImageChops.lighter(lit, fading)
        self._last_lit = lit
        return self._finish(shown, frame.accent)


def render(frame: Expression, settings: FaceSettings | None = None) -> Image.Image:
    """One frame on its own, with no afterglow from an earlier one."""
    return Screen(settings).draw(frame)
