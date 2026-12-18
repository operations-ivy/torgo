import itertools

import pytest

from torgo import face
from torgo.face import State

# The first few seconds, and idle's shades at the end of each minute.
TICKS = [*range(40), *range(face.COOL_EVERY - face.COOL_FOR - 2, face.COOL_EVERY + 2)]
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


def height_of(strokes):
    boxes = [stroke.box() for stroke in strokes]
    return max(box.bottom for box in boxes) - min(box.top for box in boxes)


def test_speaking_the_mouth_opens_with_the_voice():
    quiet = face.expression(State.SPEAKING, tick=2, level=0.0).strokes
    loud = face.expression(State.SPEAKING, tick=2, level=1.0).strokes
    # The strokes that change with the voice are the mouth's.
    quiet_mouth = [stroke for stroke in quiet if stroke not in loud]
    loud_mouth = [stroke for stroke in loud if stroke not in quiet]
    assert quiet_mouth
    assert height_of(quiet_mouth) < height_of(loud_mouth)


def test_idle_puts_its_shades_on_now_and_then():
    plain = face.expression(State.IDLE, tick=0)
    shaded = sum(face.expression(State.IDLE, tick) != plain for tick in range(face.COOL_EVERY))
    assert shaded == face.COOL_FOR


def test_dizzy_eyes_spin():
    frames = {face.expression(State.DIZZY, tick).strokes for tick in range(9)}
    assert len(frames) == 9


def test_thinking_eyes_turn():
    frames = {face.expression(State.THINKING, tick).strokes for tick in range(5)}
    assert len(frames) == 5


def test_a_blink_shuts_the_eyes():
    assert face.expression(State.IDLE, blinking=True) != face.expression(State.IDLE)


def test_the_eyes_follow_the_gaze_when_listening():
    left = face.expression(State.LISTENING, gaze=(-1.0, 0.0))
    right = face.expression(State.LISTENING, gaze=(1.0, 0.0))
    assert left != right


def test_the_face_fills_the_screen():
    boxes = [stroke.box() for stroke in face.expression(State.IDLE).strokes]
    width = max(box.right for box in boxes) - min(box.left for box in boxes)
    assert width > 0.85 * face.WIDTH
    assert height_of(face.expression(State.IDLE).strokes) > 0.45 * face.HEIGHT


def test_the_shades_stay_darker_than_the_background():
    image = face.render(face.expression(State.IDLE, tick=face.COOL_EVERY - 1))
    lens_centre = tuple(round(value) for value in face.LEFT_EYE)
    background = image.getpixel((5, face.HEIGHT - 5))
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
