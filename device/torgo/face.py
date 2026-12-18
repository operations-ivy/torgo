"""torgo's face on the Whisplay's 240x280 screen: glowing vector lines.

The look is a vector arcade screen gone pixel art, in the homelab's Retro
CRT colors: the shapes are vector lines, drawn a big 4 px pixel wide on a
60x70 grid with no smoothing, with a blocky glow, a faint afterglow from
the last frame, and a seam between the big pixels. The character has some attitude: small
dark shades by default and a sneaky smirk; the shades move with the mood
(pulled down to peek when listening, slid down the nose when surprised,
cracked on an error, knocked off when dizzy). Speaking turns the mouth into
a waveform that moves with the voice. The face never shows text: the answer
goes to the ESP32's speech bubble.

`expression()` turns torgo's state (plus the animation tick, the voice's
loudness and where it's looking) into strokes, in pixels; `Screen.draw()`
renders them. Everything stays out of the lower-right corner the ESP32 board
covers (`keep_clear` in settings.yaml).
"""

import enum
import functools
import math
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

import yaml
from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter

WIDTH = 240
HEIGHT = 280
# The size of one of the face's big pixels, in screen pixels.
PIXEL = 2
# How many big pixels wide the beam draws its lines.
LINE_PIXELS = 2

# The Retro CRT palette (homelab-context docs/theme.md).
BACKGROUND = "#111318"
# The shades' glass: darker than the background, so the lenses read as dark.
GLASS = "#07080b"
TEXT = "#93b3d7"
BRIGHT = "#d4e3f5"
DIM = "#5a6a80"
BLUE = "#3e9fe1"
VIOLET = "#9b60e4"
WARN = "#cfd2a8"
ERROR = "#c25f73"

# The face's layout, in pixels.
LEFT_EYE = (84.0, 112.0)
RIGHT_EYE = (152.0, 112.0)
# Half the lenses' width and height, corner to corner: near square. Multiples
# of PIXEL, so the outline sits on the big-pixel grid.
LENS_RADII = (24.0, 20.0)
# How far the middle of each side bows out, in pixels; the corners stay sharp.
LENS_BULGE = 3.0
MOUTH = (118.0, 186.0)
MOUTH_HALF_WIDTH = 34.0
# Ticks between glints across the shades while idle (at about 10 frames a second).
GLINT_EVERY = 60

SETTINGS_PATH = Path(__file__).resolve().parent.parent / "settings.yaml"

Point = tuple[float, float]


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
class Stroke:
    """A line through points, in pixels; closed strokes can be filled."""

    points: tuple[Point, ...]
    color: str = TEXT
    closed: bool = False
    fill: str | None = None

    def box(self) -> Box:
        """Where the stroke can land on screen: a big pixel's slack each way."""
        across = [x for x, _ in self.points]
        down = [y for _, y in self.points]
        return Box(min(across) - PIXEL, min(down) - PIXEL, max(across) + PIXEL, max(down) + PIXEL)


@dataclass(frozen=True)
class Expression:
    """What the face shows in one frame."""

    strokes: tuple[Stroke, ...] = ()


@dataclass(frozen=True)
class FaceSettings:
    keep_clear: Box = Box(160, 200, 240, 280)
    glow: bool = True
    afterglow: bool = True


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
        afterglow=bool(face.get("afterglow", defaults.afterglow)),
    )


# Geometry. Angles are in degrees, clockwise from three o'clock (y grows down).


def _arc(
    centre: Point,
    radii: tuple[float, float],
    start: float = 0.0,
    end: float = 360.0,
    steps: int = 32,
) -> tuple[Point, ...]:
    centre_x, centre_y = centre
    radius_x, radius_y = radii
    points = []
    for step in range(steps + 1):
        angle = math.radians(start + (end - start) * step / steps)
        points.append((centre_x + radius_x * math.cos(angle), centre_y + radius_y * math.sin(angle)))
    return tuple(points)


def _cushion(centre: Point, radii: tuple[float, float], steps: int = 10) -> tuple[Point, ...]:
    """A square inflated slightly: the corners stay sharp, each side bows out.

    Each side is a quadratic curve from corner to corner whose control point
    sits twice LENS_BULGE out from the side's middle, so the middle moves out
    by the bulge and the corners stay put.
    """
    centre_x, centre_y = centre
    half_width, half_height = radii
    corners = (
        (centre_x - half_width, centre_y - half_height),
        (centre_x + half_width, centre_y - half_height),
        (centre_x + half_width, centre_y + half_height),
        (centre_x - half_width, centre_y + half_height),
    )
    points = []
    for place, (start_x, start_y) in enumerate(corners):
        end_x, end_y = corners[(place + 1) % len(corners)]
        middle_x, middle_y = (start_x + end_x) / 2, (start_y + end_y) / 2
        outward_x, outward_y = middle_x - centre_x, middle_y - centre_y
        length = math.hypot(outward_x, outward_y)
        control_x = middle_x + 2 * LENS_BULGE * outward_x / length
        control_y = middle_y + 2 * LENS_BULGE * outward_y / length
        for step in range(steps):
            along = step / steps
            before, after = (1 - along) ** 2, along**2
            between = 2 * (1 - along) * along
            points.append(
                (
                    before * start_x + between * control_x + after * end_x,
                    before * start_y + between * control_y + after * end_y,
                )
            )
    return tuple(points)


def _rotate(points: Iterable[Point], centre: Point, degrees: float) -> tuple[Point, ...]:
    centre_x, centre_y = centre
    turn = math.radians(degrees)
    cosine, sine = math.cos(turn), math.sin(turn)
    return tuple(
        (
            centre_x + (x - centre_x) * cosine - (y - centre_y) * sine,
            centre_y + (x - centre_x) * sine + (y - centre_y) * cosine,
        )
        for x, y in points
    )


def _dot(centre: Point, radius: float, color: str) -> Stroke:
    return Stroke(_arc(centre, (radius, radius), steps=16), color, closed=True, fill=color)


# The parts of the face.


def _shades(
    color: str = TEXT,
    *,
    lowered: float = 0.0,
    tilt: float = 0.0,
    glint: float | None = None,
    cracked: bool = False,
) -> tuple[Stroke, ...]:
    """Two dark, near-square lenses and a bridge; `glint` (0 to 1) sweeps a shine across."""
    strokes = []
    for eye_x, eye_y in (LEFT_EYE, RIGHT_EYE):
        lens = _cushion((eye_x, eye_y + lowered), LENS_RADII)
        strokes.append(Stroke(lens, color, closed=True, fill=GLASS))
    left_x, right_x = LEFT_EYE[0], RIGHT_EYE[0]
    middle_x = (left_x + right_x) / 2
    bridge_y = LEFT_EYE[1] + lowered - 2
    strokes.append(Stroke(_arc((middle_x, bridge_y), (8, 5), 200, 340, steps=8), color))
    if glint is not None:
        for eye_x, eye_y in (LEFT_EYE, RIGHT_EYE):
            shine_x = eye_x - LENS_RADII[0] + 10 + glint * (2 * LENS_RADII[0] - 20)
            centre_y = eye_y + lowered
            strokes.append(Stroke(((shine_x - 4, centre_y + 9), (shine_x + 4, centre_y - 9)), BRIGHT))
    if cracked:
        eye_x, eye_y = RIGHT_EYE
        centre_y = eye_y + lowered
        crack = (
            (eye_x - 14, centre_y - 13),
            (eye_x - 3, centre_y - 2),
            (eye_x - 8, centre_y + 4),
            (eye_x + 6, centre_y + 14),
        )
        strokes.append(Stroke(crack, color))
    if tilt:
        centre = (middle_x, LEFT_EYE[1] + lowered)
        strokes = [
            Stroke(_rotate(stroke.points, centre, tilt), stroke.color, stroke.closed, stroke.fill)
            for stroke in strokes
        ]
    return tuple(strokes)


def _peeking_eyes(
    radius: float,
    color: str = TEXT,
    *,
    lowered: float,
    gaze: Point = (0.0, 0.0),
    blinking: bool = False,
) -> tuple[Stroke, ...]:
    """Eyes peeking over shades lowered by `lowered`: the tops of two dots
    sitting on the lenses' rims. Gaze slides them along the rim."""
    look_across = gaze[0]
    strokes = []
    for eye_x, eye_y in (LEFT_EYE, RIGHT_EYE):
        rim = eye_y + lowered - LENS_RADII[1] - LENS_BULGE - 1
        centre = (eye_x + 8 * look_across, rim)
        left, right = centre[0] - radius, centre[0] + radius
        if blinking:
            strokes.append(Stroke(((left, rim - 2), (right, rim - 2)), color))
        else:
            # A block sitting on the rim: square pixels, square eyes.
            block = ((left, rim - radius), (right, rim - radius), (right, rim - 2), (left, rim - 2))
            strokes.append(Stroke(block, color, closed=True, fill=color))
    return tuple(strokes)


def _brow(color: str = TEXT, *, raised: float = 10.0) -> Stroke:
    """One cocked eyebrow, over the left eye."""
    eye_x, eye_y = LEFT_EYE
    top = eye_y - LENS_RADII[1] - raised
    return Stroke(((eye_x - 20, top + 6), (eye_x, top - 2), (eye_x + 18, top + 2)), color)


def _smirk(color: str = TEXT) -> Stroke:
    """Flat on the left, curling up on the right."""
    mouth_x, mouth_y = MOUTH
    left = mouth_x - MOUTH_HALF_WIDTH + 6
    return Stroke(
        (
            (left, mouth_y + 3),
            (mouth_x - 4, mouth_y + 5),
            (mouth_x + 10, mouth_y + 4),
            (mouth_x + 20, mouth_y),
            (mouth_x + 27, mouth_y - 8),
            (mouth_x + 29, mouth_y - 13),
        ),
        color,
    )


def _flat(color: str = TEXT, half_width: float = 16.0, offset: float = 0.0) -> Stroke:
    mouth_x, mouth_y = MOUTH
    centre_x = mouth_x + offset
    return Stroke(((centre_x - half_width, mouth_y), (centre_x + half_width, mouth_y)), color)


def _o(radii: tuple[float, float], color: str = TEXT, down: float = 0.0) -> Stroke:
    mouth_x, mouth_y = MOUTH
    return Stroke(_arc((mouth_x, mouth_y + down), radii, steps=20), color, closed=True)


def _waveform(level: float, tick: int, color: str = TEXT) -> Stroke:
    """The voice as a trace: louder is taller; it leans up to the right, like the smirk."""
    mouth_x, mouth_y = MOUTH
    height = 2 + 12 * max(0.0, min(1.0, level))
    steps = 36
    points = []
    for step in range(steps + 1):
        along = step / steps
        envelope = math.sin(math.pi * along)
        wave = math.sin(2 * math.pi * 3 * along + tick * 1.7) + 0.4 * math.sin(
            2 * math.pi * 7 * along - tick * 2.3
        )
        points.append(
            (
                mouth_x - MOUTH_HALF_WIDTH + 2 * MOUTH_HALF_WIDTH * along,
                mouth_y + 3 - 6 * along + height * envelope * wave / 1.4,
            )
        )
    return Stroke(tuple(points), color)


def _zigzag(tick: int, color: str) -> Stroke:
    mouth_x, mouth_y = MOUTH
    return Stroke(
        tuple(
            (mouth_x - MOUTH_HALF_WIDTH + 8 * step, mouth_y + (5 if (step + tick) % 2 else -5))
            for step in range(9)
        ),
        color,
    )


def _wobble(tick: int, color: str = TEXT) -> Stroke:
    mouth_x, mouth_y = MOUTH
    steps = 24
    return Stroke(
        tuple(
            (
                mouth_x - 26 + 52 * step / steps,
                mouth_y + 5 * math.sin(2 * math.pi * 1.5 * step / steps + tick * 0.9),
            )
            for step in range(steps + 1)
        ),
        color,
    )


def _thinking_dots(tick: int) -> tuple[Stroke, ...]:
    mouth_x, mouth_y = MOUTH
    showing = tick % 4
    strokes = []
    for place in range(showing):
        left = mouth_x + 2 + 12 * place
        square = ((left, mouth_y - 3), (left + 6, mouth_y - 3), (left + 6, mouth_y + 3), (left, mouth_y + 3))
        strokes.append(Stroke(square, VIOLET, closed=True, fill=VIOLET))
    return tuple(strokes)


def _spirals(tick: int) -> tuple[Stroke, ...]:
    strokes = []
    for eye_x, eye_y in (LEFT_EYE, RIGHT_EYE):
        steps = 40
        points = []
        for step in range(steps + 1):
            along = step / steps
            angle = 2 * math.pi * 1.6 * along + tick * 0.6
            radius = 4 + 20 * along
            points.append((eye_x + radius * math.cos(angle), eye_y + radius * math.sin(angle)))
        strokes.append(Stroke(tuple(points)))
    return tuple(strokes)


def _snores(tick: int) -> tuple[Stroke, ...]:
    """Two small z's drifting up from above the right lens."""
    eye_x, eye_y = RIGHT_EYE
    strokes = []
    for place in range(2):
        rise = (tick * 2 + place * 22) % 44
        size = 12 + 4 * place
        left = eye_x + 22 + 14 * place
        top = eye_y - 40 - rise
        corners = ((left, top), (left + size, top), (left, top + size), (left + size, top + size))
        strokes.append(Stroke(corners, DIM))
    return tuple(strokes)


def _glint(tick: int) -> float | None:
    """Where the idle glint is across the lenses (0 to 1), or None between glints."""
    phase = tick % GLINT_EVERY
    return phase / 6 if phase <= 6 else None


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
    loudness while speaking (0 to 1), `gaze` is where the eyes look when they
    show (-1 to 1 each way, from the tilt), and `blinking` shuts them for a
    frame.
    """
    look = (max(-1.0, min(1.0, gaze[0])), max(-1.0, min(1.0, gaze[1])))
    match state:
        case State.IDLE:
            return Expression(_shades(glint=_glint(tick)) + (_smirk(),))
        case State.LISTENING:
            return Expression(
                _shades(BLUE, lowered=12)
                + _peeking_eyes(8, BLUE, lowered=12, gaze=look, blinking=blinking)
                + (_brow(BLUE), _flat(BLUE, 10, offset=6))
            )
        case State.THINKING:
            return Expression(
                _shades(VIOLET)
                + (_brow(VIOLET, raised=14), _flat(TEXT, 8, offset=-14))
                + _thinking_dots(tick)
            )
        case State.SPEAKING:
            return Expression(_shades() + (_waveform(level, tick),))
        case State.ERROR:
            return Expression(_shades(ERROR, cracked=True) + (_zigzag(tick, ERROR),))
        case State.LOW_BATTERY:
            return Expression(_shades(WARN, lowered=8, tilt=-9) + (_flat(WARN, 12, offset=4),))
        case State.SLEEPING:
            return Expression(_shades(DIM) + (_flat(DIM, 8),) + _snores(tick))
        case State.DIZZY:
            return Expression(_spirals(tick) + (_wobble(tick),))
        case State.SURPRISED:
            return Expression(
                _shades(lowered=28)
                + _peeking_eyes(12, lowered=28, gaze=look, blinking=blinking)
                + (_o((8, 11), down=12),)
            )
    raise ValueError(f"no face for {state!r}")


# Rendering. The face is drawn on a coarse grid of PIXEL-sized pixels with no
# smoothing, so lines step like pixel art, then blown up to the screen.


@functools.cache
def _pixel_grid() -> Image.Image:
    """Darkens the last row and column of every big pixel, so each one shows.

    Cached and shared between frames: only ever read, never drawn on.
    """
    mask = Image.new("RGB", (WIDTH, HEIGHT), "white")
    draw = ImageDraw.Draw(mask)
    seam = (190, 190, 190)
    for column in range(PIXEL - 1, WIDTH, PIXEL):
        draw.line([(column, 0), (column, HEIGHT)], fill=seam)
    for row in range(PIXEL - 1, HEIGHT, PIXEL):
        draw.line([(0, row), (WIDTH, row)], fill=seam)
    return mask


@functools.cache
def _vignette() -> Image.Image:
    """Darkens the corners a little, like a tube's curved glass. Read only."""
    gradient = Image.radial_gradient("L").resize((WIDTH, HEIGHT))
    shade = gradient.point(lambda value: round(255 - max(0, value - 150) * 0.7))
    return Image.merge("RGB", (shade, shade, shade))


GRID_SIZE = (WIDTH // PIXEL, HEIGHT // PIXEL)


def _on_grid(points: Iterable[Point]) -> list[Point]:
    return [(x / PIXEL, y / PIXEL) for x, y in points]


def _draw_glass(face: Expression) -> Image.Image:
    """The background with the shades' dark glass on it: never lit, never bloomed."""
    image = Image.new("RGB", GRID_SIZE, BACKGROUND)
    draw = ImageDraw.Draw(image)
    for stroke in face.strokes:
        if stroke.fill == GLASS:
            draw.polygon(_on_grid(stroke.points), fill=GLASS)
    return image


def _draw_beam(face: Expression) -> Image.Image:
    """Everything the beam lights, LINE_PIXELS big pixels wide: lines and lit fills."""
    beam = Image.new("RGB", GRID_SIZE, "black")
    draw = ImageDraw.Draw(beam)
    for stroke in face.strokes:
        points = _on_grid(stroke.points)
        if stroke.fill and stroke.fill != GLASS:
            draw.polygon(points, fill=stroke.fill)
        if stroke.closed:
            points.append(points[0])
        draw.line(points, fill=stroke.color, width=LINE_PIXELS)
    return beam


def _bloom(beam: Image.Image) -> Image.Image:
    """A halo a pixel or two wide around the lines, blocky like the lines."""
    halo = beam.filter(ImageFilter.GaussianBlur(1.1))
    return ImageChops.screen(beam, ImageEnhance.Brightness(halo).enhance(1.3))


class Screen:
    """Draws frames, each keeping a faded copy of the last: the phosphor's afterglow."""

    AFTERGLOW = 0.25

    def __init__(self, settings: FaceSettings | None = None) -> None:
        self.settings = settings or FaceSettings()
        self._last_beam: Image.Image | None = None

    def draw(self, face: Expression) -> Image.Image:
        beam = _draw_beam(face)
        if self.settings.afterglow and self._last_beam is not None:
            fading = ImageEnhance.Brightness(self._last_beam).enhance(self.AFTERGLOW)
            beam = ImageChops.lighter(beam, fading)
        self._last_beam = beam
        lit = _bloom(beam) if self.settings.glow else beam
        # Screen, not lighter: the dark glass stays darker than the background.
        small = ImageChops.screen(_draw_glass(face), lit)
        image = small.resize((WIDTH, HEIGHT), Image.NEAREST)
        image = ImageChops.multiply(image, _vignette())
        return ImageChops.multiply(image, _pixel_grid())


def render(face: Expression, settings: FaceSettings | None = None) -> Image.Image:
    """One frame on its own, with no afterglow from an earlier one."""
    return Screen(settings).draw(face)
