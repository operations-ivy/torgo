import itertools

import pytest

from torgo import face
from torgo.face import State

TICKS = range(70)  # past GLINT_EVERY, so the idle glint is covered
GAZES = list(itertools.product((-1.0, 0.0, 1.0), repeat=2))
LEVELS = (0.0, 0.5, 1.0)


def expressions_of(state):
    return [
        face.expression(state, tick, level=level, gaze=gaze, blinking=blinking)
        for tick, gaze, level, blinking in itertools.product(
            TICKS, GAZES, LEVELS, (False, True)
        )
    ]


@pytest.mark.parametrize("state", list(State))
def test_nothing_is_drawn_where_the_esp32_covers_the_screen(state):
    keep_clear = face.load_settings().keep_clear
    for expression in expressions_of(state):
        for stroke in expression.strokes:
            assert not stroke.box().overlaps(keep_clear), stroke


@pytest.mark.parametrize("state", list(State))
def test_every_stroke_is_on_the_screen(state):
    for expression in expressions_of(state):
        for stroke in expression.strokes:
            left, top, right, bottom = stroke.box()
            assert 0 <= left and right <= face.WIDTH, stroke
            assert 0 <= top and bottom <= face.HEIGHT, stroke


@pytest.mark.parametrize("state", list(State))
def test_every_state_renders_at_the_screens_size(state):
    image = face.render(face.expression(state, tick=1, level=0.5))
    assert image.size == (face.WIDTH, face.HEIGHT)
    assert image.mode == "RGB"


def test_the_states_look_different():
    looks = {
        state: face.render(face.expression(state, tick=1, level=0.5)).tobytes()
        for state in State
    }
    assert len(set(looks.values())) == len(State)


def height_of(stroke):
    _, top, _, bottom = stroke.box()
    return bottom - top


def test_speaking_the_waveform_grows_with_the_voice():
    quiet = face.expression(State.SPEAKING, tick=2, level=0.0).strokes[-1]
    loud = face.expression(State.SPEAKING, tick=2, level=1.0).strokes[-1]
    assert height_of(quiet) < height_of(loud)


def test_the_idle_glint_comes_and_goes():
    counts = {len(face.expression(State.IDLE, tick).strokes) for tick in TICKS}
    assert len(counts) == 2


def test_the_spirals_turn():
    frames = {face.expression(State.DIZZY, tick).strokes for tick in range(10)}
    assert len(frames) == 10


def test_the_lenses_stay_darker_than_the_background():
    image = face.render(face.expression(State.IDLE))
    lens_centre = tuple(round(value) for value in face.LEFT_EYE)
    background = image.getpixel((5, face.HEIGHT // 2))
    assert sum(image.getpixel(lens_centre)) < sum(background) + 30


def test_afterglow_leaves_a_fading_trace():
    lit = face.expression(State.IDLE)
    blank = face.Expression()
    with_glow = face.Screen(face.FaceSettings(afterglow=True))
    without = face.Screen(face.FaceSettings(afterglow=False))
    for screen in (with_glow, without):
        screen.draw(lit)
    assert with_glow.draw(blank).tobytes() != without.draw(blank).tobytes()


def test_settings_load_from_yaml(tmp_path):
    path = tmp_path / "settings.yaml"
    path.write_text("face:\n  keep_clear: [1, 2, 3, 4]\n  glow: false\n  afterglow: false\n")
    assert face.load_settings(path) == face.FaceSettings(face.Box(1, 2, 3, 4), False, False)


def test_settings_refuse_a_short_keep_clear(tmp_path):
    path = tmp_path / "settings.yaml"
    path.write_text("face:\n  keep_clear: [1, 2, 3]\n")
    with pytest.raises(ValueError, match="keep_clear"):
        face.load_settings(path)
