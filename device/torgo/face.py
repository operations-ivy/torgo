"""torgo's face on the Whisplay's 240x280 screen: glowing vector lines.

The look is a vector arcade screen gone pixel art, in the homelab's Retro
CRT colors: the shapes are vector lines, drawn two big pixels thick on a
120x140 grid of 2 px pixels with no smoothing, with a blocky glow, a faint
afterglow from the last frame, and a seam between the big pixels.

The character is drawn in kaomoji: a ( ) frame, two glyph eyes and a wide
mouth, one mood a state. Idle is (◕‿‿◕) and blinks, and now and then puts
its shades on (⌐■_■); listening watches ( ⚆⚆ ) with the eyes following the
tilt; thinking turns its eyes (✜‿‿✜); speaking opens the mouth with the
voice (◕◡◡◕); an error is (☓‿‿☓), low battery (≖__≖), asleep (⇀‿‿↼),
dizzy spins the eyes and surprised is (°▃▃°). The face never shows text:
the answer goes to the ESP32's speech bubble.

`expression()` turns torgo's state (plus the animation tick, the voice's
loudness and where it's looking) into strokes, in pixels; `Screen.draw()`
renders them. Everything stays out of the lower-right corner the ESP32 board
covers (`keep_clear` in settings.yaml).
"""

import enum
import functools
import math
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

import yaml
from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter

WIDTH = 240
HEIGHT = 280
# The size of one of the face's big pixels, in screen pixels.
PIXEL = 2
GRID_SIZE = (WIDTH // PIXEL, HEIGHT // PIXEL)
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
# The beam switched off: a line drawn in it cuts a gap in a lit shape.
UNLIT = "black"

# The face's layout, in pixels: a ( ) frame across nearly the whole width,
# kept above the corner the ESP32 covers.
FACE_CENTRE = (120.0, 112.0)
BRACKET_RADII = (106.0, 118.0)
BRACKET_SWEEP = 34.0  # degrees each way from the middle
LEFT_EYE = (76.0, 98.0)
RIGHT_EYE = (164.0, 98.0)
EYE_RADIUS = 28.0
MOUTH = (120.0, 158.0)
MOUTH_HALF_WIDTH = 34.0
# Idle puts its shades on for COOL_FOR ticks out of every COOL_EVERY
# (about 4 s a minute, at about 10 frames a second).
COOL_EVERY = 600
COOL_FOR = 40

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
    PUZZLED = "puzzled"


@dataclass(frozen=True)
class Stroke:
    """A line through points, in pixels; closed strokes can be filled."""

    points: tuple[Point, ...]
    color: str = TEXT
    closed: bool = False
    fill: str | None = None
    # A true circle, drawn as one: the points are its outline, for bounds.
    circle: bool = False

    def bounds(self) -> Box:
        """The smallest box around the stroke's points."""
        across = [x for x, _ in self.points]
        down = [y for _, y in self.points]
        return Box(min(across), min(down), max(across), max(down))

    def box(self) -> Box:
        """Where the stroke can land on screen: a big pixel's slack each way."""
        left, top, right, bottom = self.bounds()
        return Box(left - PIXEL, top - PIXEL, right + PIXEL, bottom + PIXEL)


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
    section = (yaml.safe_load(path.read_text()) or {}).get("face") or {}
    if not isinstance(section, dict):
        raise ValueError(f"{path}: 'face' must be a mapping")
    defaults = FaceSettings()
    keep_clear = section.get("keep_clear", defaults.keep_clear)
    if len(keep_clear) != 4:
        raise ValueError(f"{path}: keep_clear is [left, top, right, bottom]")
    return FaceSettings(
        keep_clear=Box(*keep_clear),
        glow=bool(section.get("glow", defaults.glow)),
        afterglow=bool(section.get("afterglow", defaults.afterglow)),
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


# The parts of the face. Each eye and mouth is a kaomoji glyph drawn as
# glowing lines: ◕ ⚆ ✜ ☓ ° ≖ ⇀↼ ■ for eyes, ‿‿ __ ◡◡ ▃▃ for mouths.

Eye = Callable[[Point, str], tuple[Stroke, ...]]


def _bracket(side: int, color: str = DIM) -> Stroke:
    """One of the face's ( ) brackets: side -1 is the left one, 1 the right."""
    start = 180.0 - BRACKET_SWEEP if side < 0 else -BRACKET_SWEEP
    end = 180.0 + BRACKET_SWEEP if side < 0 else BRACKET_SWEEP
    return Stroke(_arc(FACE_CENTRE, BRACKET_RADII, start, end, steps=16), color)


def _brackets(color: str = DIM) -> tuple[Stroke, ...]:
    return (_bracket(-1, color), _bracket(1, color))


def _rectangle(left: float, top: float, right: float, bottom: float) -> tuple[Point, ...]:
    return ((left, top), (right, top), (right, bottom), (left, bottom))


def _circle(centre: Point, radius: float, color: str, *, fill: str | None = None) -> Stroke:
    return Stroke(_arc(centre, (radius, radius)), color, closed=True, fill=fill, circle=True)


def _looking(centre: Point, gaze: Point, reach: float) -> Point:
    return (centre[0] + reach * gaze[0], centre[1] + reach * gaze[1])


def _round_eye(gaze: Point = (0.0, 0.0)) -> Eye:
    """◕: a ring with its upper quarter lit, the lit part following the gaze."""

    def draw(centre: Point, color: str) -> tuple[Stroke, ...]:
        pupil_centre = _looking(centre, gaze, 6)
        quarter = (pupil_centre,) + _arc(pupil_centre, (EYE_RADIUS - 7,) * 2, -100, -10, steps=8)
        return (_circle(centre, EYE_RADIUS, color), Stroke(quarter, color, closed=True, fill=color))

    return draw


def _watching_eye(gaze: Point = (0.0, 0.0), turn: float | None = None) -> Eye:
    """⚆: a ring with a small ring inside, at the gaze or (dizzy) going round."""

    def draw(centre: Point, color: str) -> tuple[Stroke, ...]:
        if turn is None:
            pupil_centre = _looking(centre, gaze, EYE_RADIUS - 12)
        else:
            angle = math.radians(turn)
            reach = EYE_RADIUS - 12
            pupil_centre = (centre[0] + reach * math.cos(angle), centre[1] + reach * math.sin(angle))
        return (_circle(centre, EYE_RADIUS, color), _circle(pupil_centre, 7, color, fill=color))

    return draw


def _shut_eye(centre: Point, color: str) -> tuple[Stroke, ...]:
    """A blink: a line across."""
    centre_x, centre_y = centre
    return (Stroke(((centre_x - EYE_RADIUS, centre_y), (centre_x + EYE_RADIUS, centre_y)), color),)


def _sleepy_eye(centre: Point, color: str) -> tuple[Stroke, ...]:
    """⇀ and ↼: a line with a barb on its inner end (the nose side)."""
    centre_x, centre_y = centre
    inward = 1 if centre_x < FACE_CENTRE[0] else -1
    tip = (centre_x + inward * EYE_RADIUS, centre_y)
    line = ((centre_x - inward * EYE_RADIUS, centre_y), tip)
    barb = (tip, (tip[0] - inward * 12, centre_y - 10))
    return (Stroke(line, color), Stroke(barb, color))


def _half_eye(centre: Point, color: str) -> tuple[Stroke, ...]:
    """≖: a heavy lid across, the eye's lower half showing under it."""
    centre_x, centre_y = centre
    lid = ((centre_x - EYE_RADIUS, centre_y), (centre_x + EYE_RADIUS, centre_y))
    under = _arc((centre_x, centre_y + 2), (EYE_RADIUS - 8, EYE_RADIUS - 10), 0, 180, steps=12)
    return (Stroke(lid, color), Stroke(under, color, closed=True, fill=color))


def _star_eye(turn: float) -> Eye:
    """✜: four lit petals around the middle, turning slowly."""

    def draw(centre: Point, color: str) -> tuple[Stroke, ...]:
        petals = []
        for quarter in range(4):
            angle = math.radians(turn + 90 * quarter)
            petal_centre = (centre[0] + 14 * math.cos(angle), centre[1] + 14 * math.sin(angle))
            petals.append(_circle(petal_centre, 7, color, fill=color))
        return tuple(petals)

    return draw


def _cross_eye(centre: Point, color: str) -> tuple[Stroke, ...]:
    """☓."""
    centre_x, centre_y = centre
    reach = EYE_RADIUS - 6
    return (
        Stroke(((centre_x - reach, centre_y - reach), (centre_x + reach, centre_y + reach)), color),
        Stroke(((centre_x - reach, centre_y + reach), (centre_x + reach, centre_y - reach)), color),
    )


def _wide_eye(centre: Point, color: str) -> tuple[Stroke, ...]:
    """°: small and high, as if the brows shot up."""
    return (_circle((centre[0], centre[1] - 12), 11, color),)


def _shades() -> tuple[Stroke, ...]:
    """⌐■■: square dark lenses lit at the rim, a bridge, and the arm."""
    left_x, eye_y = LEFT_EYE
    right_x, _ = RIGHT_EYE
    top = eye_y - EYE_RADIUS + 6
    bottom = eye_y + EYE_RADIUS - 6
    strokes = [
        Stroke(_rectangle(centre_x - EYE_RADIUS, top, centre_x + EYE_RADIUS, bottom), BRIGHT, closed=True, fill=GLASS)
        for centre_x in (left_x, right_x)
    ]
    strokes.append(Stroke(((left_x + EYE_RADIUS, top + 8), (right_x - EYE_RADIUS, top + 8)), BRIGHT))
    arm = ((left_x - EYE_RADIUS, top + 2), (left_x - EYE_RADIUS - 16, top + 2), (left_x - EYE_RADIUS - 16, top + 14))
    strokes.append(Stroke(arm, BRIGHT))
    return tuple(strokes)


def _smile(color: str) -> tuple[Stroke, ...]:
    """‿‿: two shallow cups side by side."""
    centre_x, centre_y = MOUTH
    half = MOUTH_HALF_WIDTH / 2
    return tuple(
        Stroke(_arc((centre_x + side * half, centre_y), (half, 10), 0, 180, steps=12), color) for side in (-1, 1)
    )


def _flat(color: str, half_width: float = MOUTH_HALF_WIDTH * 0.8) -> tuple[Stroke, ...]:
    """__ (or a short _)."""
    centre_x, centre_y = MOUTH
    return (Stroke(((centre_x - half_width, centre_y + 8), (centre_x + half_width, centre_y + 8)), color),)


def _talking(level: float, tick: int, color: str) -> tuple[Stroke, ...]:
    """◡◡ opening with the voice's loudness (0 to 1), never quite still."""
    centre_x, centre_y = MOUTH
    half = MOUTH_HALF_WIDTH / 2
    depth = 4 + 18 * max(0.0, min(1.0, level)) + (tick % 2)
    return tuple(
        Stroke(_arc((centre_x + side * half, centre_y - 2), (half - 2, depth), 0, 180, steps=12), color, closed=True)
        for side in (-1, 1)
    )


def _block(color: str) -> tuple[Stroke, ...]:
    """▃▃: a lit bar, gritted."""
    centre_x, centre_y = MOUTH
    half = MOUTH_HALF_WIDTH * 0.7
    bar = _rectangle(centre_x - half, centre_y, centre_x + half, centre_y + 14)
    gap = ((centre_x, centre_y), (centre_x, centre_y + 14))
    return (Stroke(bar, color, closed=True, fill=color), Stroke(gap, UNLIT))


def _wobble(tick: int, color: str) -> tuple[Stroke, ...]:
    """A wavy line that won't hold still."""
    centre_x, centre_y = MOUTH
    points = tuple(
        (centre_x - MOUTH_HALF_WIDTH + step * 4, centre_y + 6 + 5 * math.sin(step * 0.9 + tick * 0.8))
        for step in range(int(2 * MOUTH_HALF_WIDTH / 4) + 1)
    )
    return (Stroke(points, color),)


def _snores(tick: int) -> tuple[Stroke, ...]:
    """Small blocks drifting up over the right bracket, one after another."""
    strokes = []
    for place in range(3):
        rise = (tick // 4 + place * 4) % 12
        size = 4 + 2 * place
        left = 182 + 12 * place
        top = 40 - 2 * rise - 6 * place
        strokes.append(Stroke(_rectangle(left, top, left + size, top + size), DIM, closed=True, fill=DIM))
    return tuple(strokes)


def _cool(tick: int) -> bool:
    """Whether idle has its shades on: for COOL_FOR ticks out of every COOL_EVERY."""
    return tick % COOL_EVERY >= COOL_EVERY - COOL_FOR


def _face(eye: Eye, mouth: tuple[Stroke, ...], color: str, bracket: str = DIM) -> Expression:
    eyes = eye(LEFT_EYE, color) + eye(RIGHT_EYE, color)
    return Expression(_brackets(bracket) + eyes + mouth)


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
    look = (max(-1.0, min(1.0, gaze[0])), max(-1.0, min(1.0, gaze[1])))
    match state:
        case State.IDLE:
            if _cool(tick):
                return Expression(_brackets() + _shades() + _flat(TEXT, 14))
            return _face(_shut_eye if blinking else _round_eye(look), _smile(TEXT), TEXT)
        case State.LISTENING:
            return _face(_shut_eye if blinking else _watching_eye(look), (), BLUE, BLUE)
        case State.THINKING:
            return _face(_star_eye(tick * 9), _smile(VIOLET), VIOLET)
        case State.SPEAKING:
            return _face(_shut_eye if blinking else _round_eye(look), _talking(level, tick, TEXT), TEXT)
        case State.ERROR:
            return _face(_cross_eye, _smile(ERROR), ERROR, ERROR)
        case State.LOW_BATTERY:
            return _face(_half_eye, _flat(WARN), WARN)
        case State.SLEEPING:
            asleep = _face(_sleepy_eye, _smile(DIM), DIM)
            return Expression(asleep.strokes + _snores(tick))
        case State.DIZZY:
            left = _watching_eye(turn=tick * 40)(LEFT_EYE, TEXT)
            right = _watching_eye(turn=-tick * 40)(RIGHT_EYE, TEXT)
            return Expression(_brackets() + left + right + _wobble(tick, TEXT))
        case State.SURPRISED:
            return _face(_wide_eye, _block(BRIGHT), BRIGHT)
        case State.PUZZLED:
            # ◕‿≖: one eye open, one squinting; it didn't catch that.
            left = _round_eye(look)(LEFT_EYE, WARN)
            right = _half_eye(RIGHT_EYE, WARN)
            return Expression(_brackets(WARN) + left + right + _talking(level, tick, WARN))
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



def _on_grid(points: Iterable[Point]) -> list[Point]:
    return [(x / PIXEL, y / PIXEL) for x, y in points]


def _grid_box(stroke: Stroke) -> list[float]:
    """A circle's bounding box on the grid, from its outline's points."""
    return [edge / PIXEL for edge in stroke.bounds()]


def _draw_glass(frame: Expression) -> Image.Image:
    """The background with the shades' dark glass on it: never lit, never bloomed."""
    image = Image.new("RGB", GRID_SIZE, BACKGROUND)
    draw = ImageDraw.Draw(image)
    for stroke in frame.strokes:
        if stroke.fill == GLASS:
            if stroke.circle:
                draw.ellipse(_grid_box(stroke), fill=GLASS)
            else:
                draw.polygon(_on_grid(stroke.points), fill=GLASS)
    return image


def _draw_beam(frame: Expression) -> Image.Image:
    """Everything the beam lights, LINE_PIXELS big pixels wide: lines and lit fills."""
    beam = Image.new("RGB", GRID_SIZE, "black")
    draw = ImageDraw.Draw(beam)
    for stroke in frame.strokes:
        points = _on_grid(stroke.points)
        if stroke.fill and stroke.fill != GLASS:
            draw.polygon(points, fill=stroke.fill)
        if stroke.circle:
            draw.ellipse(_grid_box(stroke), outline=stroke.color, width=LINE_PIXELS)
        elif stroke.closed:
            # An outline has no start or end, so no nub where a line would
            # close; a repeated last point would still make one.
            if len(points) > 2 and points[-1] == points[0]:
                points.pop()
            draw.polygon(points, outline=stroke.color, width=LINE_PIXELS)
        else:
            draw.line(points, fill=stroke.color, width=LINE_PIXELS, joint="curve")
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

    def draw(self, frame: Expression) -> Image.Image:
        beam = _draw_beam(frame)
        if self.settings.afterglow and self._last_beam is not None:
            fading = ImageEnhance.Brightness(self._last_beam).enhance(self.AFTERGLOW)
            beam = ImageChops.lighter(beam, fading)
        self._last_beam = beam
        lit = _bloom(beam) if self.settings.glow else beam
        # Screen, not lighter: the dark glass stays darker than the background.
        small = ImageChops.screen(_draw_glass(frame), lit)
        image = small.resize((WIDTH, HEIGHT), Image.Resampling.NEAREST)
        image = ImageChops.multiply(image, _vignette())
        return ImageChops.multiply(image, _pixel_grid())


def render(frame: Expression, settings: FaceSettings | None = None) -> Image.Image:
    """One frame on its own, with no afterglow from an earlier one."""
    return Screen(settings).draw(frame)
