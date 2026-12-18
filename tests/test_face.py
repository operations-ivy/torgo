import itertools

import pytest

from torgo import face
from torgo.face import State

TICKS = range(8)
GAZES = list(itertools.product((-1, 0, 1), repeat=2))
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
        for block in expression.blocks():
            assert not block.pixel_box().overlaps(keep_clear), block


@pytest.mark.parametrize("state", list(State))
def test_every_block_is_on_the_screen(state):
    for expression in expressions_of(state):
        for block in expression.blocks():
            left, top, right, bottom = block.pixel_box()
            assert 0 <= left and right <= face.WIDTH, block
            assert 0 <= top and bottom <= face.HEIGHT, block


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


def test_speaking_opens_the_mouth_with_the_voice():
    quiet = face.expression(State.SPEAKING, level=0.0).mouth[0]
    loud = face.expression(State.SPEAKING, level=1.0).mouth[0]
    assert quiet.height < loud.height


def test_tilt_moves_the_eyes_but_never_more_than_a_cell():
    ahead = face.expression(State.IDLE).eyes[0]
    tilted = face.expression(State.IDLE, gaze=(5, -5)).eyes[0]
    assert (tilted.column - ahead.column, tilted.row - ahead.row) == (1, -1)


def test_the_spiral_spins():
    frames = {face.expression(State.DIZZY, tick).eyes for tick in TICKS}
    assert len(frames) == len(TICKS)


def test_settings_load_from_yaml(tmp_path):
    path = tmp_path / "settings.yaml"
    path.write_text("face:\n  keep_clear: [1, 2, 3, 4]\n  glow: false\n")
    assert face.load_settings(path) == face.FaceSettings(face.Box(1, 2, 3, 4), False)


def test_settings_refuse_a_short_keep_clear(tmp_path):
    path = tmp_path / "settings.yaml"
    path.write_text("face:\n  keep_clear: [1, 2, 3]\n")
    with pytest.raises(ValueError):
        face.load_settings(path)
